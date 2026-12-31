#!/usr/bin/env python3
"""video_stream.py 的測試，不用開模擬：python3 sim/video_stream_test.py（M7 04）"""
import statistics
import struct
import threading
import time
import unittest

from video_stream import full_sim_ms, rtp_sim_ms

WIDTH, HEIGHT = 640, 480
PERIOD_S = 0.067


class RtpTime(unittest.TestCase):
    def packet(self, ticks):  # RFC 3550：版本、類型、序號、時間、SSRC
        return struct.pack(">BBHII", 0x80, 96, 1, ticks, 7) + b"payload"

    def test_ninety_ticks_per_millisecond(self):
        self.assertEqual(rtp_sim_ms(self.packet(36_500 * 90)), 36_500)

    def test_not_rtp(self):
        self.assertIsNone(rtp_sim_ms(b"\x80\x60"))
        self.assertIsNone(rtp_sim_ms(b"\x00" * 20))

    def test_wraps_after_thirteen_hours(self):  # 2^32 / 90 = 47,721,858.8 ms，不是整數，繞回後還是要換得準
        for sim_ms in (47_721_858, 47_721_859, 50_000_000, 100_000_007):
            wrapped = rtp_sim_ms(self.packet(sim_ms * 90 % 2 ** 32))
            self.assertEqual(full_sim_ms(wrapped, sim_ms + 30), sim_ms)
            self.assertEqual(full_sim_ms(wrapped, sim_ms - 30), sim_ms)

    def test_without_wrap(self):
        self.assertEqual(full_sim_ms(36_500, 36_480), 36_500)
        self.assertEqual(full_sim_ms(36_500, None), 36_500)


class SendAndReceive(unittest.TestCase):
    def test_time_and_picture_survive(self):
        try:
            from video_stream import VideoReceiver, VideoSender
            sender_class = VideoSender
        except (ImportError, ValueError) as error:
            self.skipTest(f"沒有 GStreamer：{error}")
        pictures, enough = [], threading.Event()
        sent_at_s, received_at_s = {}, {}

        def on_picture(picture):
            received_at_s[round(picture[0])] = time.monotonic()
            pictures.append(picture)
            if len(pictures) >= 10:
                enough.set()

        receiver = VideoReceiver(on_picture)
        sender = sender_class("127.0.0.1", receiver.port)
        sent = {}
        pause = threading.Event()
        for i in range(24):
            sim_ms = 5_000 + i * 67
            sent[sim_ms] = 20 + i * 9  # 每一張的亮度不同，看得出時間有沒有配錯張
            sent_at_s[sim_ms] = time.monotonic()
            sender.send(sim_ms, WIDTH, HEIGHT, bytes([sent[sim_ms]]) * (WIDTH * HEIGHT * 3))
            pause.wait(PERIOD_S)
        self.assertTrue(enough.wait(3), f"只收到 {len(pictures)} 張")
        sender.close()
        receiver.close()
        for sim_ms, width, height, data in pictures:
            self.assertEqual((width, height, len(data)), (WIDTH, HEIGHT, WIDTH * HEIGHT * 3))
            self.assertLess(abs(data[len(data) // 2] - sent[round(sim_ms)]), 4.5)  # 壓縮會差一點，相鄰兩張差 9

        # 編碼或解碼多壓一張的話，至少會晚一張的間隔
        self.assertLess(statistics.median(at - sent_at_s[ms] for ms, at in received_at_s.items()), PERIOD_S / 2)


if __name__ == "__main__":
    unittest.main()
