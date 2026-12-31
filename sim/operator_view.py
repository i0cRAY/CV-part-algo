#!/usr/bin/env python3
"""demo 備案視窗：GTK UI 來不及時用（M7 01）。顯示無人機朝下的即時畫面，疊上開發板的回答，用鍵盤操作。

用法：sim/operator_view.py [--gstreamer] [設定檔，預設 config/dev_board.json]
--gstreamer：彩色畫面改用 H.264＋RTP 傳（M7 04），預設是不壓縮、直接從 docker exec 的 stdout 讀。
先開 sim/start.sh、dev_board，用 sim/fly.sh 飛到要搜尋的地方上方 7.5 m，再開這個視窗。
S 推薦、N 換一個、G 飛到推薦點、C 確認、D 投放（綠框還在時）、Esc 結束。
手動操控：方向鍵平移、R／F（或 Page Up／Page Down）升降、Q／E 左右轉，按住才動。第一次按要等約 2 秒接手。
它自己開假 server，所以不能跟真的 server 或另一個假 server 同時跑。手動和 G 都不會避開建築。

設計見 docs/superpowers/specs/2026-12-31-operator-view-design.md。框的位置用 Gazebo 的真實姿態算，
換成真的 server 時要用 PX4 的位置重新投影（spec §8.5）。
"""
import argparse
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

from camera_feed import (  # noqa: E402
    IMAGE_HEIGHT, IMAGE_WIDTH, PictureQueue, Place, PoseHistory, checked_place, read_records, suggested_place, zone_corners)
from manual_control import KEYS as STEERING_KEYS, LOWEST_AGL_M, may_descend, stick_from_keys, wants_descent  # noqa: E402
from operator_panel import CSS, STEPS, Panel, SplitView, label  # noqa: E402
from operator_state import OperatorState, fly_arguments  # noqa: E402
from truth import project  # noqa: E402
from video_stream import VideoReceiver, full_sim_ms, gstreamer  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FAKE_SERVER = ROOT / "build/pc-release/fake_server"
CONTAINER = "rescue-px4"

WINDOW_SIZE = (1320, 720)  # 一開始的大小：影像放大 1.5 倍，右邊是面板
IMAGE_TIMEOUT_S = 1
RECONNECT_S = 2
CAMERA_STOP_S = 1
TICK_MS = 100
CENTRE_RADIUS = 14
ZONE_M, OUTER_M = 1.0, 2.5  # 投放區，和加上外圈（spec §6.2）
NO_PICTURE = (0.82, 0.86, 0.89)
YELLOW, GREEN, RED = (1.0, 0.84, 0.0), (0.13, 0.78, 0.33), (0.92, 0.19, 0.19)
COMMANDS = {"s": "suggest", "n": "next", "c": "check"}
STEERING_TEXT = "手動操控：按住才動，放開就停。Q／E 是左右轉"


def last_line(text):
    lines = text.strip().splitlines()
    return lines[-1] if lines else "沒有說明"


class OperatorView(Gtk.Window):
    def __init__(self, config, use_gstreamer=False):
        super().__init__(title="開發板操作畫面（模擬）")
        self.set_default_size(*WINDOW_SIZE)
        self.use_gstreamer = use_gstreamer
        self.camera_error = ""      # camera_stream.py 結束時的原因
        self.state = OperatorState()
        self.history = PoseHistory()
        self.pictures = PictureQueue()
        self.image = None           # (sim_ms, 寬, 高, RGB)
        self.image_at_s = None      # 收到的本機時間
        self.suggested = None       # 推薦、確認的框在哪（Place）
        self.checked = None
        self.flight = None          # (fly.sh, 它的輸出檔)
        self.drop = None            # (release.py, 它的輸出檔)
        self.next_flight = None     # 等手動操控交出控制後要飛的 fly.sh 參數
        self.manual = None          # (manual.py, 它的輸出檔)
        self.pressed = set()        # 按著的方向鍵
        self.closing = False
        self.camera = None
        self.temporary = tempfile.TemporaryDirectory(prefix="operator-view-")
        self.server = subprocess.Popen([FAKE_SERVER, config, Path(self.temporary.name) / "fake_server.log"],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, errors="replace")
        self.build()
        self.connect("key-press-event", self.on_key)
        self.connect("key-release-event", self.on_key_release)
        self.connect("focus-out-event", self.on_focus_out)
        self.connect("destroy", self.on_destroy)
        threading.Thread(target=self.read_server, daemon=True).start()
        self.camera_thread = threading.Thread(target=self.read_camera, daemon=True)
        self.camera_thread.start()
        GLib.timeout_add(TICK_MS, self.on_tick)
        self.on_tick()

    def build(self):
        style = Gtk.CssProvider()
        style.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.canvas = Gtk.DrawingArea()
        self.canvas.connect("draw", self.on_draw)
        overlay = Gtk.Overlay()
        overlay.add(self.canvas)
        self.notice = label("notice", halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, wrap=True, max_width_chars=30,
                            justify=Gtk.Justification.CENTER, no_show_all=True)
        overlay.add_overlay(self.notice)
        self.panel = Panel()
        self.get_style_context().add_class("view")
        self.add(SplitView(overlay, self.panel))

    # ---- 背景執行緒：只讀資料，用 idle_add 交給主執行緒

    def read_server(self):
        last = ""
        for line in self.server.stdout:
            last = line
            GLib.idle_add(self.on_server_line, line)
        GLib.idle_add(self.on_server_end, last_line(last))

    def read_camera(self):
        errors = Path(self.temporary.name) / "camera_stream.log"
        while not self.closing:
            receiver = VideoReceiver(lambda picture: GLib.idle_add(self.on_stream_picture, picture)) if self.use_gstreamer else None
            # -i：視窗關掉時 stdin 跟著關，容器裡的程式才會結束
            command = ["docker", "exec", "-i", CONTAINER, "python3", ROOT / "sim/camera_stream.py"]
            if receiver is not None:
                command += ["--rtp", f"127.0.0.1:{receiver.port}"]  # 容器用主機的網路（sim/start.sh）
            with open(errors, "w") as error_file:
                self.camera = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=error_file)
            for kind, values in read_records(self.camera.stdout):
                GLib.idle_add(self.on_pose if kind == "P" else self.pictures.add, values)
            self.camera.kill()
            self.camera.wait()
            if receiver is not None:
                receiver.close()
            if not self.closing:
                self.camera_error = last_line(errors.read_text(errors="replace"))
                time.sleep(RECONNECT_S)

    # ---- 主執行緒

    def on_server_line(self, line):
        old_suggestion, old_check = self.state.suggestion, self.state.check
        self.state.on_line(line, time.monotonic())
        if self.state.suggestion is not None and self.state.suggestion is not old_suggestion:
            self.suggested = Place(suggested_place, self.state.suggestion)
        if self.state.check is not None and self.state.check is not old_check:
            self.checked = Place(checked_place, self.state.check, self.state.agl_m)
        self.refresh()

    def on_server_end(self, line):
        self.state.server_ended(line)
        self.refresh()

    def on_stream_picture(self, picture):
        near_ms = self.history.times[-1] if self.history.times else None
        self.pictures.add((full_sim_ms(picture[0], near_ms), *picture[1:]))

    def on_pose(self, row):
        if self.history.add(row):
            self.state.reset()
        image = self.pictures.newest_ready(self.history)
        if image is not None:
            self.image, self.image_at_s, self.camera_error = image, time.monotonic(), ""
            self.canvas.queue_draw()

    def on_tick(self):
        now_s = time.monotonic()
        latest = self.history.latest()
        self.state.tick(now_s, None if latest is None else latest[2])
        if self.pressed:
            self.state.steered()
        self.steer()
        self.flight = self.check_ended(self.flight, self.state.fly_ended)
        self.drop = self.check_ended(self.drop, self.state.drop_ended)
        self.manual = self.check_ended(self.manual, self.state.manual_ended)
        if self.next_flight is not None and self.manual is None:
            self.flight = self.start_control([ROOT / "sim/fly.sh", *self.next_flight], subprocess.DEVNULL)
            self.next_flight = None
        if self.image is not None and now_s - self.image_at_s > IMAGE_TIMEOUT_S:
            self.image = None  # 不停在舊畫面
        self.refresh()
        return True

    def refresh(self):
        source = "H.264" if self.use_gstreamer else "沒壓縮"
        self.panel.show_state(self.state, time.monotonic(), self.pressed, self.steering_text(self.state.agl_m),
                              None if self.image is None else source)
        no_picture = None if self.image is not None else "\n".join(filter(None, ["沒有畫面", self.camera_error]))
        notice = "\n".join(filter(None, [no_picture, self.state.board_warning]))
        self.notice.set_text(notice)
        self.notice.set_visible(bool(notice))
        self.canvas.queue_draw()

    def steering_text(self, agl_m):
        if wants_descent(self.pressed) and not may_descend(agl_m):
            return f"離地 {LOWEST_AGL_M} m 以下或量不到高度，不能再下降"
        if self.manual is not None and not Path(self.manual[1]).stat().st_size:
            return "接手中…"
        return STEERING_TEXT

    @staticmethod
    def key_name(event):
        return Gdk.keyval_name(Gdk.keyval_to_lower(event.keyval))

    def on_key(self, _, event):
        key = self.key_name(event)
        if key == "Escape":
            self.close()
        elif key in STEERING_KEYS and self.state.can_steer():
            if self.manual is None and key not in self.pressed:  # 按住時會一直重複送，失敗後不要一直重試
                self.manual = self.start_control(
                    ["docker", "exec", "-i", CONTAINER, "python3", ROOT / "sim/manual.py"], subprocess.PIPE)
                self.state.manual_started()
            self.pressed.add(key)
            self.state.steered()
        elif key in dict(STEPS) and self.state.can(key):
            if key == "g":
                self.fly()
            elif key == "d":
                self.release_box()
            else:
                self.ask(key)
            self.refresh()
        return True

    def on_key_release(self, _, event):
        self.pressed.discard(self.key_name(event))
        return True

    def on_focus_out(self, *_):
        self.pressed.clear()  # 切到別的視窗後收不到放開

    def steer(self):
        """每 0.1 秒把按鍵狀態送給 manual.py，沒按也要送"""
        if self.manual is None or self.manual[0].stdin.closed:
            return
        try:
            self.manual[0].stdin.write((" ".join(map(str, stick_from_keys(self.pressed, self.state.agl_m))) + "\n").encode())
        except OSError:
            pass  # manual.py 剛結束，on_tick 會顯示原因

    def release_manual(self):
        """manual.py 看到 stdin 關掉就切回懸停並結束"""
        self.pressed.clear()
        if self.manual is not None:
            try:
                self.manual[0].stdin.close()
            except OSError:
                pass

    def ask(self, key):
        self.state.request(key, time.monotonic())
        try:
            self.server.stdin.write(COMMANDS[key] + "\n")
            self.server.stdin.flush()
        except OSError:
            pass  # 假 server 剛結束，read_server 會顯示原因

    def fly(self):
        self.next_flight = fly_arguments(self.state.suggestion)  # 手動操控交出控制後，on_tick 才開始飛
        self.release_manual()
        self.state.fly_started()

    def release_box(self):
        self.drop = self.start_control(["docker", "exec", CONTAINER, "python3", ROOT / "sim/release.py"], subprocess.DEVNULL)
        self.state.drop_started()

    @staticmethod
    def start_control(command, stdin):
        """開一支控制無人機（飛行或投放）的程式，回 (程式, 輸出檔)。輸出寫到檔案，視窗關掉也不停它、不刪檔案：用 pipe 的話視窗先關，
        它印字會失敗，來不及切回懸停，PX4 收不到設定點就會自己返航"""
        with tempfile.NamedTemporaryFile("w", prefix="operator-view-fly-", suffix=".log", delete=False) as output:
            # bufsize=0：不然程式先結束時，留在緩衝裡的按鍵狀態寫不出去，會冒出 BrokenPipeError
            process = subprocess.Popen(command, stdin=stdin, stdout=output, stderr=subprocess.STDOUT, bufsize=0,
                                       start_new_session=True)
        return process, output.name

    @staticmethod
    def check_ended(running, report):
        """程式結束了就用 report(成功沒有, 最後一行) 回報，回 None；還在跑就原樣回傳"""
        if running is None or running[0].poll() is None:
            return running
        report(running[0].returncode == 0, last_line(Path(running[1]).read_text(errors="replace")))
        return None

    def on_draw(self, canvas, context):
        width, height = canvas.get_allocated_width(), canvas.get_allocated_height()
        context.set_source_rgb(*NO_PICTURE)
        context.paint()
        if self.image is None:
            return
        sim_ms, image_width, image_height, data = self.image
        # 畫布已經是 4:3（SplitView），差不到 1 個像素，用大的那個比例蓋滿
        scale = max(width / image_width, height / image_height)
        context.scale(scale, scale)
        context.rectangle(0, 0, image_width, image_height)
        context.clip()
        picture = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data), GdkPixbuf.Colorspace.RGB, False, 8,
                                                  image_width, image_height, image_width * 3)
        Gdk.cairo_set_source_pixbuf(context, picture, 0, 0)
        context.paint()
        pose = self.history.at(sim_ms)
        if pose is None:
            return
        if self.state.suggestion is not None:
            self.draw_zone(context, pose, self.suggested.find(self.history), YELLOW)
        if self.state.check is not None:
            self.draw_zone(context, pose, self.checked.find(self.history), GREEN if self.state.check["ok"] == "true" else RED)

    def draw_zone(self, context, pose, place, colour):
        """投放區、外圈和中心點，用現在的姿態投影到畫面上。place 是 None 時不畫"""
        if place is None:
            return
        centre, yaw_rad = place
        eye, axes, _, _ = pose
        shapes = [[project(eye, axes, corner, IMAGE_WIDTH, IMAGE_HEIGHT) for corner in zone_corners(centre, yaw_rad, side_m)]
                  for side_m in (OUTER_M, ZONE_M)]
        if any(ahead <= 0 for corners in shapes for _, _, ahead in corners):
            return
        context.set_source_rgb(*colour)
        for corners, line_width in zip(shapes, (4, 2)):
            context.set_line_width(line_width)
            for u, v, _ in corners:
                context.line_to(u, v)
            context.close_path()
            context.stroke()
        u, v, _ = project(eye, axes, centre, IMAGE_WIDTH, IMAGE_HEIGHT)
        context.set_line_width(2)
        context.arc(u, v, CENTRE_RADIUS, 0, 6.2832)  # 空心的：箱子落在中心，畫實心會蓋住它
        context.stroke()

    def on_destroy(self, _):
        self.closing = True
        self.release_manual()
        self.server.terminate()
        self.server.wait()
        if self.camera is not None:
            self.camera.kill()
        self.camera_thread.join(CAMERA_STOP_S)  # 讓 GStreamer 先收掉
        self.temporary.cleanup()
        Gtk.main_quit()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gstreamer", action="store_true", help="彩色畫面用 GStreamer 傳")
    parser.add_argument("config", nargs="?", type=Path, default=ROOT / "config/dev_board.json", help="設定檔")
    arguments = parser.parse_args()
    if not FAKE_SERVER.exists():
        sys.exit("pc-release 還沒編（README「編譯與測試」一節）")
    if not arguments.config.exists():
        sys.exit(f"找不到設定檔 {arguments.config}")
    if arguments.gstreamer:
        try:
            gstreamer()
        except (ImportError, ValueError) as error:
            sys.exit(f"沒有 GStreamer 的 Python 套件（{error}）")
    if not subprocess.run(["docker", "ps", "-q", "-f", f"name=^{CONTAINER}$"], capture_output=True).stdout:
        sys.exit("模擬還沒開，先執行 sim/start.sh")
    OperatorView(arguments.config, arguments.gstreamer).show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
