# 07: 跟上 Gazebo 組 2026-12-30 的更新

Status: ready-for-agent
Closed: 2026-12-30
Category: enhancement

**為什麼：** Gazebo 組在 `5687e36` 替育樂街的碰撞網格加了法向量，不用我們自己補了；`26f8fd5` 又加了跟拍機型 `x500_rescue_chase`。`sim/Dockerfile` 還固定在 `5564a3a`，而且 `sim/add_normals.py` 遇到有法向量的檔案會報錯，只改 commit 會建不起來。

**What to build:** image 改用 `26f8fd5`，拿掉自己補法向量的步驟，重跑受影響的場景。

## 驗收條件

- [x] `sim/Dockerfile` 固定在 `26f8fd5`，`sim/add_normals.py` 刪掉，image 建得起來
- [x] 新舊碰撞網格逐面比對，形狀不變；其他模型和場景沒有改
- [x] 育樂街 D14：用 Gazebo 組原本的碰撞網格開得起來，推薦、確認的結果跟 M3 06 的錄檔一樣，`agl` 跟真值差 1 mm 內
- [x] 九宮格車子旁邊：確認仍是 `hole`
- [x] `x500_rescue_chase` 在育樂街飛得起來，深度仍是 10 Hz

## 不包含

- 錄跟拍影片（`record_cam.py`）
- 重錄 `docs/recordings.md` 的錄檔、重跑 `docs/demo/quake/` 的測試：深度來自畫面用的模型，這次沒有改
- Gazebo 組的投放高度：`26f8fd5` 還是 12 m（discussion A2）

## Comments

### 2026-12-30：做完，等審查

- 碰撞網格逐面比對：少掉 62 個面積是 0 的面，其他完全相同。兩版之間，模型和場景只改了這個檔、多了 `x500_rescue_chase`。
- 實飛結果在 `docs/manual-tests.md` 紀錄表。三次都是 7.5 m 推薦、4.5 m 確認，在獨立網路的容器裡跑（當時主機上另有一套舊版模擬開著），沒有經過 `sim/start.sh`，但用同一個 `container.sh` 和相同的環境變數。
- `sim/Dockerfile` 把 Gazebo 組的模型移到 PX4 編譯之後才放，以後換 commit 不用重編 PX4。
- 沒驗：同時錄跟拍畫面時深度還有沒有 10 Hz。這次沒有程式訂閱 `/chase/image`。
- 開發板程式沒改。

### 2026-12-30：合併，關閉

Merged in https://github.com/i0cRAY/dev_board/pull/33. 使用者自己合併，CI 的 `pc-debug`、`pc-release` 都過。
