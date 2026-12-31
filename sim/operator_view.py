#!/usr/bin/env python3
"""demo 備案視窗：GTK UI 來不及時用（M7 01）。顯示無人機朝下的即時畫面，疊上開發板的回答，用鍵盤操作。

用法：sim/operator_view.py [設定檔，預設 config/dev_board.json]
先開 sim/start.sh、dev_board，用 sim/fly.sh 飛到要搜尋的地方上方 7.5 m，再開這個視窗。
S 推薦、N 換一個、G 飛到推薦點、C 確認、Q 結束。
它自己開假 server，所以不能跟真的 server 或另一個假 server 同時跑。G 不會避開建築。

設計見 docs/superpowers/specs/2026-12-31-operator-view-design.md。框的位置用 Gazebo 的真實姿態算，
換成真的 server 時要用 PX4 的位置重新投影（spec §8.5）。
"""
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

from camera_feed import PictureQueue, PoseHistory, ground_point, read_records, zone_corners  # noqa: E402
from operator_state import OperatorState, fly_arguments  # noqa: E402
from truth import project  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FAKE_SERVER = ROOT / "build/pc-release/fake_server"
CONTAINER = "rescue-px4"

IMAGE_WIDTH, IMAGE_HEIGHT = 640, 480
WINDOW_SIZE = (960, 810)  # 一開始的大小：影像放大 1.5 倍，加上下面的文字
IMAGE_TIMEOUT_S = 1
RECONNECT_S = 2
TICK_MS = 100
ZONE_M, OUTER_M = 1.0, 2.5  # 投放區，和加上外圈（spec §6.2）
YELLOW, GREEN, RED = (1.0, 0.84, 0.0), (0.13, 0.78, 0.33), (0.92, 0.19, 0.19)
COMMANDS = {"s": "suggest", "n": "next", "c": "check"}
KEYS = (("s", "S 推薦"), ("n", "N 換一個"), ("g", "G 飛過去"), ("c", "C 確認"))
CSS = b"""
.panel { background: #456779; padding: 10px; }
.panel label { color: white; }
.message { font-size: 22px; font-weight: bold; }
.keys { font-size: 16px; }
.badge { background: rgba(20, 30, 38, 0.75); color: white; font-size: 18px; padding: 6px 12px; }
"""


def last_line(text):
    lines = text.strip().splitlines()
    return lines[-1] if lines else "沒有說明"


class OperatorView(Gtk.Window):
    def __init__(self, config):
        super().__init__(title="開發板操作畫面（模擬）")
        self.set_default_size(*WINDOW_SIZE)
        self.state = OperatorState()
        self.history = PoseHistory()
        self.pictures = PictureQueue()
        self.image = None           # (sim_ms, 寬, 高, RGB)
        self.image_at_s = None      # 收到的本機時間
        self.suggested = None       # (地面的世界座標, 推薦當時的機頭方向)
        self.checked = None         # (地面的世界座標, 確認當時的機頭方向)
        self.flight = None          # (fly.sh, 它的輸出檔)
        self.closing = False
        self.camera = None
        self.temporary = tempfile.TemporaryDirectory(prefix="operator-view-")
        self.server = subprocess.Popen([FAKE_SERVER, config, Path(self.temporary.name) / "fake_server.log"],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, errors="replace")
        self.build()
        self.connect("key-press-event", self.on_key)
        self.connect("destroy", self.on_destroy)
        threading.Thread(target=self.read_server, daemon=True).start()
        threading.Thread(target=self.read_camera, daemon=True).start()
        GLib.timeout_add(TICK_MS, self.on_tick)
        self.on_tick()

    def build(self):
        style = Gtk.CssProvider()
        style.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.canvas = Gtk.DrawingArea()
        self.canvas.set_size_request(IMAGE_WIDTH, IMAGE_HEIGHT)
        self.canvas.connect("draw", self.on_draw)
        overlay = Gtk.Overlay()
        overlay.add(self.canvas)
        self.height_label = self.badge(overlay, Gtk.Align.START, Gtk.Align.START)
        self.warning_label = self.badge(overlay, Gtk.Align.CENTER, Gtk.Align.CENTER)

        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        panel.get_style_context().add_class("panel")
        self.message_label = Gtk.Label(wrap=True)
        self.message_label.get_style_context().add_class("message")
        self.keys_label = Gtk.Label()
        self.keys_label.get_style_context().add_class("keys")
        panel.add(self.message_label)
        panel.add(self.keys_label)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.pack_start(overlay, True, True, 0)
        box.pack_start(panel, False, False, 0)
        self.add(box)

    @staticmethod
    def badge(overlay, horizontal, vertical):
        label = Gtk.Label(halign=horizontal, valign=vertical, margin=10, no_show_all=True)
        label.get_style_context().add_class("badge")
        overlay.add_overlay(label)
        return label

    # ---- 背景執行緒：只讀資料，用 idle_add 交給主執行緒

    def read_server(self):
        last = ""
        for line in self.server.stdout:
            last = line
            GLib.idle_add(self.on_server_line, line)
        GLib.idle_add(self.on_server_end, last_line(last))

    def read_camera(self):
        while not self.closing:
            # -i：視窗關掉時 stdin 跟著關，容器裡的程式才會結束
            self.camera = subprocess.Popen(["docker", "exec", "-i", CONTAINER, "python3", ROOT / "sim/camera_stream.py"],
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            for kind, values in read_records(self.camera.stdout):
                GLib.idle_add(self.on_pose if kind == "P" else self.pictures.add, values)
            self.camera.kill()
            self.camera.wait()
            time.sleep(RECONNECT_S)

    # ---- 主執行緒

    def on_server_line(self, line):
        old_suggestion, old_check = self.state.suggestion, self.state.check
        self.state.on_line(line, time.monotonic())
        if self.state.suggestion is not None and self.state.suggestion is not old_suggestion:
            self.suggested = self.suggested_place(self.state.suggestion)
        if self.state.check is not None and self.state.check is not old_check:
            self.checked = self.checked_place(self.state.check)
        self.refresh()

    def on_server_end(self, line):
        self.state.server_ended(line)
        self.refresh()

    def on_pose(self, row):
        if self.history.add(row):
            self.state.reset()
        image = self.pictures.newest_ready(self.history)
        if image is not None:
            self.image, self.image_at_s = image, time.monotonic()
            self.canvas.queue_draw()

    def suggested_place(self, point):
        """推薦的像素用那一幀的真實姿態換成地面座標；沒有那一刻的姿態時回 None，只顯示文字"""
        pose = self.history.at(int(point["frame_timestamp"]))
        if pose is None:
            return None
        # 像素捨去過，用像素中心
        u, v = int(point["pixel_u"]) + 0.5, int(point["pixel_v"]) + 0.5
        return ground_point(pose, u, v, float(point["depth_m"]), IMAGE_WIDTH, IMAGE_HEIGHT), pose[3]

    def checked_place(self, check):
        """確認的是機身正下方；量不到高度就不知道地面在哪，不畫框"""
        stamp = check["frame_timestamp"]
        pose = None if stamp == "null" else self.history.at(int(stamp))
        if pose is None or self.state.agl_m is None:
            return None
        eye, _, base, yaw_rad = pose
        return (base[0], base[1], eye[2] - self.state.agl_m), yaw_rad

    def on_tick(self):
        now_s = time.monotonic()
        latest = self.history.at(self.history.times[-1]) if self.history.times else None
        self.state.tick(now_s, None if latest is None else latest[2])
        if self.flight is not None and self.flight[0].poll() is not None:
            process, output = self.flight
            self.flight = None
            self.state.fly_ended(process.returncode == 0, last_line(Path(output).read_text(errors="replace")))
        if self.image is not None and now_s - self.image_at_s > IMAGE_TIMEOUT_S:
            self.image = None  # 不停在舊畫面
        self.refresh()
        return True

    def refresh(self):
        self.message_label.set_text(self.state.message)
        self.keys_label.set_markup("    ".join(
            text if self.state.can(key) else f'<span alpha="40%">{text}</span>' for key, text in KEYS) + "    Q 結束")
        agl_m = self.state.agl_m
        self.show_badge(self.height_label, None if agl_m is None else f"高度 {agl_m:.1f} m")
        warnings = ["沒有畫面" if self.image is None else None, self.state.board_warning]
        self.show_badge(self.warning_label, "\n".join(filter(None, warnings)))
        self.canvas.queue_draw()

    @staticmethod
    def show_badge(label, text):
        label.set_text(text or "")
        label.set_visible(bool(text))

    def on_key(self, _, event):
        key = chr(Gdk.keyval_to_unicode(event.keyval)).lower()
        if key == "q":
            self.close()
        elif key in dict(KEYS) and self.state.can(key):
            if key == "g":
                self.fly()
            else:
                self.ask(key)
            self.refresh()

    def ask(self, key):
        self.state.request(key, time.monotonic())
        try:
            self.server.stdin.write(COMMANDS[key] + "\n")
            self.server.stdin.flush()
        except OSError:
            pass  # 假 server 剛結束，read_server 會顯示原因

    def fly(self):
        # 輸出寫到檔案，視窗關掉也不停它、不刪檔案：用 pipe 的話視窗先關，fly.py 印字會失敗，
        # 來不及切回懸停，PX4 收不到設定點就會自己返航
        with tempfile.NamedTemporaryFile("w", prefix="operator-view-fly-", suffix=".log", delete=False) as output:
            process = subprocess.Popen([ROOT / "sim/fly.sh", *fly_arguments(self.state.suggestion)], stdin=subprocess.DEVNULL,
                                       stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
        self.flight = (process, output.name)
        self.state.fly_started()

    def on_draw(self, canvas, context):
        width, height = canvas.get_allocated_width(), canvas.get_allocated_height()
        context.set_source_rgb(0.1, 0.13, 0.16)
        context.paint()
        if self.image is None:
            return
        sim_ms, image_width, image_height, data = self.image
        scale = min(width / image_width, height / image_height)
        context.translate((width - image_width * scale) / 2, (height - image_height * scale) / 2)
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
        if self.state.suggestion is not None and self.suggested is not None:
            self.draw_zone(context, pose, *self.suggested, YELLOW)
        if self.state.check is not None and self.checked is not None:
            self.draw_zone(context, pose, *self.checked, GREEN if self.state.check["ok"] == "true" else RED)

    def draw_zone(self, context, pose, centre, yaw_rad, colour):
        """投放區、外圈和中心點，用現在的姿態投影到畫面上"""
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
        context.arc(u, v, 6, 0, 6.2832)
        context.fill()

    def on_destroy(self, _):
        self.closing = True
        self.server.terminate()
        self.server.wait()
        if self.camera is not None:
            self.camera.kill()
        self.temporary.cleanup()
        Gtk.main_quit()


def main():
    if len(sys.argv) > 2 or sys.argv[1:] in (["-h"], ["--help"]):
        sys.exit(__doc__)
    config = Path(sys.argv[1]) if len(sys.argv) == 2 else ROOT / "config/dev_board.json"
    if not FAKE_SERVER.exists():
        sys.exit("pc-release 還沒編（README「編譯與測試」一節）")
    if not config.exists():
        sys.exit(f"找不到設定檔 {config}")
    if not subprocess.run(["docker", "ps", "-q", "-f", f"name=^{CONTAINER}$"], capture_output=True).stdout:
        sys.exit("模擬還沒開，先執行 sim/start.sh")
    OperatorView(config).show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
