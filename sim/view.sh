#!/bin/bash
# 開 Gazebo 視窗，即時看 start.sh 開好的模擬。要在有桌面的電腦上執行。
# 用法：sim/view.sh（先執行 sim/start.sh，等印出 Ready for takeoff!）
# 視窗是另一個容器，關掉視窗不影響模擬；start.sh 照舊不開視窗，測試的跑法不變
set -e
[ -n "$DISPLAY" ] || { echo "沒有 DISPLAY，要在桌面的終端機執行" >&2; exit 1; }
[ -n "$(docker ps -q -f 'name=^rescue-px4$')" ] || { echo "模擬還沒開，先執行 sim/start.sh" >&2; exit 1; }

# 容器的主機名稱可能不同，把 X 的授權改成不看主機名稱（ffff）的一份，只給這個容器用，不用 xhost 放寬權限
auth="$(mktemp)"
trap 'rm -f "$auth"' EXIT
xauth nlist "$DISPLAY" | sed 's/^..../ffff/' | xauth -f "$auth" nmerge - 2>/dev/null

model="$(docker exec rescue-px4 printenv PX4_SIM_MODEL)"
model="${model#gz_}_0"  # PX4 放進場景時在機型後面加 instance 編號
# 等視窗開好（開始收 /gui/track）再叫它跟拍，不然訊息會漏掉。從無人機後方 3 m、上方 1 m 看；
# pgain 用 1（立刻跟上），小的值（例如 0.05）會追不上飛行中的無人機
follow="track_mode: FOLLOW_LOOK_AT, follow_target: {name: '$model'}, track_target: {name: '$model'}, follow_offset: {x: -3, z: 1}, follow_pgain: 1, track_pgain: 1"

tty=(); [ -t 0 ] && tty=(-t)
# --volumes-from、--network container：掛載和網路跟模擬的容器相同，視窗才找得到同樣的模型和 topic
docker run --rm --init -i "${tty[@]}" --name rescue-px4-view --network container:rescue-px4 --volumes-from rescue-px4:ro \
  --device /dev/dri --group-add "$(getent group render | cut -d: -f3)" --group-add "$(getent group video | cut -d: -f3)" \
  -v /tmp/.X11-unix:/tmp/.X11-unix:ro -v "$auth:/tmp/xauth:ro" \
  -e DISPLAY="$DISPLAY" -e XAUTHORITY=/tmp/xauth -e QT_QPA_PLATFORM=xcb -e QT_X11_NO_MITSHM=1 \
  -e GZ_IP=127.0.0.1 -e GZ_PARTITION=rescue-px4 \
  rescue-px4 bash -c '. build/px4_sitl_default/gz_env.sh
    (for _ in $(seq 60); do
       gz topic -i -t /gui/track 2>/dev/null | grep -A1 "^Subscribers" | grep -q tcp && break
       sleep 1
     done
     sleep 1; gz topic -t /gui/track -m gz.msgs.CameraTrack -p "$1") &
    exec gz sim -g' _ "$follow"
