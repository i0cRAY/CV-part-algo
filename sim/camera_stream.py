#!/usr/bin/env python3
"""把無人機朝下的彩色畫面和真實姿態寫到 stdout（M7 01）。在 rescue-px4 容器裡跑，由 operator_view.py 啟動。

用法：camera_stream.py [--rtp 主機:port]。加 --rtp 時彩色畫面改用 GStreamer 送到那裡（M7 04，格式見 video_stream.py），
stdout 只剩姿態。

格式見 camera_feed.py。stdin 關掉就結束，所以要用 docker exec -i：主機那一端沒了，容器裡看 stdout 不一定知道。
"""
import collections
import os
import re
import sys
import threading

from gz.msgs.image_pb2 import Image, PixelFormatType
from gz.msgs.pose_v_pb2 import Pose_V
from gz.transport import Node

from camera_feed import IMAGE, IMAGE_FORMAT, POSE, POSE_FORMAT
from drone_pose import camera_offset, truth_row
from video_stream import VideoSender

TOPIC = re.compile(r"/world/([^/]+)/model/((x500_rescue\w*)_0)/link/camera_link/sensor/rgb_camera/image")
MAX_WAITING_IMAGES = 2  # 寫不及時丟舊的，畫面才不會越來越慢

ready = threading.Condition()
poses, images = collections.deque(), collections.deque(maxlen=MAX_WAITING_IMAGES)


def stop(message=""):
    print(message, end="\n" if message else "", file=sys.stderr, flush=True)
    os._exit(1 if message else 0)  # gz.transport 的執行緒不會自己結束


def stamp_ms(message):
    return message.header.stamp.sec * 1000 + message.header.stamp.nsec / 1e6


def stop_when_stdin_closes():
    sys.stdin.buffer.read()
    stop()


threading.Thread(target=stop_when_stdin_closes, daemon=True).start()
sender = None
if len(sys.argv) == 3 and sys.argv[1] == "--rtp":
    try:
        sender = VideoSender(*sys.argv[2].split(":"))
    except (ImportError, ValueError) as error:
        stop(f"容器裡沒有 GStreamer 的 Python 套件，要重建 rescue-px4（{error}）")
elif len(sys.argv) != 1:
    stop("用法：camera_stream.py [--rtp 主機:port]")
node = Node()
found = next(filter(None, map(TOPIC.fullmatch, node.topic_list())), None)
if found is None:
    stop("找不到無人機的彩色相機")
world, model, model_type = found.groups()
camera = camera_offset(model_type)


def on_pose(message):
    for pose in message.pose:
        if pose.name == model:
            with ready:
                poses.append(truth_row(stamp_ms(message), pose, camera))
                ready.notify()


def on_image(message):
    with ready:
        images.append(message)
        ready.notify()


node.subscribe(Pose_V, f"/world/{world}/dynamic_pose/info", on_pose)
node.subscribe(Image, found[0], on_image)
try:
    while True:
        with ready:
            ready.wait_for(lambda: poses or images)
            rows, frames = list(poses), list(images)
            poses.clear()
            images.clear()
        for row in rows:
            sys.stdout.buffer.write(POSE + POSE_FORMAT.pack(*row))
        for frame in frames:
            if frame.pixel_format_type != PixelFormatType.Value("RGB_INT8") or len(frame.data) != frame.width * frame.height * 3:
                stop("彩色影像不是 RGB_INT8，或長度不對")
            if sender is not None:
                sender.send(int(stamp_ms(frame)), frame.width, frame.height, frame.data)
            else:
                sys.stdout.buffer.write(IMAGE + IMAGE_FORMAT.pack(int(stamp_ms(frame)), frame.width, frame.height) + frame.data)
        if sender is not None and (error := sender.error()) is not None:
            stop(f"GStreamer 送不出去：{error}")
        sys.stdout.buffer.flush()
except BrokenPipeError:
    stop()
