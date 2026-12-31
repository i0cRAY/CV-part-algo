"""Gazebo 給的無人機姿態 → 相機和機身中心的真實位姿。給 measure.py 和 camera_stream.py 用，在 rescue-px4 容器裡跑。"""
import re

MODELS = "/opt/px4/Tools/simulation/gz/models"
BASE_UP_M = 0.24  # base_link（機身中心）在模型原點上方（PX4 的 x500_base/model.sdf）


def camera_offset(name):
    """相機在 base_link 的位置（FLU），從機型的 model.sdf 讀"""
    text = open(f"{MODELS}/{name}/model.sdf").read()
    found = re.search(r'<link name="camera_link">.*?<pose relative_to="base_link">([^<]*)</pose>', text, re.S)
    return tuple(map(float, found[1].split()[:3]))


def rotate(q, v):
    """向量從機身轉到世界座標"""
    x, y, z = v
    return ((1 - 2 * (q.y ** 2 + q.z ** 2)) * x + 2 * (q.x * q.y - q.w * q.z) * y + 2 * (q.x * q.z + q.w * q.y) * z,
            2 * (q.x * q.y + q.w * q.z) * x + (1 - 2 * (q.x ** 2 + q.z ** 2)) * y + 2 * (q.y * q.z - q.w * q.x) * z,
            2 * (q.x * q.z - q.w * q.y) * x + 2 * (q.y * q.z + q.w * q.x) * y + (1 - 2 * (q.x ** 2 + q.y ** 2)) * z)


def truth_row(sim_ms, pose, camera):
    """一筆真值：sim time（ms）、相機 x、y、z、機身中心 x、y、z（公尺，世界座標 ENU）、四元數 w、x、y、z（FLU → ENU）。
    pose 是模型的 gz.msgs.Pose，camera 是 camera_offset 的結果"""
    q, o = pose.orientation, pose.position
    base = [a + b for a, b in zip((o.x, o.y, o.z), rotate(q, (0, 0, BASE_UP_M)))]
    eye = [a + b for a, b in zip(base, rotate(q, camera))]
    return (sim_ms, *eye, *base, q.w, q.x, q.y, q.z)
