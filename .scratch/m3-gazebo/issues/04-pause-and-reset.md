# 04: 暫停、重置 Gazebo 後能恢復

Status: ready-for-agent
Closed: 2026-12-27
Category: enhancement

**為什麼：** 模擬中途暫停或重來時，開發板不能用舊資料回答，也不能一直卡住。資料過期、sim time 倒退的規則只在單元測試和回放程式測過，這張接真的 Gazebo＋PX4 驗，對應 manual-tests 3.13、3.14。

**What to build:** 開發板程式一直開著，Gazebo 暫停 10 秒再繼續、判 `hole` 之後重置，兩種情況都不用重開開發板程式就能恢復。用現有的 `rescue_lesson4`，那裡有車子可以判出 `hole`。

## 驗收條件

### 暫停

- [x] 暫停後最慢約 1.5 秒 heartbeat 變 `no_depth`；暫停期間按「推薦」回 `no_depth`，不會用舊資料回 `ok=true`
- [x] 繼續後自動恢復成 `ok`，推薦、確認都有結果，橋接程式只剩一條連線
- [x] 記下 PX4 在暫停期間和繼續後的狀況（有沒有繼續送 MAVLink、無人機有沒有掉下來）

### 重置

- [x] 懸停在障礙物旁按「確認」，得到 `hole`；升到 7.5 m 按「推薦」，推薦點避開那裡 2 m 內，證明排除清單有作用
- [x] 重置後 sim time 倒退，開發板程式沒有重開，heartbeat 回到 `ok`
- [x] 重置後同一個地方不再被排除：按「推薦」不會回 `excluded`，而且用同一位置前後的結果比較，看得出排除清單清空了
- [x] 先試 Gazebo 自己的重置。真的 PX4 如果因此卡住，改成只重開整套模擬（PX4＋Gazebo＋橋接程式），開發板程式照樣不關；對開發板來說一樣是 sim time 倒退。用了哪一種、為什麼，寫在 Comments

### 紀錄

- [x] 兩種情況都錄檔，離線回放的結果跟假 server 的 log 相同
- [x] 結果寫進 manual-tests 的紀錄表，roadmap 打勾；恢復不了時先找出是哪一支程式的問題，要改行為先問（B-2）
- [x] 「手動測試」的步驟實際跑過、指令正確；使用者自己跑過，或說不用，才關這張

## 手動測試（使用者自己跑）

四個終端機，都在專案根目錄。先開假 server，等一下在這裡打指令：

```bash
build/pc-release/fake_server config/dev_board.json fake_server.log
```

開發板程式，整個測試都不要關：

```bash
build/pc-release/dev_board config/dev_board.json
```

模擬用預設場景，等它印 `Ready for takeoff!`：

```bash
sim/start.sh
```

### 暫停

1. 飛到 4.5 m，等它印「到了，懸停中」：

   ```bash
   sim/fly.sh 0 0 4.5
   ```

2. 暫停：

   ```bash
   docker exec rescue-px4 gz service -s /world/rescue_lesson4/control --reqtype gz.msgs.WorldControl --reptype gz.msgs.Boolean --timeout 2000 --req 'pause: true'
   ```

   假 server 的 heartbeat 約 1.5 秒內變成 `no_depth`。看到之後再打 `suggest`，要看到 `ok=false reason=no_depth`。

3. 等 10 秒再繼續，heartbeat 要自動回到 `ok`；打 `suggest`、`check` 都有結果：

   ```bash
   docker exec rescue-px4 gz service -s /world/rescue_lesson4/control --reqtype gz.msgs.WorldControl --reptype gz.msgs.Boolean --timeout 2000 --req 'pause: false'
   ```

4. 橋接程式只剩一條連線（只列出一行）：

   ```bash
   ss -Htn state established '( sport = :15000 )'
   ```

### 重置

重置要重開整套模擬，不能用 Gazebo 自己的重置（原因見 Comments）。每次 `fly.sh` 都等它印「到了，懸停中」再打指令。

1. 飛到車子旁邊 7.5 m，打 `suggest`，記下 `north_m`、`east_m`（約 −3.0、−4.7，這是還沒排除時的推薦點）：

   ```bash
   sim/fly.sh -3 -4.25 7.5
   ```

2. 降到 4.5 m，打 `check`，要看到 `reason=hole`：

   ```bash
   sim/fly.sh -3 -4.25 4.5
   ```

3. 再執行一次第 1 步的指令升回 7.5 m，打 `suggest`：推薦點離 (−3, −4.25) 要超過 2 m。第 2 步到這裡要在 5 分鐘內，不然排除會到期。

4. 在模擬的終端機按 Ctrl-C，等它結束後再開一次，等 `Ready for takeoff!`。假 server 的 heartbeat 會從 `no_depth` 回到 `ok`，`timestamp` 變小，`session_id` 不變：

   ```bash
   sim/start.sh
   ```

5. 再執行一次第 1 步的指令，打 `suggest`：推薦點要回到第 1 步那裡（差 0.25 m 內）。

## 不包含

- 只重啟 PX4、Gazebo 沒停（§12 的已知限制）
- H1V1 上的暫停和拔網路線（M5）
- 改判斷核心的規則或參數

## 風險

- PX4 SITL 跟 Gazebo 同步走時間，Gazebo 重置後 PX4 可能停住，所以驗收條件留了重開整套模擬的做法

## Comments

### 2026-12-26：開 ticket

- 不依賴 03，可以先做。

### 2026-12-26：做完，等 QA 和使用者手動測

- 程式都不用改，兩種情況開發板都自己恢復。數字在 `docs/manual-tests.md` 紀錄表。
- **暫停時的 PX4**：跟著 Gazebo 停住，暫停期間不送 MAVLink（錄檔裡 `ATTITUDE` 斷 9.4 秒），`time_boot_ms` 也不走。繼續後馬上接著送，時間沒有跳。無人機沒有掉下來，暫停前後相機高度都在 4.49～4.62 m。
- **重置用重開整套模擬**（Ctrl-C 後再執行 `sim/start.sh`），開發板程式不關。
- **Gazebo 自己的重置（`reset: {all: true}`）不能用**：深度從 0 秒重新開始，但 PX4 停住，heartbeat 一直是 `no_px4`。PX4 的 lockstep 排程器用絕對時間等待，時間倒退後，每個工作都要等 sim time 追過重置前的時間才會醒（`lockstep_scheduler.cpp`）。重置前飛到 106 秒，所以等了約 107 秒 PX4 才醒來，但感測器都沒有資料，進入 flight termination，還是不能飛。這是 PX4 的行為，不是開發板或橋接程式的問題。
- 這時開發板照 §5 回 `no_px4`，沒有拿舊資料回答。
- 重開模擬時深度和 MAVLink 的時間都倒退（65.6 → 7.4 秒），兩邊各自都會觸發 §5 的清空，沒有分開測是哪一邊先清。

### 2026-12-26：QA 和審查

- 獨立 QA 照「手動測試」從頭跑一次，驗收條件都通過，沒有 fail：暫停 35 秒和 11 秒各一次都自動恢復；重開整套模擬後推薦點差 0.04 m；兩份錄檔的離線回放都跟 log 相同。另外測過判 `hole` 後暫停再繼續，排除清單不會被誤清。
- 剛暫停的 500 ms 內按「推薦」仍可能 `ok=true`，用的是暫停前最後一幀，還沒過期（§5），照 spec。手動測試要等 heartbeat 變 `no_depth` 再按。
- 審查（規範、Spec、Adversarial）沒有 P0、P1。P2 一個：spec §14 還寫「重置 Gazebo」，照做會回 `no_px4`，看起來通過卻沒驗到排除清單，已改成重開整套模擬、`ok=true`。P3：恢復時間改成從下指令算；第一次暫停不到 10 秒，由 QA 的 11 秒補上；`ss` 加 `-H` 才只印一行。

### 2026-12-27：關閉

Merged in https://github.com/i0cRAY/dev_board/pull/29.

使用者說不用自己跑手動測試，直接關。指令 Claude 和獨立 QA 都跑過。
