"""視窗怎麼分給影像和面板。只有計算，給 operator_panel.py 用（M7 04）。"""
from camera_feed import IMAGE_HEIGHT, IMAGE_WIDTH

RATIO = IMAGE_WIDTH / IMAGE_HEIGHT


def split_window(width, height, panel_width, panel_height):
    """回 (影像, 面板)，各是 (x, y, 寬, 高)。影像保持 4:3 不裁切，剩下的都給面板，所以沒有黑邊。

    面板放右邊至少要 panel_width 寬，放下面至少要 panel_height 高；選影像比較大的放法。
    """
    beside_width = min(width - panel_width, height * RATIO)
    below_height = min(height - panel_height, width / RATIO)
    if beside_width >= below_height * RATIO:
        picture_width, picture_height = max(1, round(beside_width)), max(1, round(beside_width / RATIO))
        # 影像比視窗矮時上下置中，兩邊是面板的底色
        return ((0, (height - picture_height) // 2, picture_width, picture_height),
                (picture_width, 0, width - picture_width, height))
    picture_width, picture_height = max(1, round(below_height * RATIO)), max(1, round(below_height))
    return (((width - picture_width) // 2, 0, picture_width, picture_height),
            (0, picture_height, width, height - picture_height))
