"""物資箱相對機身中心的位置（M3 05、discussion G2a）。給 measure.py 用，不依賴 Gazebo，測試在 box_test.py。"""
import math
import statistics

ATTACHED_M = 0.3   # 箱子中心離機身中心這麼遠以內才算還掛著；x500_rescue_grip 掛著時是 0.19 m
FALLING_M = 0.05   # 箱子比掛著時低這麼多就算已經離開機身


def report_box(samples, release):
    """回傳要印的每一行。samples 的每一筆是同一時刻的機身中心、箱子中心（公尺，世界座標 ENU）、箱子相對機身中心的 FLU。
    release 是量的期間有沒有釋放箱子"""
    if math.dist(samples[0][0], samples[0][1]) > ATTACHED_M:
        return ["開始量時箱子已經不在機身上"]
    hung = samples
    if release:
        hung_up_m = samples[0][2][2]
        left = next((i for i, s in enumerate(samples) if s[2][2] < hung_up_m - FALLING_M), None)
        if left is None:
            return ["箱子沒有往下掉（沒有釋放，或機身還在地上）"]
        hung = samples[:left]
    lines = []
    for i, name in enumerate(("前", "左", "上")):
        values = [s[2][i] for s in hung]
        lines.append(f"箱子在機身中心的{name} m: 平均 {statistics.fmean(values):+.4f}，範圍 {min(values):+.4f}～{max(values):+.4f}")
    lines.append(f"箱子離機身中心正下方的水平距離: 最大 {max(math.dist(s[0][:2], s[1][:2]) for s in hung):.4f} m")
    if release:
        base, box, _ = samples[left]
        lines.append(f"釋放後：剛離開時在機身中心旁邊 {math.dist(base[:2], box[:2]):.4f} m（機身高度 {base[2]:.2f} m）")
    return lines
