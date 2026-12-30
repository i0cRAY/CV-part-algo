#!/bin/bash
# 震後老城區的隨機定點測試（docs/demo/quake/README.md）。從任何地方都能執行，要先：
#   建好 rescue-gz、rescue-gz-bridge 兩個 image，編好 pc-release 和 bridge（README「橋接程式」一節）
#   clone rescue-drone-sim（5564a3a），裝 ImageMagick
# 用法：run.sh <rescue-drone-sim> <工作資料夾> [全區隨機點數=200] [有起伏處隨機點數=200] [同時跑幾份=4]
set -e
[ $# -ge 2 ] || { sed -n 5p "$0"; exit 2; }
here="$(cd "$(dirname "$0")" && pwd)"; root="$(cd "$here/../../../.." && pwd)"
sim="$(realpath "$1")"; mkdir -p "$2"; work="$(realpath "$2")"
parts=${5:-4}

# 1. 標準答案和取點：測試前就固定
python3 "$here/export_triangles.py" "$sim" "$work/tri.f32" > /dev/null
g++ -std=c++17 -O2 "$here/truth.cpp" -o "$work/truth"
"$work/truth" "$work/tri.f32" "${3:-200}" "${4:-200}" > "$work/points.txt"

# 2. 碰撞模型在容器裡會讓 Gazebo 當掉，用拿掉碰撞的副本；深度相機看的是外觀，不受影響
mkdir -p "$work/models"
cp -r "$sim/models/quake_district" "$work/models/"
sed -i '/<collision/d' "$work/models/quake_district/model.sdf"
cp "$sim/worlds/tainan_quake_yule.sdf" "$work/"

run_part() {
  local k=$1 dir="$work/part$1" config="$work/part$1.json" offset=$((100 * $1)) server board
  rm -rf "$dir"; mkdir -p "$dir"; mkfifo "$dir/cmd"; touch "$dir/fs.out"
  # 每一份用自己的 port；t_cam 改成 x500_rescue 的值
  sed -E -e "s/(\"depth_port\": )[0-9]+/\1$((15000 + offset))/" -e "s/(\"mavlink_port\": )[0-9]+/\1$((14541 + offset))/" \
      -e "s/(\"server_port\": )[0-9]+/\1$((15001 + offset))/" -e "s/(\"command_port\": )[0-9]+/\1$((15002 + offset))/" \
      -e 's/("t_cam": )\[[^]]*\]/\1[0.0, 0.0, 0.15]/' "$root/config/dev_board.json" > "$config"
  timeout 900 "$root/build/pc-release/fake_server" "$config" "$dir/fs.log" <> "$dir/cmd" > "$dir/fs.out" 2>&1 & server=$!
  timeout 900 "$root/build/pc-release/dev_board" "$config" > "$dir/board.log" 2>&1 & board=$!
  docker run --rm --network host -e GZ_PARTITION="quake-$k" \
    -e GZ_SIM_RESOURCE_PATH="$work/models:/opt/rescue/models:/opt/px4-models/models" --device /dev/dri \
    --group-add "$(getent group render | cut -d: -f3)" --group-add "$(getent group video | cut -d: -f3)" \
    -v "$root:$root:ro" -v "$work:$work" rescue-gz-bridge timeout 890 bash -c "
      python3 $root/docs/demo/gazebo/make_world.py $work/tainan_quake_yule.sdf /tmp/world.sdf 7.41
      gz sim -s -r --headless-rendering /tmp/world.sdf > /tmp/gz.log 2>&1 &
      $root/build/bridge/bridge $config > /tmp/bridge.log 2>&1 &
      python3 $here/drive.py $dir $((14541 + offset)) $work/points.txt $k $parts || tail /tmp/gz.log /tmp/bridge.log
      chmod -R a+rwX $dir" > "$dir/drive.log" 2>&1 || true
  kill "$server" "$board" 2>/dev/null || true
}

# 3. 完整流程：Gazebo → 橋接程式 → 開發板程式 → 假 server
for k in $(seq 0 $((parts - 1))); do run_part "$k" & done
wait
for k in $(seq 0 $((parts - 1))); do grep -q '^done' "$work/part$k/drive.log" || { echo "第 $k 份沒跑完："; cat "$work/part$k/drive.log"; }; done

# 4. 統計
python3 "$here/summarize.py" "$work/points.txt" "$work" > "$work/results.txt"
grep -E '^# (點數|A|B)' "$work/results.txt"
