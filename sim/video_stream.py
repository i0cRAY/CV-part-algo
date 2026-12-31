"""用 GStreamer 傳彩色畫面：H.264＋RTP＋UDP（M7 04）。camera_stream.py --rtp 送，operator_view.py --gstreamer 收。

疊框要知道每一張影像是哪一刻拍的。一般的串流用電腦時間，這裡讓 RTP 的時間欄位直接是 sim time：90 kHz，1 ms 是 90，
從 0 開始（timestamp-offset=0）。32 位元大約 13 小時繞回一次，收到後用最近的姿態時間補回來。
"""
import socket
import struct
import threading

RTP_HEADER = struct.Struct(">BBHII")
RTP_VERSION = 2
TICKS_PER_MS = 90
WRAP_TICKS = 2 ** 32
NS_PER_MS = 1_000_000
PACKET_BYTES = 65536
RECEIVE_BUFFER_BYTES = 4 * 1024 * 1024  # 關鍵影格一次來很多封包，預設的緩衝可能裝不下
BITRATE_KBPS = 4000
FRAMES_PER_S = 15       # x500_rescue 的彩色相機。不給的話 x264enc 要等下一張才知道這張多長，會晚一張
KEYFRAME_FRAMES = 15    # 掉封包後最多壞這麼多張（1 秒）
STOP_CHECK_S = 0.2


def rtp_sim_ms(packet):
    """RTP 封包的 sim time（ms，還沒補繞回），不是 RTP 時回 None"""
    if len(packet) < RTP_HEADER.size or packet[0] >> 6 != RTP_VERSION:
        return None
    return RTP_HEADER.unpack_from(packet)[3] / TICKS_PER_MS


def full_sim_ms(sim_ms, near_ms):
    """補上繞回的圈數，取最接近 near_ms 的。near_ms 是最近的姿態時間，還沒有時（None）當作沒繞過"""
    if near_ms is None:
        return round(sim_ms)
    turns = round((near_ms - sim_ms) * TICKS_PER_MS / WRAP_TICKS)
    return round(sim_ms + max(0, turns) * WRAP_TICKS / TICKS_PER_MS)


def gstreamer():
    """用到才載入：只跑預設的傳法時不需要 GStreamer"""
    import gi
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst
    Gst.init(None)
    return Gst


class VideoSender:
    def __init__(self, host, port):
        self.gst = gstreamer()
        self.size = None
        # queue 滿了丟舊的，畫面才不會越來越慢。sync=false：不照時間排隊，收到就送
        self.pipeline = self.gst.parse_launch(
            "appsrc name=source is-live=true format=time max-buffers=2 leaky-type=downstream ! videoconvert "
            f"! video/x-raw,format=I420 ! x264enc tune=zerolatency speed-preset=veryfast bitrate={BITRATE_KBPS} "
            f"key-int-max={KEYFRAME_FRAMES} ! rtph264pay timestamp-offset=0 config-interval=-1 mtu=1400 "
            f"! udpsink host={host} port={port} sync=false async=false")
        self.source = self.pipeline.get_by_name("source")

    def send(self, sim_ms, width, height, data):
        if self.size is None:
            self.size = (width, height)
            self.source.set_property("caps", self.gst.Caps.from_string(
                f"video/x-raw,format=RGB,width={width},height={height},framerate={FRAMES_PER_S}/1"))
            self.pipeline.set_state(self.gst.State.PLAYING)
        picture = self.gst.Buffer.new_wrapped(data)
        picture.pts = sim_ms * NS_PER_MS
        self.source.emit("push-buffer", picture)

    def error(self):
        """pipeline 壞掉的原因，沒有就回 None"""
        message = self.pipeline.get_bus().pop_filtered(self.gst.MessageType.ERROR)
        return None if message is None else message.parse_error()[0].message

    def close(self):
        self.pipeline.set_state(self.gst.State.NULL)


class VideoReceiver:
    """收到一張就在背景執行緒呼叫 on_picture((sim_ms, 寬, 高, RGB))，sim_ms 還沒補繞回。port 是系統給的空 port。

    自己讀 socket 而不用 udpsrc：udpsrc 會把封包的時間換成收到的時間，RTP 裡的 sim time 就不見了。
    """

    def __init__(self, on_picture):
        self.gst = gstreamer()
        self.on_picture = on_picture
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, RECEIVE_BUFFER_BYTES)
        self.socket.bind(("127.0.0.1", 0))
        self.socket.settimeout(STOP_CHECK_S)
        self.port = self.socket.getsockname()[1]
        # max-threads=1：多執行緒解碼會多壓好幾張在裡面
        self.pipeline = self.gst.parse_launch(
            "appsrc name=source is-live=true format=time "
            "caps=application/x-rtp,media=video,clock-rate=90000,encoding-name=H264,payload=96 "
            "! rtph264depay ! h264parse ! avdec_h264 max-threads=1 output-corrupt=false ! videoconvert "
            "! video/x-raw,format=RGB ! appsink name=sink emit-signals=true sync=false max-buffers=2 drop=true")
        self.source = self.pipeline.get_by_name("source")
        self.pipeline.get_by_name("sink").connect("new-sample", self.on_sample)
        self.pipeline.set_state(self.gst.State.PLAYING)
        self.closed = False
        self.thread = threading.Thread(target=self.read, daemon=True)
        self.thread.start()

    def read(self):
        while not self.closed:
            try:
                packet = self.socket.recv(PACKET_BYTES)
            except socket.timeout:
                continue
            sim_ms = rtp_sim_ms(packet)
            if sim_ms is not None:
                data = self.gst.Buffer.new_wrapped(packet)
                data.pts = round(sim_ms * NS_PER_MS)
                self.source.emit("push-buffer", data)

    def on_sample(self, sink):
        sample = sink.emit("pull-sample")
        picture, layout = sample.get_buffer(), sample.get_caps().get_structure(0)
        self.on_picture((picture.pts / NS_PER_MS, layout.get_value("width"), layout.get_value("height"),
                         picture.extract_dup(0, picture.get_size())))
        return self.gst.FlowReturn.OK

    def close(self):
        self.closed = True
        self.thread.join()
        self.pipeline.set_state(self.gst.State.NULL)
        self.socket.close()
