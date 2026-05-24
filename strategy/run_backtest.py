"""
2023-2025 回测入口
加载历史数据，运行回测，输出绩效指标和交易明细。
"""
import os
import sys
from datetime import date

# 确保可以导入strategy包
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from strategy.config import DATA_DIRS_2023_2025, INITIAL_CAPITAL, BASE_DIR
from strategy.data_loader import load_all_data, detect_data_dirs, build_mapping_from_data
from strategy.backtest_engine import BacktestEngine


def main():
    print("=" * 60)
    print("行业动量+龙头横盘突破 量化策略回测")
    print("回测区间: 2023-2025")
    print("=" * 60)
    
    # Step 1: 探测数据目录
    print("\n[Step 1] 探测数据目录...")
    data_dirs = detect_data_dirs('2023_2025')
    
    if not data_dirs:
        print("[ERROR] 未找到2023-2025数据目录，请确认数据已解压到正确位置")
        print(f"  预期路径:")
        for board, path in DATA_DIRS_2023_2025.items():
            print(f"    {board}: {path}")
        return
    
    for board, path in data_dirs.items():
        print(f"  {board}: {path}")
    
    # Step 2: 加载数据
    print("\n[Step 2] 加载交易数据...")
    all_data = load_all_data(data_dirs)
    
    if not all_data:
        print("[ERROR] 未加载到任何数据")
        return
    
    total_stocks = sum(len(v) for v in all_data.values())
    print(f"[INFO] 共加载 {len(all_data)} 个行业分组, {total_stocks} 只股票")
    
    # Step 3: 构建映射表
    print("\n[Step 3] 构建股票-行业映射表...")
    mapping = build_mapping_from_data(all_data)
    
    # Step 4: 运行回测
    print("\n[Step 4] 初始化回测引擎...")
    engine = BacktestEngine(all_data, INITIAL_CAPITAL)
    
    # 2023年初到2025年底
    start_date = date(2023, 1, 1)
    end_date = date(2025, 12, 31)
    
    print(f"\n[Step 5] 开始回测: {start_date} -> {end_date}")
    results = engine.run(start_date, end_date)
    
    # Step 6: 输出结果
    print("\n[Step 6] 保存结果...")
    output_dir = os.path.join(BASE_DIR, 'strategy', 'output')
    os.makedirs(output_dir, exist_ok=True)
    
    # 保存交易明细
    trades_df = engine.get_trades_df()
    if not trades_df.empty:
        trades_path = os.path.join(output_dir, 'trades_2023_2025.csv')
        trades_df.to_csv(trades_path, index=False, encoding='utf-8-sig')
        print(f"  交易明细: {trades_path}")
    
    # 保存净值序列
    nav_df = engine.get_nav_df()
    if not nav_df.empty:
        nav_path = os.path.join(output_dir, 'nav_2023_2025.csv')
        nav_df.to_csv(nav_path, index=False)
        print(f"  净值序列: {nav_path}")
    
    # 保存信号记录
    signals_df = engine.get_signals_df()
    if not signals_df.empty:
        signals_path = os.path.join(output_dir, 'signals_2023_2025.csv')
        signals_df.to_csv(signals_path, index=False, encoding='utf-8-sig')
        print(f"  信号记录: {signals_path}")
    
    # 输出配对交易明细
    print("\n" + "="*80)
    print("交易明细（配对）")
    print("="*80)
    print(f"{'序号':>4} {'股票代码':<12} {'买入日期':<12} {'买入价':>8} {'卖出日期':<12} {'卖出价':>8} {'收益率':>8} {'盈亏':>10} {'原因':<16}")
    print("-"*80)
    closed = engine.portfolio.closed_positions
    for i, pos in enumerate(closed, 1):
        ret_pct = (pos.exit_price - pos.entry_price) / pos.entry_price * 100
        print(f"{i:>4} {pos.stock_code:<12} {str(pos.entry_date):<12} {pos.entry_price:>8.2f} "
              f"{str(pos.exit_date):<12} {pos.exit_price:>8.2f} {ret_pct:>7.2f}% {pos.pnl:>10,.0f} {pos.exit_reason:<16}")
    print("-"*80)
    
    # 保存配对交易CSV
    paired_records = []
    for pos in closed:
        ret_pct = (pos.exit_price - pos.entry_price) / pos.entry_price * 100
        paired_records.append({
            'stock_code': pos.stock_code,
            'buy_date': pos.entry_date,
            'buy_price': pos.entry_price,
            'sell_date': pos.exit_date,
            'sell_price': pos.exit_price,
            'return_pct': round(ret_pct, 2),
            'pnl': round(pos.pnl, 2),
            'shares': pos.shares,
            'exit_reason': pos.exit_reason,
            'holding_days': (pos.exit_date - pos.entry_date).days if pos.exit_date and pos.entry_date else 0,
        })
    import pandas as pd
    paired_df = pd.DataFrame(paired_records)
    paired_path = os.path.join(output_dir, 'paired_trades_2023_2025.csv')
    paired_df.to_csv(paired_path, index=False, encoding='utf-8-sig')
    print(f"\n  配对交易: {paired_path}")
    
    print("\n[完成] 回测运行结束")
    return results


if __name__ == '__main__':
    main()
