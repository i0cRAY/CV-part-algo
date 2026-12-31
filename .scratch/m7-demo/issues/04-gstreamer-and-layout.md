# 04: 備案視窗試用 GStreamer，重排介面

Status: ready-for-agent
Closed: 2026-12-31
Category: enhancement

**為什麼：** 使用者想試用 GStreamer 傳畫面。另外視窗跟影像的比例不同時，上下（或左右）會有大片黑色。

**What to build:** `sim/operator_view.py --gstreamer` 用 H.264＋RTP 收畫面，框一樣對得準；不管視窗多高多寬都沒有黑色區域。

## 決定（2026-12-31）

- 原本的傳法（`docker exec` 的 stdout，沒壓縮）還是預設，`--gstreamer` 才用新的。兩種比較過再由使用者決定要不要換
- 只有影像走 GStreamer，姿態還是走原本的 stdout，所以還不能跨電腦
- sim time 放在 RTP 的時間欄位（90 kHz，1 ms = 90），不用另外的封包。PX4 自帶的 `GstCameraSystem`（port 5600）用的是電腦時間，不能拿來對框，所以另開一條
- 介面：影像保持 4:3 不裁切，剩下的空間放說明面板，視窗高就放下面、寬就放右邊；淺色底

## 驗收條件

- [x] 單元測試：RTP 時間換回 sim time（包含 32 位元繞回）、影像和面板的大小
- [x] 送出再收到的影像，時間跟送出的完全一樣
- [x] 接真的模擬：兩種傳法的張數、延遲、CPU，移動中框的位置
- [x] 高的、寬的視窗都沒有黑色區域
- [x] README 更新

## Comments

2026-12-31 在 `tainan_quake_yule` 比較兩種傳法（同一台電腦，同時收 25 秒）：

| | 沒壓縮（預設） | GStreamer |
| --- | --- | --- |
| 影像 | 388 張 | 388 張，sim time 全部相同 |
| 延遲 | 基準 | 晚 6 ms（中位），最多 33 ms |
| 容器裡傳送程式的 CPU | 約 1 秒 | 約 5 秒（約 0.2 核） |
| 畫質 | 原樣 | 有損，平均色差約 3.6／255 |

- 一開始晚 73 ms：沒給影格率時 x264enc 要等下一張才編碼，固定 15 fps 後正常
- `--gstreamer` 手動平移時，框在畫面移動 230 px，跟地面差 0 px（中位）、最多 1 px。同樣的量法把時間故意錯一張（67 ms）會差 5 px
- `--gstreamer` 走完 S → G → C → D；之後用預設的傳法重開視窗，C 正常，D 說明箱子已經不在
- 沒有重建 image 時，畫面中央會說要重建（從 `camera_stream.py` 的輸出確認，沒有看視窗）
- 順手修掉 01 延後的「相機程式的錯誤訊息沒有顯示」
- 沒有實測：跑超過 13 小時的 RTP 時間繞回（只有單元測試）、掉封包、跨電腦

### 2026-12-31：關閉

Merged in https://github.com/i0cRAY/CV-part-algo/pull/37.
