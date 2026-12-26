#!/usr/bin/env python3
"""測試用：量 Gazebo 的真值和 PX4 的時間（M3 01、M3 02）。在 rescue-px4 容器裡跑：

    docker exec rescue-px4 python3 <專案>/sim/measure.py <場景> [秒數，預設 5] [逐筆真值寫到哪個檔案，- 是 stdout] [--truth-only]

印出相機的真實位置（世界座標 ENU）、機身傾角，和 PX4 的 time_boot_ms 跟 Gazebo sim time 差多少。相機在機身的哪裡從機型的
model.sdf 讀，不用另外設。
逐筆真值每行是 sim time（ms）、相機 x、y、z、機身中心 x、y、z（公尺，世界座標 ENU）、機身姿態的四元數 w、x、y、z（FLU → ENU），
可以跟假 server 記的 height 照 timestamp 對，或給 landmark_error.py 用。
用 14540 收 MAVLink，不能跟 fly.py 或 server 同時跑；飛行中要錄真值時加 --truth-only，不收 MAVLink。
"""
import math
import os
import re
import statistics
import sys
import threading
import time

from gz.msgs.pose_v_pb2 import Pose_V
from gz.transport import Node
from pymavlink import mavutil

MODELS = "/opt/px4/Tools/simulation/gz/models"
BASE_UP_M = 0.24  # base_link（機身中心）在模型原點上方（PX4 的 x500_base/model.sdf）
truth_only = "--truth-only" in sys.argv
args = [a for a in sys.argv[1:] if a != "--truth-only"]
world = args[0]
seconds = float(args[1]) if len(args) > 1 else 5.0

lock = threading.Lock()
sim_ms = None
model = None
camera = None  # 相機在 base_link 的位置（FLU）
poses = []


def camera_offset(name):
    text = open(f"{MODELS}/{name}/model.sdf").read()
    found = re.search(r'<link name="camera_link">.*?<pose relative_to="base_link">([^<]*)</pose>', text, re.S)
    return tuple(map(float, found[1].split()[:3]))


def rotate(q, v):
    """向量從機身轉到世界座標"""
    x, y, z = v
    return ((1 - 2 * (q.y ** 2 + q.z ** 2)) * x + 2 * (q.x * q.y - q.w * q.z) * y + 2 * (q.x * q.z + q.w * q.y) * z,
            2 * (q.x * q.y + q.w * q.z) * x + (1 - 2 * (q.x ** 2 + q.z ** 2)) * y + 2 * (q.y * q.z - q.w * q.x) * z,
            2 * (q.x * q.z - q.w * q.y) * x + 2 * (q.y * q.z + q.w * q.x) * y + (1 - 2 * (q.x ** 2 + q.y ** 2)) * z)


def on_pose(message):
    global sim_ms, model, camera
    with lock:
        sim_ms = message.header.stamp.sec * 1000 + message.header.stamp.nsec / 1e6
        for p in message.pose:
            if model is None and re.fullmatch(r"x500_rescue\w*_0", p.name):
                camera = camera_offset(p.name[:-2])
                model = p.name
            if p.name == model:
                q, o = p.orientation, p.position
                base = [a + b for a, b in zip((o.x, o.y, o.z), rotate(q, (0, 0, BASE_UP_M)))]
                eye = [a + b for a, b in zip(base, rotate(q, camera))]
                up_z = rotate(q, (0, 0, 1))[2]
                poses.append((sim_ms, *eye, *base, q.w, q.x, q.y, q.z, math.degrees(math.acos(max(-1.0, min(up_z, 1.0))))))


node = Node()
node.subscribe(Pose_V, f"/world/{world}/dynamic_pose/info", on_pose)
offsets = {"ATTITUDE": [], "LOCAL_POSITION_NED": []}
if truth_only:
    time.sleep(seconds)
else:
    link = mavutil.mavlink_connection("udpin:0.0.0.0:14540")
    time.sleep(1.0)
    with lock:
        poses.clear()
    while link.recv_match(blocking=False) is not None:  # 丟掉量之前排著的舊訊息
        pass
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        m = link.recv_match(type=list(offsets), blocking=True, timeout=0.5)
        with lock:
            if m is not None and sim_ms is not None:
                offsets[m.get_type()].append(m.time_boot_ms - sim_ms)
with lock:
    samples = list(poses)
if not samples:
    print("沒有收到無人機的位置", file=sys.stderr)
    os._exit(1)
report = sys.stderr if len(args) > 2 and args[2] == "-" else sys.stdout
print(f"機型 {model[:-2]}，相機在機身中心的 FLU {camera}", file=report)
for i, name in ((1, "相機 x（east）m"), (2, "相機 y（north）m"), (3, "相機 z（高度）m"), (-1, "傾角 deg")):
    values = [p[i] for p in samples]
    print(f"{name}: 平均 {statistics.fmean(values):.3f}，範圍 {min(values):.3f}～{max(values):.3f}", file=report)
for name, values in offsets.items():
    if values:
        print(f"{name}: {len(values) / seconds:.1f} Hz，time_boot_ms − sim time 中位數 {statistics.median(values):.0f} ms，"
              f"範圍 {min(values):.0f}～{max(values):.0f} ms", file=report)
if len(args) > 2:
    with sys.stdout if args[2] == "-" else open(args[2], "w") as f:
        f.writelines(f"{p[0]:.0f} " + " ".join(f"{v:.4f}" for v in p[1:7]) + " " +
                     " ".join(f"{v:.6f}" for v in p[7:11]) + "\n" for p in samples)
        f.flush()
sys.stdout.flush()
sys.stderr.flush()
os._exit(0)  # gz.transport 的執行緒不會自己結束
