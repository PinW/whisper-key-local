import threading
import unittest
from unittest.mock import Mock, patch

from src.whisper_key.utils import setup_portaudio_path

setup_portaudio_path()

from src.whisper_key.state_manager import StateManager
from src.whisper_key.system_tray import SystemTray
from src.whisper_key.whisper_engine import WhisperEngine


class ModelSelectionTests(unittest.TestCase):
    def setUp(self):
        self.create_model = self.enterContext(patch.object(WhisperEngine, '_create_model'))
        self.engine = WhisperEngine(model_key='tiny')
        self.config = Mock()
        self.recorder = Mock()
        self.recorder.get_recording_status.return_value = False
        self.tray = SystemTray.__new__(SystemTray)
        self.tray.config_manager = self.config
        self.tray.logger = Mock()
        self.tray.is_running = False
        self.manager = StateManager(
            audio_recorder=self.recorder, whisper_engine=self.engine,
            config_manager=self.config, clipboard_manager=Mock(), vad_manager=Mock(),
            text_postprocessor=Mock(), audio_devices=Mock(), system_tray=self.tray,
        )
        self.tray.state_manager = self.manager
        self.loading = threading.Event()
        self.finish = threading.Event()
        self.addCleanup(self.finish.set)

    def switch(self, error=None, queued=False):
        def load(key, progress):
            self.loading.set()
            self.finish.wait(3)
            if error:
                raise error
            return Mock()

        self.create_model.side_effect = load
        self.manager.is_processing = queued
        self.tray._select_model('large')
        if queued:
            self.config.update_user_setting.assert_not_called()
            self.assertFalse(self.loading.is_set())
            self.manager._transcription_pipeline(None)
        self.assertTrue(self.loading.wait(2))
        loader = self.engine._loading_thread
        self.assertEqual(self.manager.get_application_state()['model'], 'tiny')
        self.config.update_user_setting.assert_not_called()
        self.finish.set()
        loader.join(2)
        self.assertFalse(loader.is_alive())
        self.assertFalse(self.manager.is_model_loading)

    def test_success_saves_once_after_loading(self):
        self.switch()
        self.assertEqual(self.engine.model_key, 'large')
        self.config.update_user_setting.assert_called_once_with('whisper', 'model', 'large')

    def test_failed_switch_preserves_model_and_settings(self):
        original = self.engine.model
        self.switch(error=RuntimeError('GPU not ready'))
        self.assertIs(self.engine.model, original)
        self.assertEqual(self.engine.model_key, 'tiny')
        self.config.update_user_setting.assert_not_called()

    def test_queued_switch_waits_for_success(self):
        self.switch(queued=True)
        self.config.update_user_setting.assert_called_once_with('whisper', 'model', 'large')

    def test_queued_failure_never_saves(self):
        self.switch(error=OSError('Download failed'), queued=True)
        self.config.update_user_setting.assert_not_called()

    def test_save_error_keeps_loaded_model_active(self):
        self.config.update_user_setting.side_effect = OSError('Disk full')
        self.switch()
        self.assertEqual(self.manager.get_application_state()['model'], 'large')
