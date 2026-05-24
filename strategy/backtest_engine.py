"""
回测引擎模块
主循环驱动策略运行，记录净值和交易。
"""
import numpy as np
import pandas as pd
from datetime import timedelta
from strategy.config import (
    INITIAL_CAPITAL, TRAILING_MA_PERIOD, ATR_PERIOD,
    TOP_INDUSTRY_N, LEADER_TOP_N, LEADER_LOOKBACK
)
from strategy.data_loader import load_all_data, detect_data_dirs, build_mapping_from_data
from strategy.industry_momentum import calc_all_industry_momentum, rank_industries
from strategy.leader_stock import get_leaders
from strategy.breakout_signal import scan_breakout_signals
from strategy.position_manager import (
    PortfolioManager, check_exit, calc_atr, calc_ma
)


class BacktestEngine:
    """回测引擎"""
    
    def __init__(self, all_data, initial_capital=None):
        """
        Parameters
        ----------
        all_data : dict, {(board, group_id): {thscode: DataFrame}}
        initial_capital : float
        """
        self.all_data = all_data
        self.initial_capital = initial_capital or INITIAL_CAPITAL
        self.portfolio = PortfolioManager(self.initial_capital)
        
        # 预计算行业动量
        print("[INFO] 预计算行业动量...")
        self.all_industry_momentum = calc_all_industry_momentum(all_data)
        print(f"[INFO] 共计算 {len(self.all_industry_momentum)} 个行业的动量序列")
        
        # 获取所有交易日
        self.trading_dates = self._get_all_trading_dates()
        print(f"[INFO] 交易日范围: {self.trading_dates[0]} ~ {self.trading_dates[-1]}")
        print(f"[INFO] 共 {len(self.trading_dates)} 个交易日")
        
        # 记录
        self.nav_series = []  # (date, nav)
        self.signals_log = []  # 所有信号记录
        self.daily_log = []  # 每日状态
    
    def _get_all_trading_dates(self):
        """获取所有数据覆盖的交易日列表"""
        all_dates = set()
        for (board, group_id), stock_dict in self.all_data.items():
            for thscode, df in stock_dict.items():
                dates = df['time'].dt.date.tolist()
                all_dates.update(dates)
                break  # 每个行业取一只股票的日期即可加速
        
        return sorted(all_dates)
    
    def _get_current_prices(self, date):
        """获取所有持仓股票在某日的价格"""
        prices = {}
        for pos in self.portfolio.open_positions:
            code = pos.stock_code
            key = (pos.board, pos.group_id)
            if key in self.all_data and code in self.all_data[key]:
                df = self.all_data[key][code]
                mask = df['time'].dt.date == date
                if mask.any():
                    row = df[mask].iloc[-1]
                    prices[code] = {
                        'open': row['open'],
                        'close': row['close'],
                        'high': row['high'],
                        'low': row['low'],
                        'volume': row['volume'],
                    }
        return prices
    
    def _get_stock_df_and_idx(self, stock_code, board, group_id, date):
        """获取股票DataFrame和当日索引"""
        key = (board, group_id)
        if key not in self.all_data:
            return None, -1
        if stock_code not in self.all_data[key]:
            return None, -1
        
        df = self.all_data[key][stock_code]
        mask = df['time'].dt.date == date
        if not mask.any():
            return df, -1
        
        date_idx = mask.idxmax()
        return df, date_idx
    
    def _execute_buy_signals(self, signals, date):
        """
        执行买入信号（以当日开盘价买入）。
        
        Parameters
        ----------
        signals : list of dict, 昨日产生的信号
        date : date, 今日（执行日）
        """
        for signal in signals:
            code = signal['stock_code']
            board = signal.get('board')
            group_id = signal.get('group_id')
            
            # 检查是否已持有
            if self.portfolio.has_position(code):
                continue
            
            # 检查仓位限制
            if not self.portfolio.can_open_position():
                break
            
            # 获取今日开盘价
            df, date_idx = self._get_stock_df_and_idx(code, board, group_id, date)
            if df is None or date_idx < 0:
                continue
            
            open_price = df.iloc[date_idx]['open']
            if open_price <= 0 or np.isnan(open_price):
                continue
            
            # 计算ATR
            atr = calc_atr(df, ATR_PERIOD, date_idx)
            if atr <= 0 or np.isnan(atr):
                atr = open_price * 0.02  # 默认ATR为价格的2%
            
            # 开仓
            pos = self.portfolio.open_position(
                stock_code=code,
                price=open_price,
                date=date,
                atr=atr,
                board=board,
                group_id=group_id
            )
            
            if pos:
                print(f"  [BUY] {code} @ {open_price:.2f}, "
                      f"shares={pos.shares}, stop_loss={pos.stop_loss:.2f}")
    
    def _check_exits(self, date):
        """检查所有持仓的退出条件"""
        positions_to_close = []
        
        for pos in self.portfolio.open_positions:
            # 买入当天不检查退出（最少持有1天）
            if pos.entry_date == date:
                continue
            
            df, date_idx = self._get_stock_df_and_idx(
                pos.stock_code, pos.board, pos.group_id, date
            )
            
            if df is None or date_idx < 0:
                continue
            
            current_price = df.iloc[date_idx]['close']
            
            # 计算MA20
            if date_idx >= TRAILING_MA_PERIOD:
                closes = df.iloc[date_idx - TRAILING_MA_PERIOD + 1:date_idx + 1]['close'].values
                ma20 = calc_ma(closes, TRAILING_MA_PERIOD)
            else:
                ma20 = calc_ma(df.iloc[:date_idx + 1]['close'].values, TRAILING_MA_PERIOD)
            
            # 检查退出条件
            should_exit, reason = check_exit(pos, current_price, ma20, date)
            
            if should_exit:
                positions_to_close.append((pos, current_price, reason))
        
        # 执行平仓
        for pos, price, reason in positions_to_close:
            self.portfolio.close_position(pos, price, date, reason)
            print(f"  [SELL] {pos.stock_code} @ {price:.2f}, "
                  f"reason={reason}, pnl={pos.pnl:.2f}")
    
    def run(self, start_date, end_date):
        """
        运行回测主循环。
        
        Parameters
        ----------
        start_date : datetime.date
        end_date : datetime.date
        
        Returns
        -------
        dict : 回测结果
        """
        print(f"\n{'='*60}")
        print(f"开始回测: {start_date} -> {end_date}")
        print(f"初始资金: {self.initial_capital:,.0f}")
        print(f"{'='*60}\n")
        
        # 筛选交易日
        dates = [d for d in self.trading_dates if start_date <= d <= end_date]
        if not dates:
            print("[ERROR] 指定日期范围内没有交易日数据")
            return {}
        
        print(f"[INFO] 回测区间: {dates[0]} ~ {dates[-1]}, 共 {len(dates)} 天\n")
        
        pending_signals = []  # 待执行的信号（昨日产生，今日执行）
        
        # 龙头缓存（每5天更新一次，减少计算量）
        leaders_cache = {}
        leaders_last_update = None
        
        for i, date in enumerate(dates):
            # 每20天打印进度
            if i % 20 == 0:
                nav = self.portfolio.total_value(
                    {pos.stock_code: pos.entry_price for pos in self.portfolio.open_positions}
                )
                print(f"[Day {i}/{len(dates)}] {date} | "
                      f"NAV={nav:,.0f} | Positions={self.portfolio.position_count}")
            
            # Step 1: 执行昨日产生的买入信号（以今日开盘价）
            if pending_signals:
                self._execute_buy_signals(pending_signals, date)
                pending_signals = []
            
            # Step 2: 检查所有持仓的退出条件
            self._check_exits(date)
            
            # Step 3: 计算今日行业动量排名
            top_industries = rank_industries(date, self.all_industry_momentum)
            
            # Step 4: 在动量前N行业中识别龙头（每5天更新）
            if leaders_last_update is None or (date - leaders_last_update).days >= 5:
                leaders_cache = {}
                for board, group_id, mom_val in top_industries:
                    leaders = get_leaders(self.all_data, group_id, board, date)
                    leaders_cache[(board, group_id)] = leaders
                leaders_last_update = date
            
            # Step 5: 对龙头检测横盘突破信号
            if self.portfolio.can_open_position():
                signals = scan_breakout_signals(
                    self.all_data, date, top_industries, leaders_cache
                )
                
                # 过滤已持有的股票
                signals = [s for s in signals 
                          if not self.portfolio.has_position(s['stock_code'])]
                
                if signals:
                    pending_signals = signals
                    for s in signals:
                        self.signals_log.append({
                            'signal_date': date,
                            **s
                        })
            
            # Step 6: 记录净值
            prices = {}
            for pos in self.portfolio.open_positions:
                df, idx = self._get_stock_df_and_idx(
                    pos.stock_code, pos.board, pos.group_id, date
                )
                if df is not None and idx >= 0:
                    prices[pos.stock_code] = df.iloc[idx]['close']
            
            nav = self.portfolio.cash + sum(
                prices.get(pos.stock_code, pos.entry_price) * pos.shares
                for pos in self.portfolio.open_positions
            )
            self.nav_series.append((date, nav))
        
        # 回测结束，计算绩效
        results = self._calc_performance(dates)
        return results
    
    def _calc_performance(self, dates):
        """计算回测绩效指标"""
        if not self.nav_series:
            return {}
        
        nav_df = pd.DataFrame(self.nav_series, columns=['date', 'nav'])
        nav_df['returns'] = nav_df['nav'].pct_change()
        
        total_return = (nav_df['nav'].iloc[-1] / self.initial_capital) - 1
        
        # 年化收益
        n_days = (nav_df['date'].iloc[-1] - nav_df['date'].iloc[0]).days
        if n_days > 0:
            annual_return = (1 + total_return) ** (365 / n_days) - 1
        else:
            annual_return = 0
        
        # 最大回撤
        nav_df['peak'] = nav_df['nav'].cummax()
        nav_df['drawdown'] = (nav_df['nav'] - nav_df['peak']) / nav_df['peak']
        max_drawdown = nav_df['drawdown'].min()
        
        # 夏普比率（假设无风险利率3%）
        daily_rf = 0.03 / 252
        excess_returns = nav_df['returns'].dropna() - daily_rf
        if excess_returns.std() > 0:
            sharpe = excess_returns.mean() / excess_returns.std() * np.sqrt(252)
        else:
            sharpe = 0
        
        # 交易统计
        total_trades = len(self.portfolio.closed_positions)
        win_trades = sum(1 for p in self.portfolio.closed_positions if p.pnl > 0)
        win_rate = win_trades / total_trades if total_trades > 0 else 0
        
        total_pnl = sum(p.pnl for p in self.portfolio.closed_positions)
        avg_pnl = total_pnl / total_trades if total_trades > 0 else 0
        
        # 盈亏比
        avg_win = np.mean([p.pnl for p in self.portfolio.closed_positions if p.pnl > 0]) if win_trades > 0 else 0
        avg_loss = np.mean([abs(p.pnl) for p in self.portfolio.closed_positions if p.pnl <= 0]) if (total_trades - win_trades) > 0 else 1
        profit_factor = avg_win / avg_loss if avg_loss > 0 else 0
        
        results = {
            'total_return': total_return,
            'annual_return': annual_return,
            'max_drawdown': max_drawdown,
            'sharpe_ratio': sharpe,
            'total_trades': total_trades,
            'win_rate': win_rate,
            'avg_pnl': avg_pnl,
            'profit_factor': profit_factor,
            'final_nav': nav_df['nav'].iloc[-1],
            'total_signals': len(self.signals_log),
        }
        
        print(f"\n{'='*60}")
        print("回测结果")
        print(f"{'='*60}")
        print(f"总收益率:     {total_return*100:.2f}%")
        print(f"年化收益率:   {annual_return*100:.2f}%")
        print(f"最大回撤:     {max_drawdown*100:.2f}%")
        print(f"夏普比率:     {sharpe:.3f}")
        print(f"总交易次数:   {total_trades}")
        print(f"胜率:         {win_rate*100:.1f}%")
        print(f"平均盈亏:     {avg_pnl:,.0f}")
        print(f"盈亏比:       {profit_factor:.2f}")
        print(f"期末净值:     {nav_df['nav'].iloc[-1]:,.0f}")
        print(f"总信号数:     {len(self.signals_log)}")
        print(f"{'='*60}\n")
        
        return results
    
    def get_trades_df(self):
        """获取交易记录DataFrame"""
        if self.portfolio.trade_log:
            return pd.DataFrame(self.portfolio.trade_log)
        return pd.DataFrame()
    
    def get_nav_df(self):
        """获取净值序列DataFrame"""
        if self.nav_series:
            return pd.DataFrame(self.nav_series, columns=['date', 'nav'])
        return pd.DataFrame()
    
    def get_signals_df(self):
        """获取信号记录DataFrame"""
        if self.signals_log:
            return pd.DataFrame(self.signals_log)
        return pd.DataFrame()
