#!/bin/bash
# 一次開好 PX4 SITL、Gazebo 和橋接程式，並讓 PX4 多送一份 MAVLink 給開發板（M3 01、spec §4）。
# 從任何地方都能執行，要先建好 rescue-px4（docker build -t rescue-px4 sim）、編好橋接程式（README「橋接程式」一節）
# 用法：sim/start.sh [場景，預設 rescue_lesson4] [開發板的 IP，預設 127.0.0.1] [機型，預設 x500_rescue_grip]
# 場景先找 sim/worlds/<場景>.sdf（自己的，例如平地 flat），沒有就用 image 裡 Gazebo 組和 PX4 的
# 機型也一樣，先找 sim/models/<機型>/（自己的，例如深度有 2 cm 雜訊的 x500_rescue_grip_noise）
# 設定檔的 t_cam 是 x500_rescue_grip（和它的雜訊版、跟拍版 x500_rescue_chase）的；換成 x500_rescue 時推薦點會偏 0.15 m
# Ctrl-C 結束，PX4 和 Gazebo 跟著容器一起關掉。飛行用 sim/fly.sh，容器名稱是 rescue-px4
set -e
root="$(cd "$(dirname "$0")/.." && pwd)"
world="${1:-rescue_lesson4}"
board="${2:-127.0.0.1}"
model="${3:-x500_rescue_grip}"
mavlink_port="$(sed -nE 's/.*"mavlink_port": *([0-9]+).*/\1/p' "$root/config/dev_board.json")"
[ -x "$root/build/bridge/bridge" ] || { echo "build/bridge/bridge 還沒編（README「橋接程式」一節）" >&2; exit 1; }
[ -n "$mavlink_port" ] || { echo "config/dev_board.json 找不到 mavlink_port" >&2; exit 1; }

# 自己的場景、機型只把用到的那一個掛進 PX4 找場景和模型的資料夾，不用重建 image，原本的都還在
gz=/opt/px4/Tools/simulation/gz
own=()
[ -f "$root/sim/worlds/$world.sdf" ] && own+=(-v "$root/sim/worlds/$world.sdf:$gz/worlds/$world.sdf:ro")
[ -f "$root/sim/models/$model/model.sdf" ] && own+=(-v "$root/sim/models/$model:$gz/models/$model:ro")
mkdir -p "$HOME/.cache/rescue-gz/fuel"  # 走動的人的模型只下載一次
tty=(); [ -t 0 ] && tty=(-t)
# --network host：開發板程式在主機上，兩邊都用 127.0.0.1。GZ_IP 讓 Gazebo 的 topic 不要送到區網
# Gazebo 組用 ogre，但它要有 X 視窗，在容器裡會當掉，所以用 ogre2。PX4 的開機腳本把這個變數原樣接在 --render-engine 後面，
# 不開視窗的選項只能一起放在這裡
exec docker run --rm --init -i "${tty[@]}" --name rescue-px4 --network host \
  --device /dev/dri --group-add "$(getent group render | cut -d: -f3)" --group-add "$(getent group video | cut -d: -f3)" \
  -e GZ_IP=127.0.0.1 -e GZ_PARTITION=rescue-px4 -e HEADLESS=1 \
  -e PX4_SYS_AUTOSTART=4001 -e PX4_SIM_MODEL="gz_$model" -e PX4_GZ_WORLD="$world" \
  -e PX4_GZ_SIM_RENDER_ENGINE="ogre2 --headless-rendering" \
  -v "$HOME/.cache/rescue-gz/fuel:/root/.gz/fuel" -v "$root:$root:ro" "${own[@]}" \
  rescue-px4 bash "$root/sim/container.sh" "$board" "$mavlink_port"
