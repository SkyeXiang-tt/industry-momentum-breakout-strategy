"""
诊断脚本：分析为什么688012.SH未被捕获
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import numpy as np
from datetime import date

from strategy.config import (
    DATA_DIRS_2023_2025, DATA_DIRS_2026,
    INDUSTRY_MOM_WINDOW, TOP_INDUSTRY_N, LEADER_TOP_N,
    CONSOLIDATION_MIN_DAYS, CONSOLIDATION_MAX_DAYS,
    CONSOLIDATION_RANGE_PCT, CONSOLIDATION_SLOPE_THRESHOLD,
    BREAKOUT_PRICE_MARGIN, BREAKOUT_VOLUME_RATIO,
)
from strategy.data_loader import load_all_data, detect_data_dirs
from strategy.industry_momentum import calc_all_industry_momentum, rank_industries
from strategy.leader_stock import get_leaders
from strategy.consolidation import detect_consolidation, is_consolidating

TARGET = '688012.SH'


def main():
    print("加载数据...")
    data_dirs_2026 = detect_data_dirs('2026')
    data_dirs_2025 = detect_data_dirs('2023_2025')

    all_data_2025 = load_all_data(data_dirs_2025)
    all_data_2026 = load_all_data(data_dirs_2026)

    # 合并
    all_data = {}
    for key in set(list(all_data_2025.keys()) + list(all_data_2026.keys())):
        merged = {}
        if key in all_data_2025:
            for c, df in all_data_2025[key].items():
                merged[c] = df
        if key in all_data_2026:
            for c, df in all_data_2026[key].items():
                if c in merged:
                    combined = pd.concat([merged[c], df], ignore_index=True)
                    combined = combined.dropna(subset=['close'])
                    combined = combined.drop_duplicates(subset='time').sort_values('time').reset_index(drop=True)
                    merged[c] = combined
                else:
                    merged[c] = df
        all_data[key] = merged

    # 找到688012.SH所在分组
    target_key = None
    target_df = None
    for key, sd in all_data.items():
        if TARGET in sd:
            target_key = key
            target_df = sd[TARGET].dropna(subset=['close']).reset_index(drop=True)
            break
    if target_key is None:
        print(f"[ERROR] {TARGET} 未在数据中找到")
        return

    board, group_id = target_key
    print(f"\n[INFO] {TARGET} 所属: {board}, g{group_id}")
    print(f"  数据行数: {len(target_df)}")
    print(f"  日期范围: {target_df['time'].min().date()} -> {target_df['time'].max().date()}")

    # 计算行业动量
    print("\n计算行业动量...")
    all_mom = calc_all_industry_momentum(all_data)
    print(f"共 {len(all_mom)} 个行业有动量数据")

    # 关键时间点
    test_dates = [
        date(2025, 12, 1), date(2025, 12, 15), date(2025, 12, 18),
        date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7),
        date(2026, 1, 8), date(2026, 1, 12), date(2026, 1, 15),
        date(2026, 1, 16), date(2026, 1, 19), date(2026, 1, 20),
        date(2026, 4, 27), date(2026, 4, 28), date(2026, 4, 30),
        date(2026, 5, 13), date(2026, 5, 15),
    ]

    for d in test_dates:
        # 1. 检查行业排名
        top = rank_industries(d, all_mom, top_n=20)  # 看前20确认
        in_top_n = False
        rank_pos = None
        for i, (b, g, v) in enumerate(top):
            if (b, g) == (board, group_id):
                rank_pos = i + 1
                if i < TOP_INDUSTRY_N:
                    in_top_n = True
                break
        print(f"\n=== 日期 {d} ===")
        if rank_pos is not None:
            print(f"  行业排名: 第{rank_pos}名/共{len(top)}, 动量={top[rank_pos-1][2]*100:.2f}%, "
                  f"在前{TOP_INDUSTRY_N}内: {in_top_n}")
        else:
            print(f"  行业排名: 未上榜（动量为负或缺失）")

        # 显示前N行业
        print(f"  前{TOP_INDUSTRY_N}行业: ", end='')
        for i, (b, g, v) in enumerate(top[:TOP_INDUSTRY_N]):
            mark = '*' if (b, g) == (board, group_id) else ''
            print(f"{b[:1]}g{g}({v*100:.1f}%){mark}", end=' ')
        print()

        # 2. 检查龙头
        leaders = get_leaders(all_data, group_id, board, d, top_n=20)
        leader_pos = None
        for i, (code, score) in enumerate(leaders):
            if code == TARGET:
                leader_pos = i + 1
                break
        if leader_pos:
            top_leaders_str = ','.join([f"{c}({s:.2f})" for c, s in leaders[:5]])
            print(f"  龙头排名: 第{leader_pos}名/共{len(leaders)}, "
                  f"前{LEADER_TOP_N}: {leader_pos<=LEADER_TOP_N}")
            print(f"  前5龙头: {top_leaders_str}")
        else:
            print(f"  龙头排名: 未入选")

        # 3. 横盘检测
        mask = target_df['time'].dt.date == d
        if not mask.any():
            print(f"  当日无数据")
            continue
        date_idx = mask.idxmax()
        is_consol, consol_info = detect_consolidation(target_df, date_idx)
        if is_consol:
            print(f"  横盘: 是, 天数={consol_info['consolidation_days']}, "
                  f"高点={consol_info['consolidation_high']:.2f}, "
                  f"低点={consol_info['consolidation_low']:.2f}, "
                  f"振幅={consol_info['amplitude']*100:.2f}%, "
                  f"斜率={consol_info['normalized_slope']:.4f}, "
                  f"R²={consol_info['r_squared']:.3f}")
            # 4. 突破条件
            current = target_df.iloc[date_idx]
            high = consol_info['consolidation_high']
            price_th = high * (1 + BREAKOUT_PRICE_MARGIN)
            avg_vol = consol_info['avg_volume']
            vol_th = avg_vol * BREAKOUT_VOLUME_RATIO
            print(f"    当日收盘={current['close']:.2f} (阈值>{price_th:.2f}): "
                  f"{'✓' if current['close']>price_th else '✗'}")
            print(f"    当日量={current['volume']:.0f} (阈值>{vol_th:.0f}, "
                  f"平均={avg_vol:.0f}): {'✓' if current['volume']>vol_th else '✗'}")
        else:
            # 尝试用各种窗口手动测试
            print(f"  横盘: 否")
            # 测试2025-12月段是否横盘
            for w in [25, 30, 40, 50, 60]:
                if date_idx < w:
                    continue
                seg = target_df.iloc[date_idx - w:date_idx]
                cs = seg['close'].values
                hs = seg['high'].values
                ls = seg['low'].values
                ic, dt = is_consolidating(cs, hs, ls)
                if ic:
                    print(f"    手测w={w}: 横盘! days={w} amp={dt['amplitude']*100:.2f}% "
                          f"slope={dt['normalized_slope']:.4f}")
                else:
                    print(f"    手测w={w}: {dt.get('reason','-')} "
                          f"amp={(np.max(hs)-np.min(ls))/np.mean(cs)*100:.2f}%")


if __name__ == '__main__':
    main()
