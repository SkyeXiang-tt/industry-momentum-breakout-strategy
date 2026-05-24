"""
龙头股识别模块
基于成交额贡献和涨幅贡献识别行业龙头。
"""
import numpy as np
import pandas as pd
from strategy.config import (
    LEADER_TOP_N, LEADER_LOOKBACK,
    LEADER_TURNOVER_WEIGHT, LEADER_RETURN_WEIGHT
)


def calc_leader_score(stock_df, industry_total_turnover, industry_return, lookback=None):
    """
    计算单只股票的龙头评分。
    
    龙头评分 = TURNOVER_WEIGHT * (该股平均日成交额/行业总成交额) 
             + RETURN_WEIGHT * (该股区间涨幅/行业涨幅)
    
    Parameters
    ----------
    stock_df : DataFrame, 该股票近lookback天的数据(time, open, high, low, close, volume)
    industry_total_turnover : float, 行业同期平均日总成交额
    industry_return : float, 行业同期涨幅
    lookback : int, 回溯天数
    
    Returns
    -------
    float : 龙头评分，-1表示无效
    """
    if lookback is None:
        lookback = LEADER_LOOKBACK
    
    if len(stock_df) < lookback:
        # 数据不足，使用可用数据
        if len(stock_df) < 10:
            return -1.0
    
    recent = stock_df.tail(lookback)
    
    # 计算该股平均日成交额
    stock_avg_turnover = (recent['volume'] * recent['close']).mean()
    
    # 计算该股区间涨幅
    if recent['close'].iloc[0] == 0:
        return -1.0
    stock_return = (recent['close'].iloc[-1] - recent['close'].iloc[0]) / recent['close'].iloc[0]
    
    # 排除严重下跌股票（>=20%跌幅），
    # 但允许小幅回撤的股票（横盘洗盘前的龙头）参与评分。
    if stock_return <= -0.20:
        return -1.0

    # 计算成交额贡献率
    if industry_total_turnover > 0:
        turnover_ratio = stock_avg_turnover / industry_total_turnover
    else:
        turnover_ratio = 0

    # 计算涨幅贡献率
    if industry_return > 0:
        return_ratio = stock_return / industry_return
    else:
        # 行业涨幅<=0时，用绝对涨幅代替
        return_ratio = stock_return

    # 下限：负涨幅不让完全描黑 turnover，限为 0（不加不减）。
    # 上限：高额不让某只股靠单一高涨幅压倒所有其他龙头，限为 2。
    return_ratio = max(0.0, min(return_ratio, 2.0))

    # 综合评分：成交额是龙头识别的唯一量化依据（权重 1.0），
    # 涨幅作为轻量加分（权重 0.02），仅用于在 turnover 接近时作为 tie-breaker。
    score = 1.0 * turnover_ratio + 0.02 * return_ratio

    return score


def get_industry_stats(all_data, group_id, board, end_date, lookback=None):
    """
    计算行业在指定期间的统计数据。
    
    Parameters
    ----------
    all_data : dict
    group_id : int
    board : str
    end_date : datetime.date
    lookback : int
    
    Returns
    -------
    tuple : (industry_total_turnover, industry_return)
    """
    if lookback is None:
        lookback = LEADER_LOOKBACK
    
    key = (board, group_id)
    if key not in all_data:
        return 0, 0
    
    stock_dict = all_data[key]
    total_turnover_list = []
    weighted_returns = []
    
    for thscode, df in stock_dict.items():
        # 筛选时间窗口
        mask = df['time'].dt.date <= end_date
        sub = df[mask].tail(lookback)
        
        if len(sub) < 10:
            continue
        
        avg_turnover = (sub['volume'] * sub['close']).mean()
        total_turnover_list.append(avg_turnover)
        
        stock_ret = (sub['close'].iloc[-1] - sub['close'].iloc[0]) / sub['close'].iloc[0] if sub['close'].iloc[0] > 0 else 0
        weighted_returns.append(avg_turnover * stock_ret)
    
    industry_total_turnover = sum(total_turnover_list)
    
    if industry_total_turnover > 0:
        industry_return = sum(weighted_returns) / industry_total_turnover
    else:
        industry_return = 0
    
    return industry_total_turnover, industry_return


def get_leaders(all_data, group_id, board, end_date, top_n=None, lookback=None):
    """
    获取某行业在某日的龙头股列表。
    
    Parameters
    ----------
    all_data : dict
    group_id : int
    board : str
    end_date : datetime.date
    top_n : int
    lookback : int
    
    Returns
    -------
    list of tuple : [(thscode, score), ...] 按评分降序，最多top_n只
    """
    if top_n is None:
        top_n = LEADER_TOP_N
    if lookback is None:
        lookback = LEADER_LOOKBACK
    
    key = (board, group_id)
    if key not in all_data:
        return []
    
    # 计算行业统计
    industry_total_turnover, industry_return = get_industry_stats(
        all_data, group_id, board, end_date, lookback
    )
    
    stock_dict = all_data[key]
    scores = []
    
    for thscode, df in stock_dict.items():
        # 筛选时间窗口
        mask = df['time'].dt.date <= end_date
        sub = df[mask].tail(lookback)
        
        if len(sub) < 10:
            continue
        
        score = calc_leader_score(sub, industry_total_turnover, industry_return, lookback)

        # 保留所有未被硬性排除的股票（score>-1.0），
        # 即使评分很小也保留——只要成交额贡献够大也可入榜。
        if score > -1.0:
            scores.append((thscode, score))
    
    # 按评分降序
    scores.sort(key=lambda x: x[1], reverse=True)
    
    return scores[:top_n]
