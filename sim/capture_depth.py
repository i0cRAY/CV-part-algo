#!/usr/bin/env python3
"""測試用：連續存 Gazebo 降採樣前的深度影像，給 depth_noise.py 用（M3 05）。在 rescue-px4 容器裡跑，寫到 stdout：

    docker exec rescue-px4 python3 <專案>/sim/capture_depth.py [幀數，預設 30] > raw.bin

每一幀是 sim time（ms，uint64）、寬、高（uint32），接著寬 × 高個 float32 深度（公尺），都是 little-endian。
"""
import os
import queue
import struct
import sys

from gz.msgs.image_pb2 import Image, PixelFormatType
from gz.transport import Node

TOPIC = "/depth_camera"  # 跟橋接程式的預設一樣
TIMEOUT_S = 10

count = int(sys.argv[1]) if len(sys.argv) > 1 else 30
images = queue.Queue()
node = Node()
node.subscribe(Image, TOPIC, images.put)
for _ in range(count):
    try:
        image = images.get(timeout=TIMEOUT_S)
    except queue.Empty:
        print(f"{TIMEOUT_S} 秒沒有收到 {TOPIC}", file=sys.stderr)
        os._exit(1)
    if image.pixel_format_type != PixelFormatType.Value("R_FLOAT32") or len(image.data) != image.width * image.height * 4:
        print("深度影像不是 R_FLOAT32，或長度不對", file=sys.stderr)
        os._exit(1)
    stamp_ms = image.header.stamp.sec * 1000 + image.header.stamp.nsec // 1_000_000  # 跟橋接程式一樣捨去到毫秒
    sys.stdout.buffer.write(struct.pack("<QII", stamp_ms, image.width, image.height) + image.data)
sys.stdout.flush()
os._exit(0)  # gz.transport 的執行緒不會自己結束
