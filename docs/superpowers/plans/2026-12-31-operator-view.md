# demo 備案視窗 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 一個視窗顯示無人機朝下的即時畫面和開發板的回答，用鍵盤走完「推薦 → 飛過去 → 確認」。

**Architecture:** 容器裡的 `camera_stream.py` 把彩色影像和真實姿態寫到 stdout，主機的 `camera_feed.py` 讀回來。`operator_state.py` 是純邏輯（解析假 server 的輸出、按鍵能不能按、結果何時失效），時間由外面傳進來。`operator_view.py` 用 GTK 3 顯示，並管理三個子程式。

**Tech Stack:** Python 3 標準函式庫、GTK 3（PyGObject、pycairo，已安裝）、容器內的 `gz.transport`；測試用 `unittest`。

**Spec:** `docs/superpowers/specs/2026-12-31-operator-view-design.md`

## Global Constraints

- 不改 `src/`、`config/`；不裝新套件
- 工具放 `sim/`，測試是 `sim/<名稱>_test.py`，用 `python3 sim/<名稱>_test.py` 執行，不用開模擬
- 註解和畫面文字用繁體中文；有單位的名字以 `_m`、`_ms`、`_s` 結尾（B-7）；數字要具名（A-5）
- 世界座標是 Gazebo 的 ENU，機身 FLU；`north_m`、`east_m`、`down_m` 是 PX4 的 NED
- 一個 issue 一個 PR（F-1）：在分支 `feat/m7-operator-view` 做。工作目錄有使用者沒 commit 的檔案，commit 時只加自己的
- 只停自己開的程式。`rescue-px4` 容器可能是使用者開著的，要飛之前先問

## Review Focus

- 視窗在飛行中關掉：`fly.py` 要飛完並切回懸停（Task 4）
- 模擬重開，sim time 倒退：姿態紀錄和舊的框要清掉（Task 2、4）
- 晚到的回答：逾時之後才到的，不能當成下一次請求的回答（Task 3）
- `agl=null` 時確認：照樣顯示結果文字，只是不畫框（Task 3）
- 推薦點的地面比起飛點高或低：飛行高度要補回來（Task 3）

---

### Task 1: 抽出共用的姿態計算

`measure.py`、`landmark_error.py` 一 import 就會執行，所以要用的函式先搬出來。行為不變。

**Files:**
- Create: `sim/drone_pose.py`
- Modify: `sim/measure.py`、`sim/truth.py`、`sim/landmark_error.py`
- Test: `sim/truth_test.py`

**Interfaces:**
- Produces（`drone_pose.py`，從 `measure.py` 搬）：`camera_offset(name: str) -> tuple[float, float, float]`、`rotate(q, v)`、`truth_row(sim_ms, pose, camera) -> tuple`（11 個數字：sim_ms、相機 xyz、機身中心 xyz、四元數 wxyz）
- Produces（`truth.py`）：`camera_pose(row, yaw_rad=0.0, camera_shift=(0.0, 0.0, 0.0)) -> (eye, axes, base, yaw)`，`row` 是不含時間的 10 個數字；`project(eye, axes, point, width, height) -> (u, v, ahead)`，從 `landmark_error.py` 搬

- [ ] **Step 1: 改之前先存基準**

用 `docs/recordings.md` 裡的一份錄檔和它的真值跑 `landmark_error.py`，輸出存到 scratchpad。沒有留真值的話，等 Task 4 開模擬時照 `measure.py` 的說明各跑一次改前（`git stash` 不要用，改用 `git worktree`）和改後的版本。

- [ ] **Step 2: 寫會失敗的測試**

```python
LEVEL_EAST = (0, 0, 10, 0, 0, 10, 1, 0, 0, 0)  # 機身水平、朝東，相機在 10 m

def test_point_ahead_is_up_in_image(self):
    eye, axes, _, _ = camera_pose(LEVEL_EAST)
    u, v, ahead = project(eye, axes, (1, 0, 0), 640, 480)  # 東邊 1 m
    self.assertAlmostEqual(u, 320, places=2)
    self.assertAlmostEqual(v, 240 - 55.43, places=1)       # 焦距 554.26 / 10 m
    self.assertAlmostEqual(ahead, 10)

def test_point_on_the_left_is_left_in_image(self):
    eye, axes, _, _ = camera_pose(LEVEL_EAST)
    u, _, _ = project(eye, axes, (0, 1, 0), 640, 480)      # 北邊 1 m，朝東時在左邊
    self.assertAlmostEqual(u, 320 - 55.43, places=1)
```

- [ ] **Step 3: 執行，確認失敗** — `python3 sim/truth_test.py`，預期 `ImportError: camera_pose`
- [ ] **Step 4: 搬函式**，`Truth.at` 改成呼叫 `camera_pose`，`measure.py`、`landmark_error.py` 改成 import
- [ ] **Step 5: 執行** `python3 sim/truth_test.py && python3 sim/box_test.py`，預期 `OK`；`landmark_error.py` 的輸出跟基準 `diff` 沒有差別
- [ ] **Step 6: Commit** — `refactor(sim): 抽出共用的姿態計算（M7 01）`

---

### Task 2: 相機畫面和姿態傳到主機

**Files:**
- Create: `sim/camera_stream.py`（容器裡跑）、`sim/camera_feed.py`（主機）
- Test: `sim/camera_feed_test.py`

**Interfaces:**
- Consumes: Task 1 的 `camera_offset`、`truth_row`、`camera_pose`、`project`、`truth.lerp`、`truth.pixel_ray`
- Produces（`camera_feed.py`）：
  - 格式，little-endian：姿態是 `b"P"` 加 `<11d`；影像是 `b"I"` 加 `<QII`（sim_ms、寬、高）加寬 × 高 × 3 bytes RGB
  - `read_records(stream)`：產生器，給 `("P", tuple)` 或 `("I", (sim_ms, width, height, data))`；資料斷在中間時正常結束
  - `class PoseHistory`：`add(row) -> bool`（sim time 倒退時清空並回 True）、`at(sim_ms) -> (eye, axes, base, yaw) | None`；保留最近 10 秒
  - `ground_point(pose, u, v, depth_m, width, height) -> (east, north, up)`：`depth_m` 是垂直距離
  - `zone_corners(centre, yaw, side_m) -> list`：地面上邊長 `side_m`、對齊機頭的四個角

- [ ] **Step 1: 寫會失敗的測試**

```python
def test_ground_point_goes_back_to_the_same_pixel(self):
    pose = camera_pose(LEVEL_EAST)
    point = ground_point(pose, 320, 240 - 55.4256, 10.0, 640, 480)
    for got, want in zip(point, (1.0, 0.0, 0.0)):
        self.assertAlmostEqual(got, want, places=3)

def test_history_interpolates_between_poses(self):    # 100 ms 和 120 ms 中間，相機 x 0 → 1
    self.assertAlmostEqual(history.at(110)[0][0], 0.5)

def test_history_has_no_pose_outside_range(self):
    self.assertIsNone(history.at(130))

def test_opposite_quaternion_sign_is_same_attitude(self):  # q 和 −q 內插後姿態不變
    self.assertAlmostEqual(history.at(110)[3], 0.0)

def test_time_going_back_clears_history(self):
    self.assertTrue(history.add((5, *LEVEL_EAST)))
    self.assertIsNone(history.at(110))

def test_truncated_image_ends_quietly(self):
    self.assertEqual(list(read_records(io.BytesIO(b"I" + struct.pack("<QII", 1, 640, 480) + b"\0" * 10))), [])

def test_zone_corners_follow_heading(self):           # 朝東、邊長 1 m：四個角是 (±0.5, ±0.5)
    self.assertEqual({(round(x, 3), round(y, 3)) for x, y, _ in zone_corners((0, 0, 0), 0.0, 1.0)},
                     {(0.5, 0.5), (0.5, -0.5), (-0.5, 0.5), (-0.5, -0.5)})
```

- [ ] **Step 2: 執行，確認失敗** — `python3 sim/camera_feed_test.py`，預期 `ModuleNotFoundError`
- [ ] **Step 3: 寫 `camera_feed.py`**，測試全過
- [ ] **Step 4: 寫 `camera_stream.py`**

不收參數。從 topic 清單找 `/world/<場景>/model/x500_rescue*_0/link/camera_link/sensor/rgb_camera/image`，找不到就印到 stderr 並回 1。場景名稱從 topic 取，姿態訂 `/world/<場景>/dynamic_pose/info`。影像不是 `RGB_INT8` 或長度不對時報錯結束。callback 只放進佇列，由主執行緒寫出；影像最多排 2 張，滿了丟舊的，姿態不丟。寫出失敗（`BrokenPipeError`）就 `os._exit(0)`，視窗關掉後容器裡才不會留下程式。

- [ ] **Step 5: 接真的模擬檢查**（只讀，不飛）

Run: `timeout 5 docker exec rescue-px4 python3 "$PWD/sim/camera_stream.py" | python3 -c "import sys; sys.path.insert(0,'sim'); from collections import Counter; from camera_feed import read_records; print(Counter(k for k,_ in read_records(sys.stdin.buffer)))"`

Expected: 約 60 張以上的 `I`、200 筆以上的 `P`；之後 `docker top rescue-px4` 看不到 `camera_stream.py`

- [ ] **Step 6: Commit** — `feat(sim): 把朝下相機的畫面和姿態傳到主機（M7 01）`

---

### Task 3: 操作的狀態（純邏輯）

**Files:**
- Create: `sim/operator_state.py`
- Test: `sim/operator_state_test.py`

**Interfaces:**
- Produces：
  - `parse_line(line: str) -> tuple[str, dict[str, str]] | None`：假 server 的一行 → `("drop_suggestion" | "drop_check" | "heartbeat" | "height" | "sent", 欄位)`；`discarded`、`resent` 和其他行回 None。`height` 摘要取 `last agl`
  - `fly_arguments(point: dict[str, str]) -> list[str]`：`[north, east, 相機高度]`，公尺、三位小數
  - `class OperatorState`，時間 `now_s` 都由外面傳進來：
    - `can(key: str) -> bool`，`key` 是 `"s" | "n" | "g" | "c"`
    - `request(key, now_s)`、`on_line(line, now_s)`、`tick(now_s, base)`（`base` 是機身中心的世界座標或 None）
    - `fly_started()`、`fly_ended(ok: bool, last_line: str)`、`reset()`
    - 屬性：`suggestion: dict | None`、`check: dict | None`、`agl_m: float | None`、`message: str`（回答或錯誤）、`board_warning: str | None`

具名常數：`REPLY_TIMEOUT_S = 5`、`HEARTBEAT_TIMEOUT_S = 3`、`CHECK_VALID_S = 10`、`CHECK_VALID_M = 0.5`、`DROP_CAMERA_M = 4.5`、`TAKEOFF_GROUND_DOWN_M = 0.24`（起飛點的地面在 PX4 原點下方多少，等於 `t_cam` 的 0.15 加 `fly.py` 的 `CAMERA_UP_M`）。

相機高度 = `DROP_CAMERA_M + TAKEOFF_GROUND_DOWN_M − down_m`。

回答用 `request_id` 對：`request()` 之後從 `sent …` 那行記下 `request_id`，只收 `request_id` 相同的結果。

畫面文字：

- 推薦：`推薦：前方 1.8 m、左邊 2.2 m`（負的 `forward_m` 是後方，正的 `right_m` 是右邊）；找不到：`找不到可以投的地方：<原因>`
- 確認：`可以投`；`不能投：<原因>`
- 原因：`hole` 周圍高低差太大、`rough` 地面不平、`slope` 坡度太大、`invalid_depth` 深度無效太多、`too_low` 太低、`too_high` 太高、`tilted` 機身太斜、`moving` 還在移動、`no_depth` 沒有深度、`no_px4` 沒有飛控資料、`terrain` 地形都不合格、`excluded` 都在排除範圍

- [ ] **Step 1: 寫會失敗的測試**

```python
SENT = "[   1.000 s] sent suggest_request request_id=0"
FOUND = ("[   1.100 s] drop_suggestion request_id=0 request_session_id=7 frame_timestamp=36500 ok=true pixel_u=153 "
         "pixel_v=110 forward_m=1.750 right_m=-2.250 north_m=11.349 east_m=-2.252 down_m=0.240 depth_m=7.477 "
         "height_diff_m=-0.769 reason=null session_id=8 seq=590 timestamp=36600")

def test_suggestion_enables_flight(self):
    s = OperatorState(); self.assertFalse(s.can("g"))
    s.request("s", 0.0); self.assertFalse(s.can("c"))     # 等回答時不能再按
    s.on_line(SENT, 0.0); s.on_line(FOUND, 0.1)
    self.assertTrue(s.can("g")); self.assertEqual(s.message, "推薦：前方 1.8 m、左邊 2.2 m")

def test_late_reply_is_not_the_next_answer(self):         # 第一次逾時，再按一次後 request_id=0 才到
    self.assertIsNone(s.suggestion)

def test_reply_timeout(self):                             # 剛好 5 秒還在等，超過才算
    s.tick(5.0, None); self.assertFalse(s.can("s"))
    s.tick(5.1, None); self.assertTrue(s.can("s")); self.assertEqual(s.message, "開發板沒有回答")

def test_check_expires_by_time_and_distance(self):        # 10 秒、0.5 m 兩邊各測
def test_flight_height_follows_ground(self):
    self.assertEqual(fly_arguments({"north_m": "1", "east_m": "2", "down_m": "0.240"}), ["1.000", "2.000", "4.500"])
    self.assertEqual(fly_arguments({"north_m": "1", "east_m": "2", "down_m": "0.000"})[2], "4.740")

def test_null_agl(self):
    s.on_line("[   2.000 s] height x30 (agl null x30), last agl=null", 2.0); self.assertIsNone(s.agl_m)

def test_board_warning(self):                             # 沒收到過、超過 3 秒、no_px4 都有提示；ok 時是 None
def test_no_requests_while_flying(self):                  # fly_started() 後 s、n、g、c 都不能按
def test_new_suggestion_clears_old_results(self):         # request("s") 後 suggestion、check 都是 None
def test_every_reason_has_text(self):                     # 跟 src/core/spec_strings.cpp 的原因字串逐一比對
```

只有名稱的測試，斷言照右邊的註解寫。

- [ ] **Step 2: 執行，確認失敗** — `python3 sim/operator_state_test.py`，預期 `ModuleNotFoundError`
- [ ] **Step 3: 寫 `operator_state.py`**，測試全過
- [ ] **Step 4: Commit** — `feat(sim): 備案視窗的操作狀態（M7 01）`

---

### Task 4: 視窗

**Files:**
- Create: `sim/operator_view.py`
- Modify: `README.md`（「PX4 SITL＋Gazebo」一節，`sim/view.sh` 那段後面。這個檔案有使用者沒 commit 的改動，用 `git add -p` 只加自己的段落）

**Interfaces:**
- Consumes: Task 2 的 `read_records`、`PoseHistory`、`ground_point`、`zone_corners`；Task 1 的 `project`；Task 3 的 `OperatorState`、`fly_arguments`

- [ ] **Step 1: 寫視窗**

用法 `sim/operator_view.py [設定檔，預設 config/dev_board.json]`。畫面照設計文件：上面是 640×480 的影像（視窗放大時等比例放大），高度在左上角；下面兩行是 `message` 和按鍵說明，不能按的鍵變灰。

- 讀 stdout 的執行緒只用 `GLib.idle_add` 交給主執行緒，不直接碰 GTK；影像只留最新一張
- 推薦的地面座標：收到回答時用 `history.at(frame_timestamp)` 和 `ground_point` 算一次並存起來；沒有那一刻的姿態就只顯示文字
- 確認的框：中心是收到結果時機身的 x、y，地面高度是相機 z 減 `agl_m`；`agl_m` 是 None 就不畫
- 畫框：四個角用這張影像 sim time 的姿態投影，有任何一個角的 `ahead <= 0` 就不畫。內框 1.0 m、外框 2.5 m
- 顏色：黃 `#ffd600`、綠 `#22c855`、紅 `#eb3030`；面板底色 `#456779`、白字
- 姿態紀錄清空（模擬重開）時呼叫 `state.reset()`，框也清掉
- 假 server 是 `build/pc-release/fake_server <設定檔> <暫存 log>`，stderr 併到 stdout；結束視窗時關掉它
- 飛行：`subprocess.Popen(["sim/fly.sh", *fly_arguments(...)], stdout=檔案, stderr=STDOUT, start_new_session=True)`。輸出寫到暫存檔案，不能用 pipe；結束視窗時不停它，也不刪那個檔案
- 沒編 `fake_server` 或容器沒開時，印出要先做什麼

- [ ] **Step 2: 編譯目前的程式** — `cmake --build --preset pc-release`，預期成功（現在的執行檔是 12-20 編的）
- [ ] **Step 3: 接模擬走一次**（先問使用者能不能用開著的 `rescue-px4`，不行就請使用者關掉再自己開）

`sim/start.sh tainan_quake_yule` → `dev_board` → `sim/fly.sh` 飛到開闊的街道上方 7.5 m → 開視窗 → S → G → C。預期：框蓋在推薦的地面上，飛過去時不跟著無人機跑；到了以後高度 4.2～5 m；C 有回答。截圖留著給 PR 用。

- [ ] **Step 4: 連續走完 3 次**，每次換一個起點
- [ ] **Step 5: 逐一試狀況提示**：關 `dev_board`、先開另一個假 server 占住 port、送出請求後馬上停 `dev_board`、飛行中關視窗（用 `docker logs` 和 PX4 的模式確認最後是懸停，不是返航）、關模擬再重開
- [ ] **Step 6: README 加用法**：先開什麼、按鍵、不能跟真的 server 同時跑、不會避障
- [ ] **Step 7: 全部測試** — `for t in sim/*_test.py; do python3 "$t" || break; done`，預期都是 `OK`
- [ ] **Step 8: 打勾 issue 的驗收條件並 Commit** — `feat(sim): demo 備案視窗（M7 01）`
