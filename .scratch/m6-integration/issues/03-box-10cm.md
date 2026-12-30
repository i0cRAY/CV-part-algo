# 03: 箱子短邊照 Gazebo 組的物資箱改成 0.1 m

Status: ready-for-agent
Closed: 2026-12-30
Category: bug

**為什麼：** Gazebo 組的物資箱（`rescue_lesson4`、`tainan_quake_yule` 的 `payload_box`）是 10 × 10 × 10 cm、0.3 kg，開發板假設短邊 0.4 m（discussion A1，暫用）。短邊決定規則 A 的門檻（spec §6.2），設太大時，0.2～0.4 m 寬的坑箱子掉得進去，卻常判合格。

**What to build:** 箱子短邊改成 0.1 m，規則 A 的門檻從 0.5 m（2 格）變成 0.25 m（1 格）。spec、測試的預期照新的門檻改。

## 決定（2026-12-28，使用者）

- 照 10 cm 改，不請 Gazebo 組放大箱子：相機在機身中心前方 0.15 m，0.4 m 的箱子前緣會到 0.2 m，會撞到相機
- 判斷程式不改。一格 LOW 或 UNKNOWN 就判 `hole`，量不到的單格也算，偏保守
- 投放區 1 m、落地偏移 0.5 m、D 0.4 m 不變

## 驗收條件

- [x] `config/dev_board.json` 和 `docs/demo/gazebo/dev_board.json` 的 `box_short_side_m` 是 0.1
- [x] 單元測試：0.1 m 時外圈內側孤立的 0.2 m 小坑（在一格中間）、單格量不到都是 `hole`；0.4 m 時照舊放過（門檻兩邊）
- [x] 單元測試：規則第 7 步（Z 無效比例 > 10%）仍有剛好合格和不合格的案例
- [x] spec §6.2、§11、§12、§14，discussion A1，manual-tests 2.17 跟新的值一致
- [x] `pc-debug`、`pc-release` 全過
- [x] 三份 Gazebo 錄檔（`docs/recordings.md`）只改這個值離線回放，結果跟原本一樣

## 不包含

- 量 10 cm 箱子的落地偏移
- Gazebo 組 `quake_drop_mission.py` 的投放高度（12 m，要改成 4.5 m，見 discussion A2）

## Comments

### 2026-12-28：做完，等審查

- `pc-debug`（ASan＋UBSan）、`pc-release` 各 339 個測試全過。判斷程式沒改，沒有跑 `h1v1`（E-5）。
- 三份錄檔只改 `box_short_side_m` 離線回放，跟當時的 log 完全相同。錄檔資料夾裡的設定檔沒有動，仍是 0.4 m。沒有用 Gazebo 重飛。
- 漏判的新數字在 spec §12：0.3～0.4 m 的坑從約 48～95% 降到 0～0.5%；0.1～0.2 m 的坑仍抓不可靠。用暫存的小模擬算的，沒放進 repo。
- 外圈最外側的 0.2 m 小坑仍判合格：坑壁擋住坑底，低的點只佔那格約 18%，不到 `h20` 的 20%。寫成已知限制（§14）。
- 規則 B、規則 A 門檻的另一側改用箱子短邊 0.4 m 的設定測，不然預設值下規則 A 會先擋掉，測不到。
- 順便修好「無效像素打到中位數高度」的測試：hfov 改 60° 後坑落在畫面外，把中位數改成最低點也不會失敗。坑移進畫面後，同樣的改法會失敗。
- A1 原本是全組要回答的題目，這次由使用者決定，其他組還沒確認。

### 2026-12-30：合併，關閉

Merged in https://github.com/i0cRAY/dev_board/pull/32. 使用者自己合併，CI 的 `pc-debug`、`pc-release` 都過。
