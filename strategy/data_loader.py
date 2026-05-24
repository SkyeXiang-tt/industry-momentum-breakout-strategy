"""
数据加载器模块
负责从CSV文件加载股票交易数据，支持按行业分组加载以节省内存。
"""
import os
import re
import glob
import pandas as pd
import numpy as np
from strategy.config import (
    DATA_DIRS_2023_2025, DATA_DIRS_2026, MAPPING_FILE, BASE_DIR
)


def detect_data_dirs(period='2023_2025'):
    """
    自动探测数据目录名称。
    解压后的目录名可能与预期不同，这里自动搜索匹配。
    
    Parameters
    ----------
    period : str, '2023_2025' or '2026'
    
    Returns
    -------
    dict : {board_name: actual_path}
    """
    if period == '2023_2025':
        expected = DATA_DIRS_2023_2025
    else:
        expected = DATA_DIRS_2026
    
    result = {}
    for board, path in expected.items():
        if os.path.isdir(path):
            result[board] = path
        else:
            # 尝试探测：搜索相关目录名
            parent = os.path.dirname(path)
            if board == '科创板':
                patterns = ['kcb*', '科创板*', 'KCB*']
            else:
                patterns = ['cyb*', '创业板*', 'CYB*']
            
            if period == '2023_2025':
                patterns = [p + '*2023*' for p in patterns] + [p + '*23*' for p in patterns]
            else:
                patterns = [p + '*2026*' for p in patterns] + [p + '*26*' for p in patterns]
            
            found = False
            for pattern in patterns:
                matches = glob.glob(os.path.join(parent, pattern))
                if matches:
                    # 取第一个匹配的目录
                    for m in matches:
                        if os.path.isdir(m):
                            result[board] = m
                            found = True
                            break
                if found:
                    break
            
            if not found:
                # 最后尝试：列出parent下的所有目录，模糊匹配
                if os.path.isdir(parent):
                    for d in os.listdir(parent):
                        full = os.path.join(parent, d)
                        if not os.path.isdir(full):
                            continue
                        d_lower = d.lower()
                        if board == '科创板' and ('kcb' in d_lower or '科创' in d):
                            if period in d_lower or period.replace('_', '') in d_lower:
                                result[board] = full
                                break
                        elif board == '创业板' and ('cyb' in d_lower or '创业' in d):
                            if period in d_lower or period.replace('_', '') in d_lower:
                                result[board] = full
                                break
    
    return result


def parse_group_from_filename(filename):
    """
    从文件名解析行业分组号。
    文件命名格式: g{X}_batch{Y}.csv
    
    Returns
    -------
    int or None : 分组号
    """
    match = re.search(r'g(\d+)', filename)
    if match:
        return int(match.group(1))
    return None


def get_board_from_code(thscode):
    """
    根据股票代码判断板块。
    688开头 -> 科创板
    300开头 -> 创业板
    """
    code = str(thscode).split('.')[0]
    if code.startswith('688'):
        return '科创板'
    elif code.startswith('300'):
        return '创业板'
    return None


def list_data_files(data_dir):
    """
    列出数据目录下的所有CSV文件，按group分组。
    
    Returns
    -------
    dict : {group_id: [file_path1, file_path2, ...]}
    """
    files_by_group = {}
    if not os.path.isdir(data_dir):
        print(f"[WARNING] 数据目录不存在: {data_dir}")
        return files_by_group
    
    for f in os.listdir(data_dir):
        if f.endswith('.csv'):
            group_id = parse_group_from_filename(f)
            if group_id is not None:
                if group_id not in files_by_group:
                    files_by_group[group_id] = []
                files_by_group[group_id].append(os.path.join(data_dir, f))
    
    return files_by_group


def load_group_data(file_paths):
    """
    加载一个行业组的所有CSV数据。
    
    Parameters
    ----------
    file_paths : list of str, CSV文件路径列表
    
    Returns
    -------
    dict : {thscode: DataFrame} 
        DataFrame columns: time, open, high, low, close, volume
        time列为datetime类型，按时间排序
    """
    stock_data = {}
    
    for fp in file_paths:
        try:
            df = pd.read_csv(fp, parse_dates=['time'])
        except Exception as e:
            print(f"[WARNING] 加载文件失败 {fp}: {e}")
            continue
        
        # 确保必要列存在
        required_cols = ['open', 'high', 'low', 'close', 'volume', 'thscode', 'time']
        missing = [c for c in required_cols if c not in df.columns]
        if missing:
            print(f"[WARNING] 文件缺少列 {missing}: {fp}")
            continue
        
        # 按股票代码分组
        for code, group_df in df.groupby('thscode'):
            sub = group_df[['time', 'open', 'high', 'low', 'close', 'volume']].copy()
            sub = sub.sort_values('time').reset_index(drop=True)
            sub['time'] = pd.to_datetime(sub['time'])
            
            if code in stock_data:
                # 合并数据（可能跨batch）
                stock_data[code] = pd.concat([stock_data[code], sub], ignore_index=True)
                stock_data[code] = stock_data[code].drop_duplicates(subset='time').sort_values('time').reset_index(drop=True)
            else:
                stock_data[code] = sub
    
    return stock_data


def load_all_data(data_dirs):
    """
    加载所有板块所有分组的数据。
    
    Parameters
    ----------
    data_dirs : dict, {board_name: dir_path}
    
    Returns
    -------
    all_data : dict, {(board, group_id): {thscode: DataFrame}}
    """
    all_data = {}
    
    for board, dir_path in data_dirs.items():
        actual_dir = dir_path
        if not os.path.isdir(actual_dir):
            print(f"[WARNING] 目录不存在: {actual_dir}")
            continue
        
        files_by_group = list_data_files(actual_dir)
        print(f"[INFO] {board} 共发现 {len(files_by_group)} 个行业分组")
        
        for group_id, file_paths in sorted(files_by_group.items()):
            print(f"[INFO] 加载 {board} 分组 g{group_id} ({len(file_paths)} 个文件)...")
            group_data = load_group_data(file_paths)
            all_data[(board, group_id)] = group_data
            print(f"       -> {len(group_data)} 只股票")
    
    return all_data


def load_mapping():
    """
    加载股票-行业映射表。
    
    Returns
    -------
    DataFrame : columns [thscode, group_id, board]
    """
    if os.path.isfile(MAPPING_FILE):
        return pd.read_csv(MAPPING_FILE)
    else:
        print(f"[WARNING] 映射表不存在: {MAPPING_FILE}，将从数据文件自动生成")
        return None


def build_mapping_from_data(all_data):
    """
    从加载的数据中自动构建映射表。
    
    Parameters
    ----------
    all_data : dict, {(board, group_id): {thscode: DataFrame}}
    
    Returns
    -------
    DataFrame : columns [thscode, group_id, board]
    """
    records = []
    for (board, group_id), stock_dict in all_data.items():
        for thscode in stock_dict.keys():
            records.append({
                'thscode': thscode,
                'group_id': group_id,
                'board': board
            })
    
    mapping_df = pd.DataFrame(records)
    
    # 保存映射表
    os.makedirs(os.path.dirname(MAPPING_FILE), exist_ok=True)
    mapping_df.to_csv(MAPPING_FILE, index=False)
    print(f"[INFO] 已生成映射表: {MAPPING_FILE} ({len(mapping_df)} 条记录)")
    
    return mapping_df


def get_industry_stocks(all_data, group_id, board):
    """
    获取某行业的所有股票代码列表。
    
    Parameters
    ----------
    all_data : dict
    group_id : int
    board : str, '科创板' or '创业板'
    
    Returns
    -------
    list of str : 股票代码列表
    """
    key = (board, group_id)
    if key in all_data:
        return list(all_data[key].keys())
    return []


def get_stock_data(all_data, thscode):
    """
    从all_data中获取某只股票的数据。
    
    Parameters
    ----------
    all_data : dict
    thscode : str
    
    Returns
    -------
    DataFrame or None
    """
    for key, stock_dict in all_data.items():
        if thscode in stock_dict:
            return stock_dict[thscode]
    return None


def get_stock_group_info(all_data, thscode):
    """
    获取某只股票所属的板块和行业组。
    
    Returns
    -------
    tuple : (board, group_id) or (None, None)
    """
    for (board, group_id), stock_dict in all_data.items():
        if thscode in stock_dict:
            return board, group_id
    return None, None
