#!/usr/bin/env python3
"""手動操控 PX4 SITL（M7 02）。在 rescue-px4 容器裡跑，由 operator_view.py 用 docker exec -i 啟動。

stdin 每 0.1 秒一行按鍵狀態「前 右 上 右轉」，每個是 −1、0、1（manual_control.parse_stick）。放開就停住懸停。
stdin 關掉（視窗關掉或當掉）、或 30 秒沒有按鍵時，切回 Hold 懸停並結束。要先在空中，不會避開建築。
"""
import sys
import threading
import time

import fly
from manual_control import ManualControl, Stick, parse_stick

RELEASED = Stick(0, 0, 0, 0)
STICK_TIMEOUT_S = 0.5  # 這麼久沒收到按鍵狀態就當作放開
IDLE_EXIT_S = 30       # 這麼久沒按就交出控制，才能在終端機用 fly.sh
READY_TIMEOUT_S = 10


class Sticks:
    """在另一個執行緒讀 stdin，只留最新的狀態"""

    def __init__(self):
        self.latest = (RELEASED, time.monotonic())
        self.closed = False
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        for line in sys.stdin:
            self.latest = (parse_stick(line), time.monotonic())
        self.closed = True

    def now(self):
        stick, received_s = self.latest
        return stick if time.monotonic() - received_s < STICK_TIMEOUT_S else RELEASED


def position():
    p = fly.state["LOCAL_POSITION_NED"]
    return p.x, p.y, p.z


def take_over():
    """等到位置和姿態，切到 offboard，停在現在的位置"""
    if fly.link.wait_heartbeat(timeout=READY_TIMEOUT_S) is None:
        sys.exit("沒有收到 PX4 的 heartbeat")
    deadline = time.monotonic() + READY_TIMEOUT_S
    while not {"HEARTBEAT", "LOCAL_POSITION_NED", "ATTITUDE"} <= fly.state.keys():
        fly.pump(fly.SETPOINT_S)
        if time.monotonic() > deadline:
            sys.exit("PX4 沒有位置或姿態")
    if not fly.state["HEARTBEAT"].base_mode & fly.M.MAV_MODE_FLAG_SAFETY_ARMED:
        sys.exit("還在地上，先用 sim/fly.sh 起飛")
    control = ManualControl(position(), fly.state["ATTITUDE"].yaw)
    fly.target, fly.yaw_rad = control.target, control.yaw_rad
    for _ in range(20):  # 切 offboard 之前要先有設定點
        fly.send_setpoint()
        fly.pump(fly.SETPOINT_S)
    fly.command("MAV_CMD_DO_SET_MODE", fly.M.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED, fly.PX4_OFFBOARD)
    fly.state.pop("HEARTBEAT", None)  # 之後的 heartbeat 才看得出 PX4 有沒有自己換模式
    return control


def steer(control, sticks):
    """一直操控到視窗關掉或太久沒按"""
    stepped_s = received_s = used_s = time.monotonic()
    while not sticks.closed:
        fly.state.pop("LOCAL_POSITION_NED", None)
        fly.pump(fly.SETPOINT_S)
        now_s = time.monotonic()
        heartbeat = fly.state.get("HEARTBEAT")
        if heartbeat is not None and heartbeat.custom_mode >> 16 & 0xFF != fly.PX4_OFFBOARD:
            sys.exit("PX4 自己換了模式，不再控制")  # 可能是 failsafe，不能蓋掉它
        if "LOCAL_POSITION_NED" in fly.state:
            here, received_s = position(), now_s
            stick = sticks.now()
            control.step(stick, now_s - stepped_s, here)
            stepped_s = now_s
            if stick != RELEASED:
                used_s = now_s
        elif now_s - received_s > fly.LINK_LOST_S:
            sys.exit("沒有收到 PX4 的位置，連線斷了")
        fly.target, fly.velocity, fly.yaw_rad = control.target, control.velocity, control.yaw_rad
        fly.acceleration = control.acceleration
        fly.send_setpoint()
        if now_s - used_s > IDLE_EXIT_S:
            return


def main():
    sticks = Sticks()
    control = take_over()
    print("可以操控", flush=True)
    steer(control, sticks)
    # 直接停在現在的設定點，再交給 PX4 懸停
    fly.velocity, fly.acceleration = (0.0, 0.0, 0.0), None
    fly.hold()
    print("已切回懸停", flush=True)


if __name__ == "__main__":
    main()
