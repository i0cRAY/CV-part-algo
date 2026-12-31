"""備案視窗的介面：影像旁邊（或下面）的說明面板（M7 04）。只管顯示，狀態在 operator_state.py，操作在 operator_view.py。"""
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from view_layout import split_window  # noqa: E402

PANEL_WIDTH = 340                 # 放在右邊時最窄多少
SMALLEST_WINDOW = (560, 520)
LARGE_PANEL = (700, 560)          # 面板比這個大就用大一號的字
STEPS = (("s", "推薦"), ("n", "換一個"), ("g", "飛過去"), ("c", "確認"), ("d", "投放"))
# 手動的鍵：(顯示的字, 按哪些鍵時亮起來, 第幾欄, 第幾列)
STEERING = (("Q", ("q",), 0, 0), ("↑", ("Up",), 1, 0), ("E", ("e",), 2, 0),
            ("←", ("Left",), 0, 1), ("↓", ("Down",), 1, 1), ("→", ("Right",), 2, 1),
            ("R", ("r", "Page_Up"), 4, 0), ("F", ("f", "Page_Down"), 4, 1))
CSS = b"""
.view { background: #eaeff2; }
.view label { color: #24323d; font-size: 15px; }
.card { background: #ffffff; border-radius: 10px; padding: 12px; }
.status { background: #456779; min-height: 84px; }
.status.good { background: #3f7d5c; }
.status.bad { background: #a14f4f; }
.status label { color: #ffffff; }
.view .message { font-size: 21px; font-weight: bold; }
.view .title { color: #64757f; font-size: 13px; }
.view .value { font-size: 19px; font-weight: bold; }
.view .value.bad { color: #a14f4f; }
.view .key { background: #f4f7f8; border: 1px solid #c3ced5; border-radius: 8px; padding: 6px 4px; min-width: 34px;
             font-size: 18px; font-weight: bold; }
.view .key.next { background: #456779; border-color: #456779; color: #ffffff; }
.view .key.pressed { background: #8fb0c0; border-color: #6d92a4; }
.view .off { opacity: 0.35; }
.view .notice { background: #ffffff; border-radius: 10px; padding: 10px 16px; font-size: 17px; }
.large label { font-size: 18px; }
.large .message { font-size: 30px; }
.large .title { font-size: 16px; }
.large .value { font-size: 26px; }
.large .key { font-size: 24px; min-width: 50px; padding: 10px 6px; }
"""


def set_class(widget, name, on):
    style = widget.get_style_context()
    (style.add_class if on else style.remove_class)(name)


def label(name, **properties):
    made = Gtk.Label(**properties)
    set_class(made, name, True)
    return made


def card(orientation, spacing, *names):
    made = Gtk.Box(orientation=orientation, spacing=spacing)
    for name in ("card", *names):
        set_class(made, name, True)
    return made


class SplitView(Gtk.Fixed):
    """影像保持 4:3，其他空間都給面板。影像不要求最小的大小，視窗才縮得小"""

    def __init__(self, picture, panel):
        super().__init__()
        self.picture, self.panel = picture, panel
        self.add(picture)
        self.add(panel)

    def do_get_preferred_width(self):
        return SMALLEST_WINDOW[0], SMALLEST_WINDOW[0]

    def do_get_preferred_height(self):
        return SMALLEST_WINDOW[1], SMALLEST_WINDOW[1]

    def do_size_allocate(self, area):
        self.set_allocation(area)
        panel_height = self.panel.get_preferred_height_for_width(area.width)[0]
        for child, (x, y, width, height) in zip((self.picture, self.panel),
                                                split_window(area.width, area.height, PANEL_WIDTH, panel_height)):
            place = Gdk.Rectangle()
            place.x, place.y, place.width, place.height = area.x + x, area.y + y, width, height
            child.get_preferred_width()  # GTK 規定分配大小之前要先問過
            child.size_allocate(place)


class Panel(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12, border_width=14)
        self.status = card(Gtk.Orientation.VERTICAL, 4, "status")
        self.message = label("message", wrap=True, xalign=0, max_width_chars=20)
        self.detail = Gtk.Label(wrap=True, xalign=0, max_width_chars=30)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
        texts.add(self.message)
        texts.add(self.detail)
        self.status.pack_start(texts, True, True, 0)
        self.pack_start(self.status, False, False, 0)

        readings = Gtk.Box(spacing=10, homogeneous=True)
        self.readings = {}
        for name in ("高度", "開發板", "畫面"):
            tile = card(Gtk.Orientation.VERTICAL, 2)
            self.readings[name] = label("value", xalign=0)
            tile.add(label("title", label=name, xalign=0))
            tile.add(self.readings[name])
            readings.add(tile)
        self.pack_start(readings, False, False, 0)

        steps = card(Gtk.Orientation.HORIZONTAL, 8)
        steps.set_homogeneous(True)
        self.steps = {}
        for key, text in STEPS:
            step = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
            cap = label("key", label=key.upper())
            step.add(cap)
            step.add(Gtk.Label(label=text))
            steps.add(step)
            self.steps[key] = (step, cap)
        self.pack_start(steps, True, True, 0)

        steering = card(Gtk.Orientation.VERTICAL, 8)
        self.steering_text = label("title", wrap=True, max_width_chars=30)
        self.keys = Gtk.Grid(row_spacing=6, column_spacing=6, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.steering = []
        for text, names, column, row in STEERING:
            cap = label("key", label=text)
            self.keys.attach(cap, column, row, 1, 1)
            self.steering.append((cap, names))
        self.keys.attach(Gtk.Label(margin=6), 3, 0, 1, 1)
        for row, text in enumerate(("上升", "下降")):
            self.keys.attach(Gtk.Label(label=text), 5, row, 1, 1)
        steering.pack_start(self.keys, True, True, 0)
        steering.pack_start(self.steering_text, False, False, 0)
        self.pack_start(steering, True, True, 0)
        self.pack_start(label("title", label="Esc 關視窗"), False, False, 0)
        self.connect("size-allocate", self.on_size)

    def on_size(self, _, area):
        set_class(self, "large", area.width >= LARGE_PANEL[0] and area.height >= LARGE_PANEL[1])

    def show_state(self, state, now_s, pressed, steering_text, picture_text):
        """state 是 OperatorState，pressed 是按著的手動鍵，picture_text 是畫面怎麼傳的（沒有畫面時是 None）"""
        answer = None if state.check is None else state.check["ok"] == "true"
        set_class(self.status, "good", answer is True)
        set_class(self.status, "bad", answer is False)
        self.message.set_text(state.message)
        left_s = state.check_left_s(now_s)
        self.detail.set_text(f"還有效 {left_s:.0f} 秒" if answer else "")
        self.show_reading("高度", None if state.agl_m is None else f"{state.agl_m:.1f} m")
        self.show_reading("開發板", "正常" if state.board_warning is None else None, "異常")
        self.show_reading("畫面", picture_text, "沒有")
        next_key = state.next_key()
        for key, (step, cap) in self.steps.items():
            set_class(step, "off", not state.can(key))
            set_class(cap, "next", key == next_key)
        for cap, names in self.steering:
            set_class(cap, "pressed", any(name in pressed for name in names))
        set_class(self.keys, "off", not state.can_steer())
        self.steering_text.set_text(steering_text)

    def show_reading(self, name, text, missing="—"):
        self.readings[name].set_text(missing if text is None else text)
        set_class(self.readings[name], "bad", text is None)
