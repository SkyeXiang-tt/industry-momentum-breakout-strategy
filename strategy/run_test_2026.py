"""
2026年测试入口
加载2026数据运行策略，特别检查688012.SH(中际旭创)是否被捕获。
可能需要2025后半年数据做预热。
"""
import os
import sys
from datetime import date

# 确保可以导入strategy包
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from strategy.config import (
    DATA_DIRS_2023_2025, DATA_DIRS_2026, INITIAL_CAPITAL, BASE_DIR
)
from strategy.data_loader import load_all_data, detect_data_dirs, build_mapping_from_data
from strategy.backtest_engine import BacktestEngine


def main():
    print("=" * 60)
    print("行业动量+龙头横盘突破 量化策略 - 2026测试")
    print("=" * 60)
    
    # Step 1: 探测数据目录
    print("\n[Step 1] 探测数据目录...")
    
    # 2026数据
    data_dirs_2026 = detect_data_dirs('2026')
    
    if not data_dirs_2026:
        print("[ERROR] 未找到2026数据目录，请确认数据已解压到正确位置")
        print(f"  预期路径:")
        for board, path in DATA_DIRS_2026.items():
            print(f"    {board}: {path}")
        return
    
    # 尝试加载2025数据做预热
    data_dirs_2025 = detect_data_dirs('2023_2025')
    
    print("  2026数据目录:")
    for board, path in data_dirs_2026.items():
        print(f"    {board}: {path}")
    
    if data_dirs_2025:
        print("  预热数据(2023-2025):")
        for board, path in data_dirs_2025.items():
            print(f"    {board}: {path}")
    
    # Step 2: 加载数据
    print("\n[Step 2] 加载交易数据...")
    
    # 加载2026数据
    all_data_2026 = load_all_data(data_dirs_2026)
    
    # 如果有2025数据，合并用于预热
    if data_dirs_2025:
        print("\n[INFO] 加载2023-2025数据用于预热...")
        all_data_2025 = load_all_data(data_dirs_2025)
        
        # 合并数据：将2025数据和2026数据合并
        all_data = {}
        for key in set(list(all_data_2025.keys()) + list(all_data_2026.keys())):
            merged_stocks = {}
            
            if key in all_data_2025:
                for code, df in all_data_2025[key].items():
                    merged_stocks[code] = df
            
            if key in all_data_2026:
                for code, df in all_data_2026[key].items():
                    if code in merged_stocks:
                        # 合并
                        import pandas as pd
                        combined = pd.concat([merged_stocks[code], df], ignore_index=True)
                        combined = combined.drop_duplicates(subset='time').sort_values('time').reset_index(drop=True)
                        merged_stocks[code] = combined
                    else:
                        merged_stocks[code] = df
            
            all_data[key] = merged_stocks
    else:
        all_data = all_data_2026
    
    if not all_data:
        print("[ERROR] 未加载到任何数据")
        return
    
    total_stocks = sum(len(v) for v in all_data.values())
    print(f"[INFO] 共加载 {len(all_data)} 个行业分组, {total_stocks} 只股票")
    
    # 检查688012.SH是否在数据中
    target_stock = '688012.SH'
    found_target = False
    target_key = None
    for key, stock_dict in all_data.items():
        if target_stock in stock_dict:
            found_target = True
            target_key = key
            print(f"\n[INFO] 目标股票 {target_stock}(中际旭创) 在数据中")
            print(f"  板块: {key[0]}, 分组: g{key[1]}")
            print(f"  数据行数: {len(stock_dict[target_stock])}")
            break
    
    if not found_target:
        print(f"\n[WARNING] 目标股票 {target_stock}(中际旭创) 未在数据中找到")
        # 尝试其他格式
        alt_codes = ['688012.SZ', '688012']
        for alt in alt_codes:
            for key, stock_dict in all_data.items():
                if alt in stock_dict:
                    target_stock = alt
                    target_key = key
                    found_target = True
                    print(f"  -> 以 {alt} 格式找到")
                    break
            if found_target:
                break
    
    # Step 3: 构建映射表
    print("\n[Step 3] 构建股票-行业映射表...")
    mapping = build_mapping_from_data(all_data)
    
    # Step 4: 运行策略
    print("\n[Step 4] 初始化回测引擎...")
    engine = BacktestEngine(all_data, INITIAL_CAPITAL)
    
    # 使用2025下半年预热 + 2026全年
    if data_dirs_2025:
        start_date = date(2025, 7, 1)  # 预热从2025年7月开始
    else:
        start_date = date(2026, 1, 1)
    end_date = date(2026, 12, 31)
    
    print(f"\n[Step 5] 开始运行: {start_date} -> {end_date}")
    results = engine.run(start_date, end_date)
    
    # Step 6: 检查688012.SH是否被捕获
    print("\n" + "=" * 60)
    print(f"特别检查: {target_stock} (中际旭创)")
    print("=" * 60)
    
    signals_df = engine.get_signals_df()
    if not signals_df.empty:
        target_signals = signals_df[signals_df['stock_code'] == target_stock]
        if not target_signals.empty:
            print(f"  [FOUND] {target_stock} 产生了 {len(target_signals)} 个突破信号:")
            for _, row in target_signals.iterrows():
                print(f"    日期: {row.get('signal_date', 'N/A')}, "
                      f"价格: {row.get('entry_price', 'N/A'):.2f}, "
                      f"横盘天数: {row.get('consolidation_days', 'N/A')}")
        else:
            print(f"  [NOT FOUND] {target_stock} 未产生突破信号")
            print("  可能原因: 不满足行业动量/龙头/横盘/量价突破条件")
    else:
        print("  无任何信号产生")
    
    # 检查交易记录
    trades_df = engine.get_trades_df()
    if not trades_df.empty:
        target_trades = trades_df[trades_df['stock_code'] == target_stock]
        if not target_trades.empty:
            print(f"\n  [TRADED] {target_stock} 交易记录:")
            for _, row in target_trades.iterrows():
                print(f"    {row['action']} @ {row.get('date', 'N/A')} "
                      f"价格={row.get('price', 'N/A'):.2f}")
    
    # Step 7: 输出结果
    print(f"\n[Step 7] 保存结果...")
    output_dir = os.path.join(BASE_DIR, 'strategy', 'output')
    os.makedirs(output_dir, exist_ok=True)
    
    if not trades_df.empty:
        trades_path = os.path.join(output_dir, 'trades_2026.csv')
        trades_df.to_csv(trades_path, index=False, encoding='utf-8-sig')
        print(f"  交易明细: {trades_path}")
    
    nav_df = engine.get_nav_df()
    if not nav_df.empty:
        nav_path = os.path.join(output_dir, 'nav_2026.csv')
        nav_df.to_csv(nav_path, index=False)
        print(f"  净值序列: {nav_path}")
    
    if not signals_df.empty:
        signals_path = os.path.join(output_dir, 'signals_2026.csv')
        signals_df.to_csv(signals_path, index=False, encoding='utf-8-sig')
        print(f"  信号记录: {signals_path}")
    
    print("\n[完成] 2026测试运行结束")
    return results


if __name__ == '__main__':
    main()
