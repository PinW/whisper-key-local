import threading
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src.whisper_key.main import StateManager, setup_audio_recorder
from src.whisper_key.text_postprocessor import TextPostProcessor


class RecordingStopTests(unittest.TestCase):
    def setUp(self):
        devices = Mock(device_id=-1)
        devices.update.return_value = False
        vad = Mock(is_available=lambda: False)
        self.manager = StateManager(
            audio_recorder=None, whisper_engine=Mock(), clipboard_manager=Mock(),
            config_manager=Mock(), vad_manager=vad, text_postprocessor=TextPostProcessor(),
            audio_devices=devices, audio_feedback=Mock(),
        )
        self.manager.whisper_engine.transcribe_audio.return_value = 'hello'
        self.recorder = setup_audio_recorder(
            dict(channels=1, dtype='float32', max_duration=1), self.manager, vad, None, devices
        )
        self.recorder.device = 0
        self.manager.attach_components(self.recorder, None)
        self.stream = self.enterContext(patch('src.whisper_key.audio_recorder.sd.InputStream'))
        self.stream.side_effect = self.open_stream
        self.checking_duration = threading.Event()
        self.resume = threading.Event()
        self.addCleanup(self.resume.set)

    def open_stream(self, callback, **kwargs):
        callback(np.ones((1600, 1), dtype=np.float32), 1600, None, None)
        self.recorder.recording_start_time -= 1
        return self.stream.return_value

    def assert_single_delivery(self, auto_enter):
        self.recorder.recording_thread.join(timeout=3)
        self.assertFalse(self.recorder.recording_thread.is_alive())
        self.manager.whisper_engine.transcribe_audio.assert_called_once()
        self.manager.clipboard_manager.deliver_transcription.assert_called_once_with('hello', auto_enter)
        self.manager.audio_feedback.play_stop_sound.assert_called_once()
        self.assertEqual(self.manager.get_current_state(), 'idle')

    def test_manual_stop_while_recorder_checks_duration(self):
        check_duration = self.recorder._check_max_duration_exceeded
        wait_for_recording = self.recorder._wait_for_thread_finish

        def check_after_manual_stop():
            self.checking_duration.set()
            self.resume.wait(timeout=3)
            return check_duration()

        def finish_recording():
            self.resume.set()
            wait_for_recording()

        self.recorder._check_max_duration_exceeded = check_after_manual_stop
        self.recorder._wait_for_thread_finish = finish_recording
        self.manager.start_recording()
        self.assertTrue(self.checking_duration.wait(timeout=3))
        self.assertTrue(self.manager.stop_recording(use_auto_enter=True))
        self.assert_single_delivery(auto_enter=True)

    def test_timeout_wins_before_manual_stop(self):
        transcribing = threading.Event()

        def transcribe(audio):
            transcribing.set()
            self.resume.wait(timeout=3)
            return 'hello'

        self.manager.whisper_engine.transcribe_audio.side_effect = transcribe
        self.manager.start_recording()
        self.assertTrue(transcribing.wait(timeout=3))
        self.assertFalse(self.manager.stop_recording(use_auto_enter=True))
        self.resume.set()
        self.assert_single_delivery(auto_enter=False)
