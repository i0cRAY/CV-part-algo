#!/usr/bin/env python3
"""放開掛在無人機下面的物資箱，確認它真的掉了才結束（M7 03）。在 rescue-px4 容器裡跑，由 operator_view.py 啟動。

成功印「已投放」、結束代碼 0；失敗把原因印在最後一行、結束代碼 1。只負責放開，能不能投由呼叫端決定。
"""
import math
import os
import re
import threading

from gz.msgs.empty_pb2 import Empty
from gz.msgs.pose_v_pb2 import Pose_V
from gz.transport import Node

from box import ATTACHED_M

BOX = "payload_box"
DRONE = re.compile(r"x500_rescue\w*_0")
POSES = re.compile(r"/world/[^/]+/dynamic_pose/info")
POSE_TIMEOUT_S = 5
RETRY_S = 0.5     # 剛 advertise 時 Gazebo 可能還沒連上，第一次會漏掉，所以重複送
RETRIES = 6

changed = threading.Condition()
distance_m = None  # 箱子中心離機身中心多遠


def finish(message, code):
    print(message, flush=True)
    os._exit(code)  # gz.transport 的執行緒不會自己結束


def on_pose(message):
    global distance_m
    drone = next((p.position for p in message.pose if DRONE.fullmatch(p.name)), None)
    box = next((p.position for p in message.pose if p.name == BOX), None)
    if drone is not None and box is not None:
        with changed:
            distance_m = math.dist((drone.x, drone.y, drone.z), (box.x, box.y, box.z))
            changed.notify()


node = Node()
topic = next(filter(POSES.fullmatch, node.topic_list()), None)
if topic is None:
    finish("模擬沒有在跑", 1)
releaser = node.advertise("/payload/release", Empty)
node.subscribe(Pose_V, topic, on_pose)
with changed:
    if not changed.wait_for(lambda: distance_m is not None, POSE_TIMEOUT_S):
        finish("模擬裡找不到物資箱", 1)
    if distance_m > ATTACHED_M:
        finish("箱子已經不在機身上，要再投得重開模擬", 1)
    for _ in range(RETRIES):
        releaser.publish(Empty())
        if changed.wait_for(lambda: distance_m > ATTACHED_M, RETRY_S):
            finish("已投放", 0)
finish("箱子沒有往下掉", 1)
