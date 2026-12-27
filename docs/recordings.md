# 場景錄檔清單

真的 PX4＋Gazebo 飛出來的錄檔（M3 06），給 M5 比對 PC 和 H1V1（[manual-tests.md](manual-tests.md) 5.6）和 M7 demo 備用。錄檔不在 git 裡，放在錄的那台電腦的 `~/rescue-recordings/`，沒有備份，不見了就照下面重錄。

每個場景一個資料夾：

| 檔案 | 內容 |
| ---- | ---- |
| `rec.bin` | 錄檔 |
| `dev_board.json` | 錄的時候的設定檔。**回放要用這一份**：門檻改了，結果就會跟當時不同，程式檢查不到 |
| `fake_server.log` | 錄的時候假 server 收到的內容，離線回放要跟它完全相同 |

## 有哪些

2026-12-27 錄的，程式是 `e799f10`，機型 `x500_rescue_grip` 掛箱子，沒有深度雜訊。每份約 28 秒、深度 10 FPS，都是相機離地 7.5 m 懸停按「推薦」，降到 4.5 m 懸停按「確認」。

| 資料夾 | 場景和位置（PX4 north、east） | 推薦 | 確認 | 大小（bytes） | `rec.bin` 的 sha256 |
| ------ | ----------------------------- | ---- | ---- | ------------- | ---------------------- |
| `flat` | 平地，(0, 0) | 找得到，正下方 | 合格 | 11,338,794 | `d660da383d476cc2c4b5498ba98c2cd711278a79fd7c84e1728ef831a9c41a20` |
| `rescue_lesson4` | 九宮格，車子旁邊 (−3, −4.25) | 找得到，機身後方 0.5 m | 不合格 `hole`（10 幀都是） | 11,462,456 | `80b18ccd5b9acc988864435c0bf6d80c0b45b5a1a3b7c1b612125590a24ac789` |
| `tainan_quake_yule` | 育樂街投放點 D14 (45, −43) | 找得到，正下方 | 合格 | 11,628,635 | `fc9f0c143677e24b4bd3aeb5b9b3a70b2e90f6cd2c02c106d66109bbcc86df06` |

檢查檔案有沒有壞：

```bash
sha256sum ~/rescue-recordings/*/rec.bin
```

## 回放

離線回放，把結果跟當時的 log 比，沒有輸出就是相同：

```bash
build/pc-release/dev_board ~/rescue-recordings/flat/dev_board.json --replay-offline ~/rescue-recordings/flat/rec.bin | diff - ~/rescue-recordings/flat/fake_server.log
```

走網路播（不用開 Gazebo，三個終端機，先開前兩個）：

```bash
build/pc-release/fake_server ~/rescue-recordings/flat/dev_board.json fake_server.log
```

```bash
build/pc-release/dev_board ~/rescue-recordings/flat/dev_board.json
```

```bash
build/pc-release/replay ~/rescue-recordings/flat/dev_board.json --play ~/rescue-recordings/flat/rec.bin
```

播的時候在假 server 打指令：一開始的 7.5 m 打 `suggest`；假 server 的 `last agl` 降到 4.5 左右、不再變了再打 `check`，要趕在播完之前。錄檔裡原本的請求不會送。

## 重錄

先編好 `pc-release` 和橋接程式、建好 `rescue-px4`（[README](../README.md)）。輸出資料夾不能已經存在，要重錄就先把舊的改名或刪掉。每份約 1～2 分鐘，最後會自己離線回放，跟 log 比：

```bash
sim/record_scene.sh flat 0 0 ~/rescue-recordings/flat
```

```bash
sim/record_scene.sh rescue_lesson4 -3 -4.25 ~/rescue-recordings/rescue_lesson4
```

育樂街最後的 30 是巡航高度，避開建築和電線：

```bash
sim/record_scene.sh tainan_quake_yule 45 -43 ~/rescue-recordings/tainan_quake_yule 30
```

重錄後數字會差一點（懸停的位置不會完全一樣），更新上面的表。
