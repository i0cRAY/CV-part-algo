"""讀開發板程式的錄檔（--record，格式見 src/link/recording.h）。給 recording_stats.py 和 landmark_error.py 用。"""
import array
import struct
import sys
from typing import NamedTuple, Optional

ATTITUDE, POSITION = 30, 32  # MAVLink 訊息編號，POSITION 是 LOCAL_POSITION_NED
HEAD = 20  # TCP 幀表頭（spec §4）


class Frame(NamedTuple):
    received_s: float  # 收到的本機時間
    sim_ms: int
    width: int
    height: int
    depth_mm: array.array  # 降採樣後的深度，0 是無效
    latest_attitude_ms: Optional[int]  # 收到這一幀時最新一筆 ATTITUDE 的 time_boot_ms


def read_recording(path):
    """回傳 (frames, mavlink)。mavlink[編號] 的每一筆是 (收到的本機時間 s, time_boot_ms, 三個 float)：
    ATTITUDE 是 roll、pitch、yaw（rad），LOCAL_POSITION_NED 是 x、y、z（m）"""
    data = open(path, "rb").read()
    magic, version, _, width, height = struct.unpack_from("<4sHIHH", data)
    if magic != b"DBRC" or version != 2:
        sys.exit(f"{path} 不是版本 2 的錄檔")
    at = struct.calcsize("<4sHIHH")
    tcp = b""
    frames, mavlink = [], {ATTITUDE: [], POSITION: []}
    while at + 13 <= len(data):
        kind, now_ns, size = struct.unpack_from("<BqI", data, at)
        body = data[at + 13:at + 13 + size]
        at += 13 + size
        now = now_ns / 1e9
        if kind in (5, 6):  # 種類編號見 src/link/recording.cpp 的 to_code。斷線、連上：下一個位元組是新的幀
            tcp = b""
        elif kind == 1:  # tcp_bytes
            tcp += body
            while len(tcp) >= HEAD:
                payload, _, stamp = struct.unpack_from("<IIQ", tcp)
                if len(tcp) < HEAD + payload:
                    break
                depth = array.array("H", tcp[HEAD:HEAD + payload])
                if sys.byteorder == "big":
                    depth.byteswap()
                tcp = tcp[HEAD + payload:]
                latest = mavlink[ATTITUDE][-1][1] if mavlink[ATTITUDE] else None
                frames.append(Frame(now, stamp, width, height, depth, latest))
        elif kind == 2:  # mavlink
            i = 0
            while i + 12 <= len(body) and body[i] == 0xFD:  # 一個 datagram 可能有好幾則 MAVLink 2
                length, number = body[i + 1], int.from_bytes(body[i + 7:i + 10], "little")
                if number in mavlink:  # MAVLink 2 會省略結尾的 0
                    fields = body[i + 10:i + 10 + min(length, 16)].ljust(16, b"\0")
                    stamp, *values = struct.unpack("<I3f", fields)
                    mavlink[number].append((now, stamp, values))
                i += 12 + length + (13 if body[i + 2] & 1 else 0)
    return frames, mavlink
