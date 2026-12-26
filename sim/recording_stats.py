#!/usr/bin/env python3
"""測試用：從開發板程式的錄檔（--record，格式見 src/link/recording.h）算實際頻率和時間差（M3 01）。

用法：recording_stats.py <錄檔>
"""
import statistics
import sys

from recording import ATTITUDE, POSITION, read_recording

frames, mavlink = read_recording(sys.argv[1])
diffs = [f.latest_attitude_ms - f.sim_ms for f in frames if f.latest_attitude_ms is not None]


def rate(name, samples):
    if len(samples) < 2:
        print(f"{name}: 只收到 {len(samples)} 則")
        return
    gaps = [b[0] - a[0] for a, b in zip(samples, samples[1:])]
    sim = [b[1] - a[1] for a, b in zip(samples, samples[1:])]
    print(f"{name}: {len(samples)} 則，{1 / statistics.fmean(gaps):.1f} Hz，最長間隔 {max(gaps) * 1000:.0f} ms；"
          f"sim time 間隔中位數 {statistics.median(sim):.0f} ms")


rate("深度", [(f.received_s, f.sim_ms) for f in frames])
rate("ATTITUDE", [m[:2] for m in mavlink[ATTITUDE]])
rate("LOCAL_POSITION_NED", [m[:2] for m in mavlink[POSITION]])
if diffs:
    print(f"收到深度幀時，最新 ATTITUDE 的 time_boot_ms − 幀的 timestamp：中位數 {statistics.median(diffs):.0f} ms，"
          f"範圍 {min(diffs):.0f}～{max(diffs):.0f} ms")
