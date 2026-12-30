#!/usr/bin/env python3
"""隨機定點測試（在容器裡跑，由 run.sh 啟動）：代替 PX4 和操作員。

把 Gazebo 裡的無人機移到每個地點上方 4.5 m，用 Gazebo 回報的實際位姿送 MAVLink（速度填 0），
透過假 server 按「確認」，把結果寫到 <資料夾>/res.jsonl，並存一張朝下的彩色畫面 <編號>.ppm。

用法：drive.py <資料夾> <MAVLink port> <點檔> <第幾份> <共幾份>
"""
import json
import math
import os
import re
import socket
import struct
import sys
import time
from collections import deque

from gz.msgs.boolean_pb2 import Boolean
from gz.msgs.image_pb2 import Image
from gz.msgs.pose_pb2 import Pose
from gz.msgs.pose_v_pb2 import Pose_V
from gz.transport import Node

out_dir, port, points_file = sys.argv[1], int(sys.argv[2]), sys.argv[3]
part, parts = int(sys.argv[4]), int(sys.argv[5])
WORLD = "/world/tainan_quake_yule"
CAMERA_HEIGHT_M = 4.5
BASE_LINK_UP_M = 0.24  # base_link 在模型原點上方；PX4 的位置是 base_link
CAMERA_UP_M = 0.09     # 相機在模型原點上方（base_link 下方 0.15 m）

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
seq = 0
now = None  # 最新的 base_link 位置（ENU）
rgb = deque(maxlen=30)


def crc(data):
    c = 0xFFFF
    for b in data:
        t = b ^ (c & 0xFF)
        t = (t ^ (t << 4)) & 0xFF
        c = ((c >> 8) ^ (t << 8) ^ (t << 3) ^ (t >> 4)) & 0xFFFF
    return c


def send_mavlink(msg_id, crc_extra, payload):
    global seq
    body = bytes([len(payload), 0, 0, seq & 255, 1, 1]) + msg_id.to_bytes(3, "little") + payload
    seq += 1
    sock.sendto(b"\xfd" + body + struct.pack("<H", crc(body + bytes([crc_extra]))), ("127.0.0.1", port))


def on_pose(msg):
    """Gazebo 的 ENU 位置、FLU 姿態 → PX4 的 NED、FRD。無人機一直是水平的，只有 yaw。"""
    global now
    for p in msg.pose:
        if p.name != "x500_rescue":
            continue
        q = p.orientation
        yaw = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
        x, y, z = p.position.x, p.position.y, p.position.z + BASE_LINK_UP_M
        t_ms = msg.header.stamp.sec * 1000 + msg.header.stamp.nsec // 1000000
        send_mavlink(30, 39, struct.pack("<I6f", t_ms, 0, 0, math.pi / 2 - yaw, 0, 0, 0))
        send_mavlink(32, 185, struct.pack("<I6f", t_ms, y, x, -z, 0, 0, 0))
        now = (x, y, z)


def on_rgb(msg):
    rgb.append((msg.header.stamp.sec * 1000 + msg.header.stamp.nsec // 1000000, msg.width, msg.height, msg.data))


node = Node()
node.subscribe(Pose_V, WORLD + "/pose/info", on_pose)
node.subscribe(Image, WORLD + "/model/x500_rescue/link/camera_link/sensor/rgb_camera/image", on_rgb)


def move_to(x, y, camera_z):
    m = Pose()
    m.name = "x500_rescue"
    m.position.x, m.position.y, m.position.z = x, y, camera_z - CAMERA_UP_M
    m.orientation.w = 1
    ok, reply = node.request(WORLD + "/set_pose", m, Pose, Boolean, 3000)
    time.sleep(0.45)  # 等舊位置的深度幀過完
    if not (ok and reply.data) or abs(now[0] - x) > 0.02 or abs(now[1] - y) > 0.02:
        sys.exit(f"無人機沒有移到 ({x}, {y})")


server_out = open(out_dir + "/fs.out")
server_cmd = open(out_dir + "/cmd", "w", buffering=1)


def check():
    server_out.seek(0, 2)
    server_cmd.write("check\n")
    deadline = time.time() + 4
    while time.time() < deadline:
        line = server_out.readline()
        if " drop_check " in line:
            return dict(re.findall(r"(\w+)=(\{.*?\}|\S+)", line))
        if not line:
            time.sleep(0.02)
    return {"ok": "timeout"}


deadline = time.time() + 60
while "state=ok" not in open(out_dir + "/fs.out").read():
    if time.time() > deadline:
        sys.exit("60 秒內開發板沒有收到資料")
    time.sleep(0.3)

points = [line.split() for line in open(points_file)]
with open(out_dir + "/res.jsonl", "w") as f:
    for i in range(part, len(points), parts):
        x, y, ground = map(float, points[i][1:4])
        move_to(x, y, ground + CAMERA_HEIGHT_M)
        r = check()
        f.write(json.dumps({"i": i, "ok": r["ok"], "reason": r.get("reason"), "counts": r.get("counts")}) + "\n")
        f.flush()
        _, w, h, data = rgb[-1]
        with open(f"{out_dir}/{i}.ppm", "wb") as image:
            image.write(b"P6\n%d %d\n255\n" % (w, h) + data)
print("done", flush=True)
os._exit(0)  # gz.transport 的執行緒不會自己結束
