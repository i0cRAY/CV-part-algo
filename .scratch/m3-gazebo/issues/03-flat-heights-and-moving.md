# 03: 平地各高度的離地高度和確認，加上移動中確認

Status: ready-for-agent
Closed: 2026-12-26
Category: enhancement

**為什麼：** 高度、`too_low`／`too_high`、`moving` 只用合成深度測過（M1）。這張用真的 PX4＋Gazebo 複驗，對應 manual-tests 3.6、3.7、3.9。

**What to build:** 無人機在一塊夠大的平地上懸停在不同高度，假 server 看得到 `agl`，按「確認」的結果照 §14；1 m/s 飛行中按「確認」回 `moving`，停穩再按就合格。平地場景放在自己的 repo，啟動腳本可以直接載入。

## 驗收條件

### 場景

- [x] 平地場景檔放在自己的 repo，`sim/start.sh` 用場景名稱就能載入，不用重建 image；原本的場景照樣能用
- [x] 不改 Gazebo 組的模型和場景，不改 PX4 原始碼
- [x] 平地大到離地 25 m 時整個深度畫面都是地面，用 `x500_rescue_grip` 掛箱子也飛得起來

### 高度和確認（相機離地，水平懸停）

- [x] 1.5／3.0／4.5／7.5／12／18 m：`agl` 跟同一時刻的 Gazebo 真值對照，記下每個高度的誤差；25 m 的 `agl` 是 `null`，程式不會當掉
- [x] 各高度按「確認」：1.5 m、3.0 m `too_low`；4.5 m 合格；7.5、12、18 m `too_high`；25 m `invalid_depth`
- [x] 12、18 m 按「推薦」回 `too_high`，25 m 回 `invalid_depth`；7.5 m 推薦找得到
- [x] pitch 4° 不在 Gazebo 測（2026-12-26 使用者決定：PX4 傾著就會加速，懸停時做不到）。確認單元測試涵蓋 §14 那一列：現在的 `t_cam`，pitch 4°，3.5 m `too_low`、4.5 m 合格；沒有就補，期望值照 §11 手算（E-1）
- [x] manual-tests 3.6、3.7 和 roadmap 的高度清單跟著改成 3.0 m、水平，寫明 pitch 4° 由單元測試驗

### 移動中確認

- [x] 4.5 m、1 m/s 等速飛行中按「確認」回 `moving`；停穩再按合格。收幀的那段時間都要在等速，不能落在起步或煞車

### 紀錄

- [x] 每一項都錄檔，離線回放的結果跟假 server 的 log 相同
- [x] 結果寫進 manual-tests 的紀錄表，roadmap 打勾；不符時記下原因，不改門檻、不自己加規則（B-2）
- [x] 「手動測試」的步驟實際跑過、指令正確；使用者自己跑過，或說不用，才關這張

## 手動測試（使用者自己跑）

四個終端機，都在專案根目錄。先重新編譯，用最新的程式：

```bash
cmake --preset pc-release && cmake --build --preset pc-release
```

1. 假 server，等一下在這裡打指令：

   ```bash
   build/pc-release/fake_server config/dev_board.json fake_server.log
   ```

2. 開發板程式：

   ```bash
   build/pc-release/dev_board config/dev_board.json
   ```

3. 模擬（平地場景叫 `flat`），等它印 `Ready for takeoff!`：

   ```bash
   sim/start.sh flat
   ```

4. 飛到 4.5 m，到了之後在假 server 打 `check`，要看到 `ok=true`；換成其他高度重複：

   ```bash
   sim/fly.sh 0 0 4.5
   ```

5. 移動中確認：先飛回起點 4.5 m（重跑時也一樣，不然會從現在的位置斜著飛），等它印「到了，懸停中」：

   ```bash
   sim/fly.sh 0 0 4.5
   ```

   再等速往北飛。印「等速 1.0 m/s」後再等約 5 秒，在假 server 打 `check`，要看到 `moving`（太早按，起步時傾角可能剛好超過 5° 變成 `tilted`）；停穩再打一次，要看到 `ok=true`：

   ```bash
   sim/fly.sh 20 0 4.5 --speed 1
   ```

## 不包含

- 10 m 建築（3.8）：2026-12-26 使用者決定先不做
- 雜訊（05）、暫停和重置（04）
- 改判斷核心的規則或參數

## 風險

- 1.5 m 很低，PX4 可能受地面影響飄移或落地；飛不穩時照實記錄

## Comments

### 2026-12-26：開 ticket

- 使用者同意 pitch 4° 只靠單元測試，Gazebo 改測水平 3.0 m（下限約 3.23 m，§11）和 4.5 m。
- 使用者想自己手動測，所以每張票都有「手動測試」一節。

### 2026-12-26：做完，等人審和使用者手動測

- 平地場景是 `sim/worlds/flat.sdf`，`sim/start.sh flat` 只把這個檔案掛進容器，不用重建 image；預設的 `rescue_lesson4` 重開過，照樣能用。
- 各高度的 `agl` 跟真值最大差 0.7 mm，確認和推薦都照驗收條件；1.5 m 飛得穩，沒有飄移或落地。數字在 `docs/manual-tests.md` 紀錄表。
- 移動中確認飛了兩趟都回 `moving`。第一趟按太早，收幀時速度 0.93～0.95 m/s，所以多飛一趟，等速 8 秒後才按（1.00～1.02 m/s）。
- 起步和煞車的傾角最大到 5.1°，比 `fly.py` 註解原本寫的 4.9° 大，那時按「確認」可能是 `tilted`。加速度沒改，改了註解和手動測試的步驟（等印「等速」再按）。
- pitch 4° 的單元測試原本沒有用現在的 `t_cam` 測，補了 3.5／4.5 m，和下限 3.97 m 兩邊的 3.9／4.05 m。
- 「手動測試」的指令 Claude 跑過，使用者還沒跑。

### 2026-12-26：QA 和審查

- 獨立 QA 重飛一次，驗收條件都通過（`agl` 最大差 0.76 mm）。找到一個 M3 02 就有的問題：`fly.sh --speed` 距離太短時，切到 Offboard 之後才報錯結束，PX4 收不到設定點就自己返航；重跑手動測試第 5 步會碰到。改成切換之前先檢查，無人機留在原地懸停。
- 審查（規範、Spec、Adversarial）只有一個 P3：手動測試第 5 步沒有先回到起點 4.5 m，從別的高度開始會斜著下降，卻一樣回 `moving`。已補上這一步。

### 2026-12-26：合併，還沒關

Merged in https://github.com/i0cRAY/dev_board/pull/28.

剩「手動測試」：使用者自己跑過，或說不用，才關這張。

### 2026-12-26：關閉

使用者說不用自己跑手動測試，直接關。指令 Claude 和獨立 QA 都跑過。
