"""
突破信号生成模块
综合行业动量、龙头股地位、横盘状态和量价突破条件，生成买入信号。
"""
import numpy as np
import pandas as pd
from strategy.config import (
    TOP_INDUSTRY_N, LEADER_TOP_N,
    CONSOLIDATION_MIN_DAYS,
    BREAKOUT_PRICE_MARGIN, BREAKOUT_VOLUME_RATIO
)
from strategy.consolidation import detect_consolidation


def check_breakout(stock_code, date_idx, stock_df, is_leader, industry_in_top,
                   consolidation_info=None):
    """
    检查单只股票是否产生突破信号。
    
    条件（全部满足才产生信号）：
    1. 该股所属行业当前动量排名在前TOP_INDUSTRY_N ✓ (由industry_in_top传入)
    2. 该股是该行业的龙头 ✓ (由is_leader传入)
    3. 该股处于横盘状态（已横盘>=CONSOLIDATION_MIN_DAYS天）
    4. 当日收盘价 > 横盘最高价 * (1 + BREAKOUT_PRICE_MARGIN)
    5. 当日成交量 > 横盘期平均成交量 * BREAKOUT_VOLUME_RATIO
    
    Parameters
    ----------
    stock_code : str, 股票代码
    date_idx : int, 当日在stock_df中的行索引
    stock_df : DataFrame, 股票数据
    is_leader : bool, 是否为龙头股
    industry_in_top : bool, 所属行业是否在动量前N
    consolidation_info : dict or None, 预计算的横盘信息
    
    Returns
    -------
    tuple : (signal_bool, entry_info_dict)
        entry_info_dict包含: stock_code, entry_price, signal_date, 
                            consolidation_days, consolidation_high, volume_ratio
    """
    # 条件1: 行业动量
    if not industry_in_top:
        return False, {}
    
    # 条件2: 龙头地位
    if not is_leader:
        return False, {}
    
    # 确保有当日数据
    if date_idx >= len(stock_df) or date_idx < CONSOLIDATION_MIN_DAYS:
        return False, {}
    
    current_row = stock_df.iloc[date_idx]
    current_close = current_row['close']
    current_volume = current_row['volume']
    current_date = current_row['time']
    
    # 条件3: 检测横盘状态
    if consolidation_info is None:
        is_consol, consolidation_info = detect_consolidation(stock_df, date_idx)
        if not is_consol:
            return False, {}
    
    consolidation_high = consolidation_info['consolidation_high']
    consolidation_days = consolidation_info['consolidation_days']
    avg_volume = consolidation_info['avg_volume']
    
    # 验证横盘天数
    if consolidation_days < CONSOLIDATION_MIN_DAYS:
        return False, {}
    
    # 条件4: 价格突破 - 当日收盘价 > 横盘最高价 * (1 + MARGIN)
    price_threshold = consolidation_high * (1 + BREAKOUT_PRICE_MARGIN)
    if current_close <= price_threshold:
        return False, {}
    
    # 条件5: 成交量放大 - 当日成交量 > 横盘期平均成交量 * VOLUME_RATIO
    volume_threshold = avg_volume * BREAKOUT_VOLUME_RATIO
    if avg_volume > 0 and current_volume <= volume_threshold:
        return False, {}
    
    # 所有条件满足，生成信号
    entry_info = {
        'stock_code': stock_code,
        'entry_price': current_close,
        'signal_date': current_date,
        'consolidation_days': consolidation_days,
        'consolidation_high': consolidation_high,
        'volume_ratio': current_volume / avg_volume if avg_volume > 0 else 0,
        'amplitude': consolidation_info.get('amplitude', 0),
    }
    
    return True, entry_info


def scan_breakout_signals(all_data, date, top_industries, leaders_by_industry):
    """
    扫描所有符合条件的股票，生成当日突破信号。
    
    Parameters
    ----------
    all_data : dict, 全部数据
    date : datetime.date, 当前日期
    top_industries : list of tuple, [(board, group_id, momentum), ...]
    leaders_by_industry : dict, {(board, group_id): [(thscode, score), ...]}
    
    Returns
    -------
    list of dict : 所有信号的entry_info列表
    """
    signals = []
    
    # 获取动量前N行业的集合
    top_industry_set = set((b, g) for b, g, _ in top_industries)
    
    for (board, group_id) in top_industry_set:
        key = (board, group_id)
        if key not in all_data:
            continue
        
        # 获取该行业的龙头列表
        leaders = leaders_by_industry.get(key, [])
        leader_codes = set(code for code, _ in leaders)
        
        stock_dict = all_data[key]
        
        for thscode in leader_codes:
            if thscode not in stock_dict:
                continue
            
            df = stock_dict[thscode]
            
            # 找到当日的索引
            dates = df['time'].dt.date
            date_mask = dates == date
            if not date_mask.any():
                continue
            
            date_idx = date_mask.idxmax()  # 获取第一个匹配的索引
            
            # 检测横盘
            is_consol, consol_info = detect_consolidation(df, date_idx)
            
            if not is_consol:
                continue
            
            # 检查突破
            signal, entry_info = check_breakout(
                stock_code=thscode,
                date_idx=date_idx,
                stock_df=df,
                is_leader=True,
                industry_in_top=True,
                consolidation_info=consol_info
            )
            
            if signal:
                entry_info['board'] = board
                entry_info['group_id'] = group_id
                signals.append(entry_info)
    
    return signals
