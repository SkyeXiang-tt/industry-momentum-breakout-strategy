"""
策略参数配置模块
行业动量 + 龙头横盘突破 量化策略
"""
import os

# ===================== 行业动量参数 =====================
INDUSTRY_MOM_WINDOW = 20        # 行业动量计算窗口（天）
INDUSTRY_MOM_THRESHOLD = 0.05   # 行业动量强度阈值（20日涨幅5%）
TOP_INDUSTRY_N = 5              # 筛选前N个动量最强行业

# ===================== 龙头股参数 =====================
LEADER_TOP_N = 5                # 每个行业取前N只龙头
LEADER_LOOKBACK = 60            # 龙头贡献度计算回溯天数
LEADER_TURNOVER_WEIGHT = 0.6    # 成交额权重
LEADER_RETURN_WEIGHT = 0.4      # 涨幅贡献权重

# ===================== 横盘检测参数 =====================
CONSOLIDATION_MIN_DAYS = 20     # 最短横盘天数
CONSOLIDATION_MAX_DAYS = 120    # 最长回溯天数
CONSOLIDATION_RANGE_PCT = 0.15  # 横盘区间最大振幅15%
CONSOLIDATION_SLOPE_THRESHOLD = 0.001  # 归一化斜率阈值

# ===================== 突破信号参数 =====================
BREAKOUT_PRICE_MARGIN = 0.01    # 突破前高幅度1%
BREAKOUT_VOLUME_RATIO = 1.3     # 突破日放量比

# ===================== 持仓管理参数 =====================
TRAILING_MA_PERIOD = 20         # 止盈均线天数
STOP_LOSS_ATR_MULT = 2.0        # ATR止损倍数
ATR_PERIOD = 14                 # ATR周期
MAX_POSITIONS = 10              # 最大同时持仓数
POSITION_SIZE_PCT = 0.1         # 单只仓位上限10%

# ===================== 回测参数 =====================
INITIAL_CAPITAL = 1000000       # 初始资金100万
BUY_COMMISSION = 0.001          # 买入手续费0.1%
SELL_COMMISSION = 0.001         # 卖出手续费0.1%

# ===================== 数据路径 =====================
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DATA_DIRS_2023_2025 = {
    '科创板': os.path.join(BASE_DIR, '科创板_2023_2025', 'kcb_2023_2025'),
    '创业板': os.path.join(BASE_DIR, '创业板_2023_2025', 'cyb_2023_2025'),
}

DATA_DIRS_2026 = {
    '科创板': os.path.join(BASE_DIR, '科创板_2026', 'kcb_2026'),
    '创业板': os.path.join(BASE_DIR, '创业板_2026', 'cyb_2026'),
}

MAPPING_FILE = os.path.join(BASE_DIR, 'strategy', 'data', 'stock_industry_mapping.csv')
