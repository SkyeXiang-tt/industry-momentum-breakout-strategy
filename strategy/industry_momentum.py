"""
行业动量计算模块
计算各行业的成交额加权收益率和滚动动量排名。
"""
import numpy as np
import pandas as pd
from strategy.config import (
    INDUSTRY_MOM_WINDOW, INDUSTRY_MOM_THRESHOLD, TOP_INDUSTRY_N
)


def calc_industry_returns(all_data, group_id, board):
    """
    计算某行业的成交额加权日收益率序列。
    
    每只股票的权重 = 该股日成交额(volume*close) / 行业总日成交额
    行业日收益率 = sum(个股收益率 * 个股权重)
    
    Parameters
    ----------
    all_data : dict, {(board, group_id): {thscode: DataFrame}}
    group_id : int
    board : str
    
    Returns
    -------
    pd.Series : index=date, values=行业加权日收益率
    """
    key = (board, group_id)
    if key not in all_data:
        return pd.Series(dtype=float)
    
    stock_dict = all_data[key]
    if not stock_dict:
        return pd.Series(dtype=float)
    
    # 收集所有股票的日收益率和成交额
    all_returns = {}  # {thscode: Series(date -> return)}
    all_turnover = {}  # {thscode: Series(date -> turnover)}
    
    for thscode, df in stock_dict.items():
        if len(df) < 2:
            continue
        
        # 计算日收益率
        returns = df['close'].pct_change()
        # 计算日成交额 = volume * close
        turnover = df['volume'] * df['close']
        
        # 以日期为index
        date_index = df['time'].dt.date
        all_returns[thscode] = pd.Series(returns.values, index=date_index)
        all_turnover[thscode] = pd.Series(turnover.values, index=date_index)
    
    if not all_returns:
        return pd.Series(dtype=float)
    
    # 转为DataFrame便于对齐
    ret_df = pd.DataFrame(all_returns)
    turn_df = pd.DataFrame(all_turnover)
    
    # 计算每日行业总成交额
    total_turnover = turn_df.sum(axis=1)
    
    # 计算权重矩阵
    weight_df = turn_df.div(total_turnover, axis=0)
    
    # 加权收益率
    weighted_ret = (ret_df * weight_df).sum(axis=1)
    
    # 去除NaN
    weighted_ret = weighted_ret.dropna()
    
    return weighted_ret


def calc_industry_momentum(industry_returns, window=None):
    """
    计算滚动N日累计收益率（动量）。
    
    Parameters
    ----------
    industry_returns : pd.Series, 行业日收益率
    window : int, 动量窗口天数
    
    Returns
    -------
    pd.Series : 滚动动量值
    """
    if window is None:
        window = INDUSTRY_MOM_WINDOW
    
    if len(industry_returns) < window:
        return pd.Series(dtype=float)
    
    # 累计收益率 = (1+r1)*(1+r2)*...*(1+rn) - 1
    rolling_mom = (1 + industry_returns).rolling(window=window).apply(
        lambda x: x.prod() - 1, raw=True
    )
    
    return rolling_mom.dropna()


def calc_all_industry_momentum(all_data, window=None):
    """
    计算所有行业的动量序列。
    
    Parameters
    ----------
    all_data : dict
    window : int
    
    Returns
    -------
    dict : {(board, group_id): pd.Series(date -> momentum)}
    """
    if window is None:
        window = INDUSTRY_MOM_WINDOW
    
    all_momentum = {}
    
    for (board, group_id) in all_data.keys():
        industry_ret = calc_industry_returns(all_data, group_id, board)
        if len(industry_ret) == 0:
            continue
        mom = calc_industry_momentum(industry_ret, window)
        if len(mom) > 0:
            all_momentum[(board, group_id)] = mom
    
    return all_momentum


def rank_industries(date, all_industry_momentum, top_n=None):
    """
    在某一天对所有行业按动量排序，返回前TOP_N。
    
    Parameters
    ----------
    date : datetime.date, 目标日期
    all_industry_momentum : dict, {(board, group_id): pd.Series}
    top_n : int, 返回前N个行业
    
    Returns
    -------
    list of tuple : [(board, group_id, momentum_value), ...] 按动量降序
    """
    if top_n is None:
        top_n = TOP_INDUSTRY_N
    
    rankings = []
    
    for (board, group_id), mom_series in all_industry_momentum.items():
        # 找到该日期或之前最近的值
        if date in mom_series.index:
            val = mom_series[date]
        else:
            # 找到<=date的最近日期
            valid_dates = [d for d in mom_series.index if d <= date]
            if not valid_dates:
                continue
            nearest = max(valid_dates)
            val = mom_series[nearest]
        
        if np.isnan(val):
            continue
        
        rankings.append((board, group_id, val))
    
    # 按动量降序排列
    rankings.sort(key=lambda x: x[2], reverse=True)
    
    # 只返回动量为正且达到阈值的行业
    filtered = [(b, g, v) for b, g, v in rankings if v >= INDUSTRY_MOM_THRESHOLD]
    
    # 如果达标的不足top_n，也返回动量为正的
    if len(filtered) < top_n:
        positive = [(b, g, v) for b, g, v in rankings if v > 0]
        filtered = positive
    
    return filtered[:top_n]
