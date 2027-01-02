import threading
import unittest
from unittest.mock import Mock, patch

import numpy as np
import soxr

from src.whisper_key.main import AudioRecorder


class RecordingChannelTests(unittest.TestCase):
    def test_capture_feeds_mono_to_speech_detection_preview_and_transcription(self):
        for rate in (16000, 48000):
            for channels in (1, 2):
                with self.subTest(rate=rate, channels=channels):
                    self.check_capture(rate, channels)

    def check_capture(self, rate, channels):
        frames = 256 * rate // 16000
        left = np.linspace(-0.5, 0.5, frames, dtype=np.float32)
        right = np.full(frames, 0.25, dtype=np.float32)
        block = np.column_stack((left, right))[:, :channels]
        mono = left if channels == 1 else (left + right) / 2
        expected = soxr.resample(mono, rate, 16000) if rate != 16000 else mono
        recorder = AudioRecorder(on_vad_event=Mock(), channels=channels, vad_manager=Mock(),
                                 streaming_manager=Mock())
        recorder.device = 0
        if rate != 16000:
            recorder.device_hostapi = 'Windows WASAPI'
            recorder.device_native_rate = rate

        captured = threading.Event()

        def open_stream(callback, **kwargs):
            callback(block, frames, None, None)
            captured.set()
            return stream.return_value

        with patch('src.whisper_key.audio_recorder.sd.InputStream', side_effect=open_stream) as stream:
            self.assertTrue(recorder.start_recording())
            try:
                self.assertTrue(captured.wait(timeout=2))
            finally:
                recorded = recorder.stop_recording()
            options = stream.call_args.kwargs
            self.assertEqual(options['channels'], channels)
            self.assertEqual(options['blocksize'], frames)

        preview = recorder.continuous_streaming.process_chunk.call_args.args[0]
        detected = recorder.continuous_vad.process_chunk.call_args.args[0]
        np.testing.assert_array_equal(preview, mono[:, None])
        np.testing.assert_allclose(detected, expected[:, None])
        np.testing.assert_allclose(recorded.reshape(-1), expected)
        self.assertEqual(recorder.get_audio_duration(recorded), frames / rate)
