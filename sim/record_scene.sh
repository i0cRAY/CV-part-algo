#!/bin/bash
# 測試用：錄一份場景的錄檔（M3 06）。開模擬、飛到指定位置 7.5 m 按「推薦」、降到 4.5 m 按「確認」，再離線回放檢查。
# 用法：sim/record_scene.sh <場景> <north> <east> <輸出資料夾，不能已經存在> [巡航高度，見 fly.py]
# 資料夾裡有 rec.bin（錄檔）、fake_server.log（當時的結果）、dev_board.json（當時的設定檔，回放要用這一份）。
# 要先編好 pc-release 和橋接程式、建好 rescue-px4。到了 7.5 m 才開始錄，錄檔才不會太大（一秒約 0.5 MB）
set -e
[ $# -ge 4 ] || { sed -n '3p' "$0" >&2; exit 2; }
root="$(cd "$(dirname "$0")/.." && pwd)"
world="$1" north="$2" east="$3" out="$4" cruise=("${@:5:1}")
bin="$root/build/pc-release"
HOVER_S=5       # 每個高度懸停時多錄一段，回放時才有時間按指令
[ -x "$bin/dev_board" ] && [ -x "$bin/fake_server" ] || { echo "pc-release 還沒編（README「編譯與測試」一節）" >&2; exit 1; }
[ -z "$(docker ps -q -f name=^rescue-px4$)" ] || { echo "模擬已經開著，先關掉" >&2; exit 1; }
mkdir -p "$(dirname "$out")" && mkdir "$out"
out="$(cd "$out" && pwd)"
cp "$root/config/dev_board.json" "$out/"
tmp="$(mktemp -d)"
finish() {
  status=$?
  kill $(jobs -p) 2>/dev/null || true
  wait || true
  rm -rf "$tmp"
  [ $status = 0 ] || echo "沒有錄成，$out 不完整，重錄前先刪掉" >&2
  exit $status
}
trap finish EXIT
trap 'exit 1' INT TERM

# 等檔案裡出現某個樣式，寫檔案的程式先結束就不等了：wait_for <pid> <檔案> <樣式> <最多幾秒> <等什麼>
wait_for() {
  for _ in $(seq "$4"); do
    grep -q "$3" "$2" 2>/dev/null && return
    kill -0 "$1" 2>/dev/null || break
    sleep 1
  done
  echo "沒有等到$5（最多等 $4 秒）" >&2; tail -5 "$2" >&2; exit 1
}

"$root/sim/start.sh" "$world" > "$tmp/sim.out" 2>&1 < /dev/null &
sim=$!
wait_for $sim "$tmp/sim.out" "Ready for takeoff" 120 "模擬開好"
"$root/sim/fly.sh" "$north" "$east" 7.5 "${cruise[@]}"

mkfifo "$tmp/commands"
exec 3<> "$tmp/commands"  # 一直開著，假 server 才不會讀到檔尾
"$bin/fake_server" "$out/dev_board.json" "$out/fake_server.log" < "$tmp/commands" > "$tmp/server.out" 2>&1 &
server=$!
# 開發板一開就送，假 server 還沒綁 port 的話最前面幾則會漏掉，log 就跟回放不同
wait_for $server "$tmp/server.out" "listening" 10 "假 server 開好"
"$bin/dev_board" "$out/dev_board.json" --record "$out/rec.bin" > "$tmp/board.out" 2>&1 &
board=$!
wait_for $board "$out/fake_server.log" "^heartbeat.* state=ok" 15 " heartbeat ok"
sleep $HOVER_S
echo suggest >&3
wait_for $board "$out/fake_server.log" "^drop_suggestion" 10 "推薦的結果"
sleep $HOVER_S
"$root/sim/fly.sh" "$north" "$east" 4.5
echo check >&3
wait_for $board "$out/fake_server.log" "^drop_check" 10 "確認的結果"
sleep $HOVER_S
kill $board; wait $board || true
sleep 1  # 最後幾個 datagram 還在路上
kill $server; wait $server || true

"$bin/dev_board" "$out/dev_board.json" --replay-offline "$out/rec.bin" > "$tmp/replay.log"
cmp "$tmp/replay.log" "$out/fake_server.log" || { echo "離線回放跟假 server 的 log 不同" >&2; exit 1; }
grep -E "^drop_" "$out/fake_server.log"
echo "離線回放跟假 server 的 log 相同（$(wc -l < "$out/fake_server.log") 行）"
(cd "$out" && du -h rec.bin && sha256sum rec.bin)
