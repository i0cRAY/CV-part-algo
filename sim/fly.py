#!/usr/bin/env python3
"""測試用：讓 PX4 SITL 飛到指定位置懸停（M3 01）。在 rescue-px4 容器裡跑，用 fly.sh 啟動。

用法：fly.py <north 公尺> <east 公尺> <相機離地 公尺> [巡航高度 公尺] [--yaw 度] [--speed 公尺/秒]
  在地上時先解鎖。離目標超過 1 m 時先垂直升到巡航高度（預設是現在的高度和目標高度取大的），平移到正上方，再垂直下降。
  到了切回 Hold 懸停就結束，下次再執行會從那裡接著飛。機頭預設朝東（跟 Gazebo 組的腳本一樣），
  --yaw 改方向：0 北、90 東、180 南、270 西。
  --speed：從現在的位置等速直線飛到目標（量移動中的座標誤差，M3 02），要先在空中，不經過巡航高度。

座標是 PX4 的 NED，原點是起飛點：north = Gazebo 世界 +Y，east = 世界 +X。高度假設目標的地面跟起飛點一樣高。
跟 server 用同一個 port 14540，不能同時跑。manual.py（手動操控）也用這裡的函式。
"""
import argparse
import fcntl
import math
import sys
import time

from pymavlink import mavutil

M = mavutil.mavlink
CAMERA_UP_M = 0.09       # 在地上時相機離地：base_link 離地 0.24 m，相機在它下方 0.15 m（x500_rescue、x500_rescue_grip 都是）
REACHED_M = 0.15         # 位置差小於這個、速度小於 REACHED_MPS、機頭也轉到了，連續 STABLE_S 秒才算到了
REACHED_MPS = 0.1
REACHED_YAW_RAD = math.radians(2.0)
STABLE_S = 2.0
LINK_LOST_S = 3.0
SETPOINT_S = 0.05        # offboard 要一直收到設定點，不能慢於 2 Hz
IGNORE_ALL_BUT_POSITION_VELOCITY_YAW = 0b100111000000
IGNORE_YAW_RATE = 0b100000000000
ACCELERATION_MPS2 = 0.5  # --speed 起步和煞車的加速度。實測傾角最大 4.6～5.1°，在 tilted 的 5° 邊緣，不能再大
PX4_OFFBOARD = 6
PX4_AUTO, PX4_AUTO_LOITER = 4, 3

# port 14540 可以被兩支程式重複綁，不會報錯，兩邊會一起對無人機下指令，所以用檔案鎖擋。程式結束時自動放開
control_lock = open("/tmp/rescue-control.lock", "w")
try:
    fcntl.flock(control_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    sys.exit("另一支程式正在控制無人機（fly.py 或備案視窗的手動操控），等它結束再試")

link = mavutil.mavlink_connection("udpin:0.0.0.0:14540", source_system=245)
state = {}


def pump(seconds):
    """收訊息到時間到，只留每種最新的一則"""
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        message = link.recv_match(blocking=True, timeout=left)
        if message is not None:
            state[message.get_type()] = message


def command(name, *params):
    """送指令，等 PX4 接受；拒絕時（例如還沒準備好解鎖）每秒重試，最多 60 秒"""
    number = getattr(M, name)
    for _ in range(60):
        state.pop("COMMAND_ACK", None)
        link.mav.command_long_send(link.target_system, link.target_component, number, 0, *params, *[0] * (7 - len(params)))
        for _ in range(20):
            send_setpoint()
            pump(SETPOINT_S)
            ack = state.get("COMMAND_ACK")
            if ack is not None and ack.command == number and ack.result == M.MAV_RESULT_ACCEPTED:
                return
    sys.exit(f"PX4 沒有接受 {name}")


target = None
velocity = (0.0, 0.0, 0.0)
acceleration = None  # 只有 manual.py 會給，None 是不送
yaw_rad = 0.0


def send_setpoint():
    link.mav.set_position_target_local_ned_send(0, link.target_system, link.target_component, M.MAV_FRAME_LOCAL_NED,
                                                IGNORE_ALL_BUT_POSITION_VELOCITY_YAW if acceleration is None else IGNORE_YAW_RATE,
                                                *target, *velocity, *(acceleration or (0, 0, 0)), yaw_rad, 0)


def go_to(north, east, down, timeout_s=120):
    global target
    target = (north, east, down)
    print(f"飛往 north {north:.2f} east {east:.2f} down {down:.2f}", flush=True)
    deadline = time.monotonic() + timeout_s
    stable_since = None
    p, received = state["LOCAL_POSITION_NED"], time.monotonic()
    while time.monotonic() < deadline:
        send_setpoint()
        state.pop("LOCAL_POSITION_NED", None)
        pump(SETPOINT_S)
        if "LOCAL_POSITION_NED" not in state:  # 不能拿舊位置判斷到了沒
            if time.monotonic() - received > LINK_LOST_S:
                sys.exit(f"{LINK_LOST_S:.0f} 秒沒有收到 PX4 的位置，連線斷了")
            continue
        p, received = state["LOCAL_POSITION_NED"], time.monotonic()
        ok = math.dist((p.x, p.y, p.z), target) < REACHED_M and math.hypot(p.vx, p.vy, p.vz) < REACHED_MPS
        ok = ok and abs(math.remainder(state["ATTITUDE"].yaw - yaw_rad, 2 * math.pi)) < REACHED_YAW_RAD
        stable_since = (stable_since or time.monotonic()) if ok else None
        if stable_since is not None and time.monotonic() - stable_since > STABLE_S:
            return
    hold()
    sys.exit(f"{timeout_s} 秒內沒有到，差 {math.dist((p.x, p.y, p.z), target):.2f} m，已切回 Hold")


def ramp_distance_m(speed_mps):
    """從 0 加速到 speed_mps（或從 speed_mps 停下）要飛的距離"""
    return speed_mps ** 2 / (2 * ACCELERATION_MPS2)


def fly_line(north, east, down, speed_mps):
    """設定點從現在的位置沿直線等速移到目標：頭尾各用 ACCELERATION_MPS2 加速、減速，中間維持 speed_mps。
    距離要大於兩段 ramp_distance_m，由 main 在切 offboard 之前檢查"""
    global target, velocity
    start = target
    distance = math.dist(start, (north, east, down))
    ramp_m = ramp_distance_m(speed_mps)
    direction = [(b - a) / distance for a, b in zip(start, (north, east, down))]
    ramp_s = speed_mps / ACCELERATION_MPS2
    cruise_s = (distance - 2 * ramp_m) / speed_mps
    began, announced = time.monotonic(), False
    while (t := time.monotonic() - began) < 2 * ramp_s + cruise_s:
        if t < ramp_s:
            speed, travelled = ACCELERATION_MPS2 * t, ACCELERATION_MPS2 * t * t / 2
        elif t < ramp_s + cruise_s:
            speed, travelled = speed_mps, ramp_m + speed_mps * (t - ramp_s)
            if not announced:
                print(f"等速 {speed_mps} m/s，{cruise_s:.1f} 秒", flush=True)
                announced = True
        else:
            left = 2 * ramp_s + cruise_s - t
            speed, travelled = ACCELERATION_MPS2 * left, distance - ACCELERATION_MPS2 * left * left / 2
        target = tuple(a + d * travelled for a, d in zip(start, direction))
        velocity = tuple(d * speed for d in direction)
        send_setpoint()
        pump(SETPOINT_S)
    velocity = (0.0, 0.0, 0.0)


def hold():
    command("MAV_CMD_DO_SET_MODE", M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, PX4_AUTO, PX4_AUTO_LOITER)


def main():
    # 目標可以是負的，argparse 會把 -2.2 這種當成數字
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("north", "east", "camera_m"):
        parser.add_argument(name, type=float)
    parser.add_argument("cruise_m", type=float, nargs="?")
    parser.add_argument("--yaw", type=float, default=90.0)
    parser.add_argument("--speed", type=float)
    args = parser.parse_args()
    if args.speed is not None and args.speed <= 0:
        parser.error("--speed 要大於 0")
    north, east = args.north, args.east
    down = -(args.camera_m - CAMERA_UP_M)
    global target, yaw_rad
    yaw_rad = math.remainder(math.radians(args.yaw), 2 * math.pi)
    if link.wait_heartbeat(timeout=10) is None:
        sys.exit("10 秒內沒有收到 PX4 的 heartbeat")
    deadline = time.monotonic() + 60
    while "LOCAL_POSITION_NED" not in state or "ATTITUDE" not in state:
        pump(0.5)
        if time.monotonic() > deadline:
            sys.exit("60 秒內 PX4 沒有位置或姿態")
    pump(1.5)
    here = state["LOCAL_POSITION_NED"]
    cruise_down = min(here.z, down) if args.cruise_m is None else -args.cruise_m
    armed = state["HEARTBEAT"].base_mode & M.MAV_MODE_FLAG_SAFETY_ARMED
    if args.speed is not None and not armed:
        sys.exit("--speed 要先在空中，先不加 --speed 飛到起點")
    # 要在切 offboard 之前檢查：切過去再結束，PX4 收不到設定點會觸發 failsafe，自己返航降落
    if args.speed is not None:
        distance_m = math.dist((here.x, here.y, here.z), (north, east, down))
        needed_m = 2 * ramp_distance_m(args.speed)
        if distance_m <= needed_m:
            sys.exit(f"距離 {distance_m:.1f} m 太短，加速到 {args.speed} m/s 再停下要 {needed_m:.1f} m，沒有動，繼續懸停")

    target = (here.x, here.y, here.z)
    for _ in range(20):  # 切 offboard 之前要先有設定點
        send_setpoint()
        pump(SETPOINT_S)
    command("MAV_CMD_DO_SET_MODE", M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, PX4_OFFBOARD)
    if not armed:
        command("MAV_CMD_COMPONENT_ARM_DISARM", 1)
    if args.speed is not None:
        fly_line(north, east, down, args.speed)
    elif math.hypot(north - here.x, east - here.y) > 1.0:
        go_to(here.x, here.y, cruise_down)
        go_to(north, east, cruise_down)
    go_to(north, east, down)
    hold()
    print("到了，懸停中", flush=True)


if __name__ == "__main__":
    main()
