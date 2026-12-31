# 01: demo 備案視窗

Status: ready-for-agent
Category: enhancement

**為什麼：** GTK UI 可能來不及。只開 Gazebo 視窗看得到無人機飛，看不到開發板做了什麼。

**What to build:** `sim/operator_view.py`：朝下的即時畫面，疊上開發板的回答，用鍵盤送推薦、換一個、確認，並自動飛到推薦點。設計見 `docs/superpowers/specs/2026-12-31-operator-view-design.md`，步驟見 `docs/superpowers/plans/2026-12-31-operator-view.md`。

## 決定（2026-12-31，使用者）

- 要做備案
- 用自動飛，不做鍵盤手動飛行

## 驗收條件

- [ ] `tainan_quake_yule` 連續走完 3 次「推薦 → 飛過去 → 確認」
- [ ] 無人機移動時，推薦的框留在地面同一個位置
- [ ] 設計文件「狀況提示」的每一列都試過
- [ ] 飛行中關掉視窗，無人機飛完後懸停
- [ ] `sim/*_test.py` 全過；`measure.py`、`landmark_error.py` 的結果跟改之前一樣
- [ ] README 寫了怎麼用
