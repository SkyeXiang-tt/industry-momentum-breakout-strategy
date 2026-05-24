"""
横盘检测模块（核心算法）
使用expanding window检测股价横盘整理区间，
区分"真正横盘后的突破"和"单边上涨不断创新高"。

横盘三重判定条件：
1. 区间振幅有限
2. 线性回归斜率接近零
3. 新高频率低

单边上涨特征（需排除）：
- 斜率显著为正 + R²高(>0.5) + 频繁创新高
"""
import numpy as np
import pandas as pd
from scipy import stats
from strategy.config import (
    CONSOLIDATION_MIN_DAYS, CONSOLIDATION_MAX_DAYS,
    CONSOLIDATION_RANGE_PCT, CONSOLIDATION_SLOPE_THRESHOLD
)

# 新高频率阈值：期间创新高的天数占比
NEW_HIGH_FREQ_THRESHOLD = 0.15
# 线性回归R²阈值：R²过高说明趋势性强
R_SQUARED_MAX = 0.3


def linear_regression_stats(prices):
    """
    对价格序列进行线性回归，返回归一化斜率和R²。
    
    Parameters
    ----------
    prices : array-like, 价格序列
    
    Returns
    -------
    tuple : (normalized_slope, r_squared)
        normalized_slope = slope * n_days / mean_price
        r_squared = R² 拟合优度
    """
    n = len(prices)
    if n < 5:
        return 0, 0
    
    x = np.arange(n)
    y = np.array(prices, dtype=float)
    
    # 线性回归
    slope, intercept, r_value, p_value, std_err = stats.linregress(x, y)
    
    mean_price = np.mean(y)
    if mean_price == 0:
        return 0, 0
    
    # 归一化斜率：slope * n / mean_price
    normalized_slope = slope * n / mean_price
    r_squared = r_value ** 2
    
    return normalized_slope, r_squared


def calc_new_high_frequency(highs, window=20):
    """
    计算期间内创N日新高的天数占比。
    
    Parameters
    ----------
    highs : array-like, 最高价序列
    window : int, 新高的参考窗口
    
    Returns
    -------
    float : 新高频率（0-1）
    """
    highs = np.array(highs, dtype=float)
    n = len(highs)
    if n < window:
        # 用全部数据
        window = max(5, n // 2)
    
    new_high_count = 0
    for i in range(window, n):
        # 如果当前high大于前window天的最高价，就算创新高
        if highs[i] >= np.max(highs[max(0, i - window):i]):
            new_high_count += 1
    
    total_days = n - window
    if total_days <= 0:
        return 0
    
    return new_high_count / total_days


def is_consolidating(closes, highs, lows):
    """
    判断给定区间是否满足横盘条件。
    
    三重条件：
    1. 振幅条件: (max_high - min_low) / mean_close < CONSOLIDATION_RANGE_PCT
    2. 斜率条件: |normalized_slope| < SLOPE_THRESHOLD
    3. 新高频率: new_high_freq < NEW_HIGH_FREQ_THRESHOLD
    
    同时排除单边上涨：
    - 若 normalized_slope > SLOPE_THRESHOLD 且 R² > 0.5 且 new_high_freq > 0.15 → 排除
    
    Parameters
    ----------
    closes : array-like
    highs : array-like
    lows : array-like
    
    Returns
    -------
    tuple : (is_consolidating_bool, details_dict)
    """
    closes = np.array(closes, dtype=float)
    highs = np.array(highs, dtype=float)
    lows = np.array(lows, dtype=float)
    
    n = len(closes)
    if n < CONSOLIDATION_MIN_DAYS:
        return False, {}
    
    mean_close = np.mean(closes)
    if mean_close == 0:
        return False, {}
    
    # 条件1: 振幅检查
    max_high = np.max(highs)
    min_low = np.min(lows)
    amplitude = (max_high - min_low) / mean_close
    
    if amplitude >= CONSOLIDATION_RANGE_PCT:
        return False, {'reason': 'amplitude_too_large', 'amplitude': amplitude}
    
    # 条件2: 斜率检查
    normalized_slope, r_squared = linear_regression_stats(closes)

    # 严格检查：|斜率| < SLOPE_THRESHOLD 直接通过
    # 宽松检查：|斜率| < 5%（中等幅度漂移）且 R² < 0.3 也视为横盘，
    # 原因：低R²表示赋值不是趋势，漂移可被视为噪声，属于震荡阶段。
    SLOPE_LOOSE_LIMIT = 0.05
    R_SQUARED_LOOSE_MAX = 0.3
    if abs(normalized_slope) >= CONSOLIDATION_SLOPE_THRESHOLD:
        # 只有足够轻微且R²足够低才能通过宽松门
        if abs(normalized_slope) >= SLOPE_LOOSE_LIMIT or r_squared >= R_SQUARED_LOOSE_MAX:
            return False, {'reason': 'slope_too_steep', 'slope': normalized_slope, 'r2': r_squared}
    
    # 条件3: 新高频率检查
    new_high_freq = calc_new_high_frequency(highs, window=min(20, n // 3))
    
    if new_high_freq >= NEW_HIGH_FREQ_THRESHOLD:
        return False, {'reason': 'too_many_new_highs', 'freq': new_high_freq}
    
    # 额外排除：单边上涨判定
    # 即使斜率刚好在阈值内，如果R²很高且有创新高趋势，也排除
    if normalized_slope > CONSOLIDATION_SLOPE_THRESHOLD * 0.5 and r_squared > 0.5:
        return False, {'reason': 'trending_up', 'slope': normalized_slope, 'r2': r_squared}
    
    details = {
        'amplitude': amplitude,
        'normalized_slope': normalized_slope,
        'r_squared': r_squared,
        'new_high_freq': new_high_freq,
        'consolidation_high': max_high,
        'consolidation_low': min_low,
        'n_days': n,
    }
    
    return True, details


def detect_consolidation(df, date_idx):
    """
    检测某只股票在某个日期是否处于横盘状态。
    
    从当前日期往前回溯，用expanding window寻找横盘区间。
    找到第一段满足横盘条件的连续区间（至少CONSOLIDATION_MIN_DAYS天）。
    
    Parameters
    ----------
    df : DataFrame, 股票数据(time, open, high, low, close, volume)
    date_idx : int, 当前日期在df中的行索引
    
    Returns
    -------
    tuple : (is_consolidating_bool, info_dict)
        info_dict keys:
            - consolidation_high: 横盘区间最高价
            - consolidation_days: 横盘天数
            - avg_volume: 横盘期间平均成交量
            - consolidation_low: 横盘区间最低价
    """
    if date_idx < CONSOLIDATION_MIN_DAYS:
        return False, {}
    
    # 最远回溯到date_idx - CONSOLIDATION_MAX_DAYS
    start_limit = max(0, date_idx - CONSOLIDATION_MAX_DAYS)
    
    # 策略：从最近的CONSOLIDATION_MIN_DAYS开始，逐渐扩展窗口
    # 找到最长的满足横盘条件的区间
    best_result = None
    best_days = 0
    
    for window_size in range(CONSOLIDATION_MIN_DAYS, date_idx - start_limit + 1):
        start_idx = date_idx - window_size
        if start_idx < 0:
            break
        
        segment = df.iloc[start_idx:date_idx]  # 不包含当日（当日用于判断突破）
        
        closes = segment['close'].values
        highs = segment['high'].values
        lows = segment['low'].values
        
        consolidating, details = is_consolidating(closes, highs, lows)
        
        if consolidating:
            # 记录满足条件的最大窗口
            best_result = details
            best_days = window_size
        else:
            # 如果之前找到了横盘区间但现在不满足了，停止扩展
            if best_result is not None:
                break
    
    if best_result is not None:
        # 计算横盘期间的平均成交量
        seg_start = date_idx - best_days
        segment = df.iloc[seg_start:date_idx]
        avg_volume = segment['volume'].mean()

        return True, {
            'consolidation_high': best_result['consolidation_high'],
            'consolidation_low': best_result.get('consolidation_low', 0),
            'consolidation_days': best_days,
            'avg_volume': avg_volume,
            'amplitude': best_result['amplitude'],
            'normalized_slope': best_result['normalized_slope'],
            'r_squared': best_result['r_squared'],
        }
    
    return False, {}


def detect_consolidation_by_date(df, target_date):
    """
    按日期检测横盘状态（便捷接口）。
    
    Parameters
    ----------
    df : DataFrame
    target_date : datetime.date
    
    Returns
    -------
    tuple : (is_consolidating_bool, info_dict)
    """
    # 找到target_date对应的索引
    dates = df['time'].dt.date
    mask = dates <= target_date
    if not mask.any():
        return False, {}
    
    date_idx = mask.sum()  # 截至target_date的数据行数即为date_idx
    
    return detect_consolidation(df, date_idx)
