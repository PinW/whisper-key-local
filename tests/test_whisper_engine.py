import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from huggingface_hub.errors import LocalEntryNotFoundError

from src.whisper_key.voice_activity_detection import VadManager
from src.whisper_key.whisper_engine import WhisperEngine


class WhisperEngineTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.snapshot = Path(directory.name)
        self.download = self.enterContext(patch(
            'faster_whisper.utils.download_model', return_value=directory.name
        ))
        self.transfer = self.enterContext(patch(
            'src.whisper_key.whisper_engine.download_whisper_model', return_value=directory.name
        ))
        self.model = self.enterContext(patch('faster_whisper.WhisperModel'))

    @patch('src.whisper_key.voice_activity_detection.HAS_TEN_VAD', True)
    @patch('src.whisper_key.voice_activity_detection.TenVad')
    def test_silence_precheck_is_independent_of_realtime_detection(self, detector):
        detector.return_value.process.return_value = (0.0, False)
        silence = np.zeros(16000, dtype=np.float32)
        transcribe = self.model.return_value.transcribe
        transcribe.return_value = ([], Mock(language='en', language_probability=1.0))
        for precheck in (False, True):
            for realtime in (False, True):
                with self.subTest(precheck=precheck, realtime=realtime):
                    transcribe.reset_mock()
                    detector.return_value.process.reset_mock()
                    vad = VadManager(vad_precheck_enabled=precheck, vad_realtime_enabled=realtime)
                    engine = WhisperEngine(model_key=str(self.snapshot), vad_manager=vad)
                    self.assertEqual(vad.create_continuous_detector() is not None, realtime)
                    engine.transcribe_audio(silence)
                    self.assertEqual(detector.return_value.process.called, precheck)
                    self.assertEqual(transcribe.call_count, 0 if precheck else 1)

    def test_cached_startup_and_switch_use_local_paths(self):
        for filename in ('model.bin', 'config.json', 'tokenizer.json', 'vocabulary.txt'):
            (self.snapshot / filename).touch()
        engine = WhisperEngine()
        self.download.assert_called_once_with('tiny', local_files_only=True)
        self.model.assert_called_once_with(str(self.snapshot), device='cpu', compute_type='int8')

        (self.snapshot / 'vocabulary.txt').rename(self.snapshot / 'vocabulary.json')
        ready = threading.Event()
        engine.change_model('large', on_complete=lambda error: ready.set() if error is None else None)
        self.assertTrue(ready.wait(2))
        self.download.assert_called_with('large', local_files_only=True)
        self.transfer.assert_not_called()
        self.assertEqual(self.model.call_count, 2)
        self.model.assert_called_with(str(self.snapshot), device='cpu', compute_type='int8')

    def test_missing_cache_uses_configured_repository(self):
        self.download.side_effect = LocalEntryNotFoundError('missing')
        registry = Mock()
        registry.get_source.return_value = 'owner/model'
        WhisperEngine(model_registry=registry)
        self.transfer.assert_called_once_with('owner/model')
        self.model.assert_called_once_with(str(self.snapshot), device='cpu', compute_type='int8')

    def test_partial_snapshot_falls_back_to_normal_download(self):
        (self.snapshot / 'model.bin').touch()
        WhisperEngine()
        self.transfer.assert_called_once_with('tiny')
        self.model.assert_called_once_with(str(self.snapshot), device='cpu', compute_type='int8')

    def test_local_directory_skips_hub_lookup(self):
        WhisperEngine(model_key=str(self.snapshot))
        self.download.assert_not_called()
        self.model.assert_called_once_with(str(self.snapshot), device='cpu', compute_type='int8')

    def test_close_releases_model_and_blocks_new_loads(self):
        engine = WhisperEngine(model_key=str(self.snapshot))
        engine.close()
        engine.change_model('large')
        self.assertIsNone(engine.model)
        self.assertFalse(engine.is_loading())
        self.download.assert_not_called()

    def test_switch_finishing_after_close_cannot_restore_model(self):
        engine = WhisperEngine(model_key=str(self.snapshot))
        loading = threading.Event()
        finish = threading.Event()

        def load_model(*args, **kwargs):
            loading.set()
            finish.wait(3)
            return Mock()

        self.model.side_effect = load_model
        engine.change_model('large')
        try:
            self.assertTrue(loading.wait(2))
            loader = engine._loading_thread
            engine.close()
        finally:
            finish.set()
        loader.join(2)
        self.assertFalse(loader.is_alive())
        self.assertIsNone(engine.model)
        self.assertEqual(engine.model_key, str(self.snapshot))


    def test_download_state_clears_before_model_load_or_on_failure(self):
        engine = WhisperEngine(model_key=str(self.snapshot))
        events = []
        self.model.side_effect = lambda *args, **kwargs: events.append('load')
        engine._create_model('small', events.append)
        self.assertEqual(events, [True, False, 'load'])
        events.clear()
        self.transfer.side_effect = OSError('offline')
        with self.assertRaises(OSError):
            engine._create_model('small', events.append)
        self.assertEqual(events, [True, False])
