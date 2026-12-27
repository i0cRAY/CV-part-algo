# 06: 錄下各場景的深度和姿態，留給上板和 demo 用

Status: ready-for-agent
Closed: 2026-12-27
Category: enhancement
Blocked by: 05

**為什麼：** 前面每張票測試時都有錄檔，但只放在暫存資料夾，沒有留下一套。之後 M5 要用同一份錄檔比對 PC 和 H1V1 的結果（manual-tests 5.6），M7 demo 也要備好錄檔。對應 roadmap M3「錄下各場景的深度和姿態，之後在自己的電腦回放」。

**What to build:** 平地、九宮格、育樂街各錄一份真的 PX4＋Gazebo 的錄檔，存在專案外的固定資料夾；repo 裡有清單，不開 Gazebo 就能回放，結果跟錄的時候一樣。錄檔不見了，照清單的步驟可以重錄。

## 已查到的事

- 錄檔用開發板程式的 `--record`，不會蓋掉已經有的檔案。深度 10 FPS 時約 0.5 MB／秒（M3 05 的兩份各約 40 MB），不放進 git
- 錄檔只記 `camera.depth` 的尺寸，沒有記整份設定檔；回放要用錄的時候同一份設定檔，門檻改了檢查不到（`src/link/recording.h`）。所以設定檔要跟錄檔一起存
- H1V1 的 Linux 只分到 384 MB 記憶體，rootfs 是 ramdisk，所以每份錄檔不要太大
- 育樂街 D14 在 PX4 north 45、east −43，巡航高度 30 m 避開建築和電線（M3 01）。當時用 `x500_rescue`，這次改用 demo 的 `x500_rescue_grip`

## 驗收條件

### 錄檔

- [x] 三個場景各一份：平地 `flat`、九宮格 `rescue_lesson4`、育樂街 `tainan_quake_yule` 的 D14，都用 `x500_rescue_grip`、不開雜訊
- [x] 每份都有 7.5 m 懸停按「推薦」、下降、4.5 m 懸停按「確認」，log 裡看得到結果。照實記下，不為了合格重挑地點
- [x] 三份合起來至少有一次確認合格、一次確認不合格（九宮格的車子旁邊是 `hole`，M3 04）
- [x] 每份不超過 60 MB：到了第一個懸停點再開開發板程式開始錄
- [x] 存在 `~/rescue-recordings/`，每個場景一個資料夾，裡面有錄檔、假 server 的 log、當時的設定檔

### 回放

- [x] 每份用它自己的設定檔離線回放（`--replay-offline`），跟假 server 的 log 相同
- [x] 每份用回放程式 `--play` 走網路播一次，不開 Gazebo：heartbeat `state=ok`，在假 server 按「推薦」、「確認」有結果

### 紀錄

- [x] repo 裡有清單：每份的場景、機型、飛了哪裡、按了什麼、結果、錄的時候的 commit、檔案大小、sha256，和重錄、回放的指令
- [x] 重錄的指令實際跑過；結果寫進 manual-tests 的紀錄表，roadmap 打勾
- [x] 「手動測試」的步驟實際跑過、指令正確；使用者自己跑過，或說不用，才關這張

## 手動測試（使用者自己跑）

不用開 Gazebo。三個終端機，都在專案根目錄（其他兩份換資料夾名稱，清單在 `docs/recordings.md`）：

1. 假 server：

   ```bash
   build/pc-release/fake_server ~/rescue-recordings/flat/dev_board.json fake_server.log
   ```

2. 開發板程式：

   ```bash
   build/pc-release/dev_board ~/rescue-recordings/flat/dev_board.json
   ```

3. 播錄檔。假 server 的 `last agl` 降到 4.5 左右、不再變了（開播約 20 秒後），在假 server 打 `check`，要看到 `ok=true`：

   ```bash
   build/pc-release/replay ~/rescue-recordings/flat/dev_board.json --play ~/rescue-recordings/flat/rec.bin
   ```

## 不包含

- 10 m 建築（manual-tests 3.8）：2026-12-26 決定先不做
- 在 H1V1 上回放和比對：M5
- 有雜訊的錄檔：demo 要不要開雜訊還沒決定（`discussion.md` G7）
- 把錄檔傳到雲端或給其他組

## 風險

- 錄檔只存在這台電腦，硬碟壞了就要重錄，所以清單要寫到能照著重錄
- 之後設定檔的門檻改了，用新設定檔回放舊錄檔，結果會跟當時的 log 不同，這是正常的
- 育樂街場景大，FPS 可能比較低，照實記下

## Comments

### 2026-12-27：開 ticket

- 使用者同意範圍：平地、九宮格、育樂街三個場景，錄檔存在專案外的固定資料夾，repo 只記清單和重錄的指令。
- 資料夾 `~/rescue-recordings/`、每份 60 MB 的上限是 Claude 開票時訂的，要改直接改這張。

### 2026-12-27：做完，等審查和使用者手動測

- 三份錄檔在 `~/rescue-recordings/`，各 11～12 MB，離線回放跟當時的 log 相同，走網路播的結果也一樣。清單是 `docs/recordings.md`。
- 九宮格刻意選車子旁邊，確認是 `hole`；平地和育樂街 D14 合格。育樂街的 FPS 沒有掉，也是 10。
- 錄的步驟寫成 `sim/record_scene.sh`，錄完會自己離線回放比對。開發板要等假 server 開好才開，不然最前面幾則會漏掉，log 就跟回放不同。
- 「手動測試」的步驟 Claude 跑過，使用者還沒跑。
- 腳本失敗的情況也試過：資料夾已經存在、場景名稱打錯、中途按 Ctrl-C，都會停下來說明，不會留下模擬或程式。

### 2026-12-27：合併，還沒關

Merged in https://github.com/i0cRAY/dev_board/pull/31.

剩「手動測試」：使用者自己跑過，或說不用，才關這張。

### 2026-12-27：關閉

使用者說不用自己跑手動測試，直接關。指令 Claude 跑過，這張沒有另外做獨立 QA。
