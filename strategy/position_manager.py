"""
持仓管理模块
管理买入持仓的止损、止盈和仓位控制。
"""
import numpy as np
import pandas as pd
from strategy.config import (
    TRAILING_MA_PERIOD, STOP_LOSS_ATR_MULT, ATR_PERIOD,
    MAX_POSITIONS, POSITION_SIZE_PCT,
    BUY_COMMISSION, SELL_COMMISSION
)


def calc_atr(df, period=None, end_idx=None):
    """
    计算ATR（Average True Range）。
    
    Parameters
    ----------
    df : DataFrame, 含有high, low, close列
    period : int, ATR周期
    end_idx : int, 计算截止的行索引
    
    Returns
    -------
    float : ATR值
    """
    if period is None:
        period = ATR_PERIOD
    
    if end_idx is not None:
        data = df.iloc[:end_idx + 1]
    else:
        data = df
    
    if len(data) < period + 1:
        # 数据不足，用可用数据
        if len(data) < 3:
            return 0
        period = len(data) - 1
    
    recent = data.tail(period + 1)
    
    high = recent['high'].values
    low = recent['low'].values
    close = recent['close'].values
    
    # True Range
    tr = np.maximum(
        high[1:] - low[1:],
        np.maximum(
            np.abs(high[1:] - close[:-1]),
            np.abs(low[1:] - close[:-1])
        )
    )
    
    atr = np.nanmean(tr)
    return atr if not np.isnan(atr) else 0


def calc_ma(closes, period=None):
    """
    计算简单移动平均。
    
    Parameters
    ----------
    closes : array-like, 收盘价序列
    period : int
    
    Returns
    -------
    float : MA值
    """
    if period is None:
        period = TRAILING_MA_PERIOD
    
    closes = np.array(closes, dtype=float)
    if len(closes) < period:
        return np.mean(closes) if len(closes) > 0 else 0
    
    return np.mean(closes[-period:])


class Position:
    """单个持仓记录"""
    
    def __init__(self, stock_code, entry_price, entry_date, shares, entry_atr,
                 board=None, group_id=None):
        """
        Parameters
        ----------
        stock_code : str, 股票代码
        entry_price : float, 入场价
        entry_date : datetime/date, 入场日期
        shares : int, 持仓股数
        entry_atr : float, 入场时的ATR
        board : str, 板块
        group_id : int, 行业组
        """
        self.stock_code = stock_code
        self.entry_price = entry_price
        self.entry_date = entry_date
        self.shares = shares
        self.entry_atr = entry_atr
        self.board = board
        self.group_id = group_id
        
        # 止损线 = 入场价 - ATR_MULT * ATR
        self.stop_loss = entry_price - STOP_LOSS_ATR_MULT * entry_atr
        
        self.status = 'open'  # open / closed
        self.exit_price = None
        self.exit_date = None
        self.exit_reason = None
        self.pnl = 0.0
    
    def close(self, exit_price, exit_date, reason):
        """平仓"""
        self.exit_price = exit_price
        self.exit_date = exit_date
        self.exit_reason = reason
        self.status = 'closed'
        
        # 计算盈亏（考虑手续费）
        buy_cost = self.entry_price * self.shares * (1 + BUY_COMMISSION)
        sell_revenue = exit_price * self.shares * (1 - SELL_COMMISSION)
        self.pnl = sell_revenue - buy_cost
    
    @property
    def market_value(self):
        """当前市值（基于入场价，实际用latest_price更新）"""
        return self.entry_price * self.shares
    
    def current_value(self, current_price):
        """当前市值"""
        return current_price * self.shares
    
    def unrealized_pnl(self, current_price):
        """未实现盈亏"""
        buy_cost = self.entry_price * self.shares * (1 + BUY_COMMISSION)
        current_val = current_price * self.shares * (1 - SELL_COMMISSION)
        return current_val - buy_cost


def check_exit(position, current_price, ma20, current_date):
    """
    检查持仓是否需要退出。
    
    Parameters
    ----------
    position : Position
    current_price : float, 当前价格
    ma20 : float, 20日均线值
    current_date : date, 当前日期
    
    Returns
    -------
    tuple : (should_exit, reason)
    """
    # 1. 止损检查: 当前价 <= 入场价 - ATR_MULT * 入场ATR
    if current_price <= position.stop_loss:
        return True, 'stop_loss'
    
    # 2. 止盈检查: 跌破20MA
    if current_price < ma20:
        return True, 'trailing_ma_exit'
    
    # 3. 继续持有
    return False, 'hold'


class PortfolioManager:
    """投资组合管理器"""
    
    def __init__(self, initial_capital):
        """
        Parameters
        ----------
        initial_capital : float, 初始资金
        """
        self.initial_capital = initial_capital
        self.cash = initial_capital
        self.positions = []  # 当前持仓列表
        self.closed_positions = []  # 已平仓记录
        self.trade_log = []  # 交易日志
    
    @property
    def open_positions(self):
        """当前持仓"""
        return [p for p in self.positions if p.status == 'open']
    
    @property
    def position_count(self):
        """当前持仓数量"""
        return len(self.open_positions)
    
    def total_value(self, price_dict=None):
        """
        计算组合总价值。
        
        Parameters
        ----------
        price_dict : dict, {stock_code: current_price}
        """
        value = self.cash
        for pos in self.open_positions:
            if price_dict and pos.stock_code in price_dict:
                value += pos.current_value(price_dict[pos.stock_code])
            else:
                value += pos.market_value
        return value
    
    def can_open_position(self):
        """是否还能开新仓"""
        return self.position_count < MAX_POSITIONS
    
    def calc_position_size(self, price, total_value=None):
        """
        计算应该买入的股数。
        
        Parameters
        ----------
        price : float, 买入价格
        total_value : float, 组合总价值
        
        Returns
        -------
        int : 买入股数（100的整数倍）
        """
        if total_value is None:
            total_value = self.cash  # 简化处理
        
        max_amount = total_value * POSITION_SIZE_PCT
        available = min(self.cash, max_amount)
        
        if price <= 0 or np.isnan(price) or np.isnan(available):
            return 0
        
        shares = int(available / price / 100) * 100  # 取整到100股
        return shares
    
    def open_position(self, stock_code, price, date, atr, board=None, group_id=None):
        """
        开仓买入。
        
        Parameters
        ----------
        stock_code : str
        price : float, 买入价
        date : date
        atr : float
        
        Returns
        -------
        Position or None
        """
        if not self.can_open_position():
            return None
        
        total_val = self.cash  # 用当前现金计算仓位
        shares = self.calc_position_size(price, total_val + sum(
            p.entry_price * p.shares for p in self.open_positions
        ))
        
        if shares <= 0:
            return None
        
        cost = price * shares * (1 + BUY_COMMISSION)
        if cost > self.cash:
            # 调整股数
            shares = int(self.cash / (price * (1 + BUY_COMMISSION)) / 100) * 100
            if shares <= 0:
                return None
            cost = price * shares * (1 + BUY_COMMISSION)
        
        self.cash -= cost
        
        pos = Position(stock_code, price, date, shares, atr, board, group_id)
        self.positions.append(pos)
        
        self.trade_log.append({
            'date': date,
            'stock_code': stock_code,
            'action': 'BUY',
            'price': price,
            'shares': shares,
            'cost': cost,
            'board': board,
            'group_id': group_id,
        })
        
        return pos
    
    def close_position(self, position, price, date, reason):
        """
        平仓卖出。
        
        Parameters
        ----------
        position : Position
        price : float, 卖出价
        date : date
        reason : str
        """
        position.close(price, date, reason)
        
        revenue = price * position.shares * (1 - SELL_COMMISSION)
        self.cash += revenue
        
        self.closed_positions.append(position)
        
        self.trade_log.append({
            'date': date,
            'stock_code': position.stock_code,
            'action': 'SELL',
            'price': price,
            'shares': position.shares,
            'revenue': revenue,
            'pnl': position.pnl,
            'reason': reason,
            'holding_days': (date - position.entry_date).days if hasattr(date, 'days') or hasattr(position.entry_date, 'month') else 0,
        })
    
    def get_position(self, stock_code):
        """获取某只股票的持仓"""
        for pos in self.open_positions:
            if pos.stock_code == stock_code:
                return pos
        return None
    
    def has_position(self, stock_code):
        """是否持有某只股票"""
        return self.get_position(stock_code) is not None
