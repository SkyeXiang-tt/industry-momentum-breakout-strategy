"""
构建个股→行业分组映射表
遍历解压后的所有CSV文件，提取thscode和分组号，生成映射表
"""
import os
import re
import pandas as pd
from pathlib import Path

BASE_DIR = Path("/Users/skye/Desktop/wyx/量化策略")
OUTPUT_FILE = BASE_DIR / "strategy" / "data" / "stock_industry_mapping.csv"

# 定义数据源目录及对应板块
DATA_SOURCES = [
    (BASE_DIR / "科创板_2023_2025" / "kcb_2023_2025", "科创板"),
    (BASE_DIR / "科创板_2026" / "kcb_2026", "科创板"),
    (BASE_DIR / "创业板_2023_2025" / "cyb_2023_2025", "创业板"),
    (BASE_DIR / "创业板_2026" / "cyb_2026", "创业板"),
]

# 从文件名提取分组号的正则: g{X}_batch{Y}.csv 或 g{X}_b{Y}.csv
GROUP_PATTERN = re.compile(r'^g(\d+)[_]')

def extract_group_id(filename):
    """从文件名提取分组号"""
    match = GROUP_PATTERN.match(filename)
    if match:
        return int(match.group(1))
    return None

def process_directory(dir_path, board):
    """处理一个目录下的所有CSV文件"""
    records = []
    if not dir_path.exists():
        print(f"WARNING: 目录不存在: {dir_path}")
        return records
    
    csv_files = [f for f in dir_path.iterdir() if f.suffix == '.csv' and f.name.startswith('g')]
    print(f"  处理 {dir_path.name}: {len(csv_files)} 个CSV文件")
    
    for csv_file in sorted(csv_files):
        group_id = extract_group_id(csv_file.name)
        if group_id is None:
            print(f"    跳过无法解析分组号的文件: {csv_file.name}")
            continue
        
        # 只读thscode列（单列读取速度快）
        try:
            df = pd.read_csv(csv_file, usecols=['thscode'])
            thscodes = df['thscode'].dropna().unique()
        except Exception as e:
            print(f"    ERROR reading {csv_file.name}: {e}")
            continue
        
        for code in thscodes:
            records.append({
                'thscode': code,
                'group_id': group_id,
                'board': board
            })
    
    return records

def main():
    all_records = []
    
    for dir_path, board in DATA_SOURCES:
        print(f"\n处理板块: {board}, 目录: {dir_path}")
        records = process_directory(dir_path, board)
        all_records.extend(records)
        print(f"  获取 {len(records)} 条记录")
    
    # 构建DataFrame并去重
    df = pd.DataFrame(all_records)
    print(f"\n合并前总记录数: {len(df)}")
    
    # 同一个thscode在同一板块可能出现在多个batch文件中（同一group），去重
    df = df.drop_duplicates(subset=['thscode', 'group_id', 'board'])
    print(f"去重后记录数: {len(df)}")
    
    # 检查是否有股票属于多个group（不应该出现）
    dup_stocks = df.groupby(['thscode', 'board']).size()
    multi_group = dup_stocks[dup_stocks > 1]
    if len(multi_group) > 0:
        print(f"\n注意: {len(multi_group)} 只股票属于多个分组（取第一个分组）")
        # 保留第一个分组
        df = df.drop_duplicates(subset=['thscode', 'board'], keep='first')
    
    # 排序并保存
    df = df.sort_values(['board', 'group_id', 'thscode']).reset_index(drop=True)
    df.to_csv(OUTPUT_FILE, index=False)
    print(f"\n最终映射表: {len(df)} 行")
    print(f"保存至: {OUTPUT_FILE}")
    
    # 统计信息
    print(f"\n=== 统计信息 ===")
    print(f"科创板股票数: {len(df[df['board'] == '科创板'])}")
    print(f"创业板股票数: {len(df[df['board'] == '创业板'])}")
    print(f"\n各分组股票数:")
    for board in ['科创板', '创业板']:
        board_df = df[df['board'] == board]
        group_counts = board_df.groupby('group_id').size()
        print(f"  {board}: {dict(group_counts)}")

if __name__ == '__main__':
    main()
