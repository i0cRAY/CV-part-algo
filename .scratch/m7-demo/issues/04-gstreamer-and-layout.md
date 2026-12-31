# 04: 備案視窗試用 GStreamer，重排介面

Status: ready-for-agent
Category: enhancement

**為什麼：** 使用者想試用 GStreamer 傳畫面。另外視窗跟影像的比例不同時，上下（或左右）會有大片黑色。

**What to build:** `sim/operator_view.py --gstreamer` 用 H.264＋RTP 收畫面，框一樣對得準；不管視窗多高多寬都沒有黑色區域。

## 決定（2026-12-31）

- 原本的傳法（`docker exec` 的 stdout，沒壓縮）還是預設，`--gstreamer` 才用新的。兩種比較過再由使用者決定要不要換
- 只有影像走 GStreamer，姿態還是走原本的 stdout，所以還不能跨電腦
- sim time 放在 RTP 的時間欄位（90 kHz，1 ms = 90），不用另外的封包。PX4 自帶的 `GstCameraSystem`（port 5600）用的是電腦時間，不能拿來對框，所以另開一條
- 介面：影像保持 4:3 不裁切，剩下的空間放說明面板，視窗高就放下面、寬就放右邊；淺色底

## 驗收條件

- [ ] 單元測試：RTP 時間換回 sim time（包含 32 位元繞回）、影像和面板的大小
- [ ] 送出再收到的影像，時間跟送出的完全一樣
- [ ] 接真的模擬：兩種傳法的張數、延遲、CPU，移動中框的位置
- [ ] 高的、寬的視窗都沒有黑色區域
- [ ] README 更新
