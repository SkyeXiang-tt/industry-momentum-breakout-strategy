# 行业动量 + 龙头横盘突破 量化策略

基于行业动量筛选 + 龙头股识别 + 横盘突破检测的 A 股量化交易策略，覆盖科创板（688）和创业板（300）。

## 策略逻辑

1. **行业动量筛选**：计算各行业成交额加权收益率，选取 20 日动量排名前 N 的强势行业
2. **龙头股识别**：在每个强势行业中，基于成交额贡献度（主导）和涨幅贡献（辅助）识别龙头股
3. **横盘检测**：使用三重判定条件检测龙头股是否处于横盘整理区间：
   - 区间振幅有限（< 15%）
   - 线性回归斜率接近零
   - 新高频率低（排除单边上涨）
4. **突破信号**：横盘期内收盘价突破前高且成交量放大时生成买入信号
5. **持仓管理**：ATR 止损 + 20 日均线止盈，最大持仓 10 只，单只仓位上限 10%

## 文件结构

```
strategy/
├── __init__.py              # 包初始化
├── config.py                # 策略参数配置
├── data_loader.py           # 数据加载器（CSV → DataFrame）
├── build_mapping.py         # 构建股票-行业映射表
├── industry_momentum.py     # 行业动量计算
├── leader_stock.py          # 龙头股识别
├── consolidation.py         # 横盘检测（核心算法）
├── breakout_signal.py       # 突破信号生成
├── position_manager.py      # 持仓管理与止损止盈
├── backtest_engine.py       # 回测引擎
├── run_backtest.py          # 2023-2025 回测入口
├── run_test_2026.py         # 2026 测试入口
├── diagnose_688012.py       # 诊断脚本（分析个股信号缺失原因）
└── data/
    └── stock_industry_mapping.csv  # 股票-行业映射表
```

## 使用方法

### 准备数据

将 A 股交易数据解压到项目根目录，目录结构应为：

```
量化策略/
├── 科创板_2023_2025/kcb_2023_2025/   # 科创板 2023-2025 数据
├── 科创板_2026/kcb_2026/             # 科创板 2026 数据
├── 创业板_2023_2025/cyb_2023_2025/   # 创业板 2023-2025 数据
└── 创业板_2026/cyb_2026/             # 创业板 2026 数据
```

每个目录下包含按行业分组批量导出的 CSV 文件，格式：`g{分组号}_batch{批次号}.csv`，需包含列：`thscode, time, open, high, low, close, volume`。

### 运行回测

```bash
# 2023-2025 回测
python -m strategy.run_backtest

# 2026 测试（使用 2025 下半年数据预热）
python -m strategy.run_test_2026
```

### 调整参数

编辑 `strategy/config.py` 修改策略参数，关键参数包括：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `INDUSTRY_MOM_WINDOW` | 20 | 行业动量计算窗口（天） |
| `INDUSTRY_MOM_THRESHOLD` | 0.05 | 行业动量强度阈值 |
| `TOP_INDUSTRY_N` | 5 | 筛选前 N 个动量最强行业 |
| `CONSOLIDATION_MIN_DAYS` | 20 | 最短横盘天数 |
| `CONSOLIDATION_RANGE_PCT` | 0.15 | 横盘区间最大振幅 |
| `BREAKOUT_VOLUME_RATIO` | 1.3 | 突破日放量比 |
| `MAX_POSITIONS` | 10 | 最大同时持仓数 |

## 依赖

- Python 3.8+
- pandas
- numpy
- scipy
