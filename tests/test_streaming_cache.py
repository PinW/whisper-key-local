import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from huggingface_hub import constants, snapshot_download
from huggingface_hub.errors import LocalEntryNotFoundError

from src.whisper_key.model_registry import ModelRegistry


class StreamingCacheTests(unittest.TestCase):
    def setUp(self):
        self.cache = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(constants, 'HF_HUB_CACHE', str(self.cache)))
        self.enterContext(patch.object(constants, 'HF_HUB_OFFLINE', True))
        self.files = dict(encoder='encoder.onnx', decoder='decoder.onnx', joiner='joiner.onnx', tokens='tokens.txt')
        self.registry = ModelRegistry(streaming_models_config={
            'preview': {'source': 'owner/preview', 'files': self.files}
        })
        self.repo = self.cache / 'models--owner--preview'
        (self.repo / 'refs').mkdir(parents=True)
        (self.repo / 'refs' / 'main').write_text('b' * 40)

    def snapshot(self, revision):
        folder = self.repo / 'snapshots' / (revision * 40)
        folder.mkdir(parents=True)
        for filename in self.files.values():
            (folder / filename).touch()
        return folder

    def test_uses_cached_main_revision_without_download(self):
        self.snapshot('a')
        current = self.snapshot('b')
        with patch('builtins.print') as output:
            result = self.registry.get_streaming_model_path('preview')
        self.assertEqual(result, (str(current), self.files))
        self.assertEqual(Path(self.registry.get_hf_cache_path()), self.cache)
        output.assert_not_called()

    def test_incomplete_cache_uses_returned_download_path(self):
        current = self.snapshot('b')
        (current / 'tokens.txt').unlink()
        downloaded = self.snapshot('c')

        def resolve(**options):
            if options.get('local_files_only'):
                return snapshot_download(**options)
            return str(downloaded)

        with patch('src.whisper_key.model_registry.snapshot_download', side_effect=resolve) as download:
            result = self.registry.get_streaming_model_path('preview')
        self.assertEqual(download.call_count, 2)
        self.assertEqual(result, (str(downloaded), self.files))

    def test_empty_cache_downloads_configured_files(self):
        downloaded = self.snapshot('c')
        with patch('src.whisper_key.model_registry.snapshot_download',
                   side_effect=[LocalEntryNotFoundError('missing'), str(downloaded)]) as download:
            result = self.registry.get_streaming_model_path('preview')
        download.assert_called_with(repo_id='owner/preview', allow_patterns=list(self.files.values()))
        self.assertEqual(result, (str(downloaded), self.files))

    def test_offline_missing_files_do_not_load_stale_snapshot(self):
        self.snapshot('a')
        (self.snapshot('b') / 'joiner.onnx').unlink()
        self.assertIsNone(self.registry.get_streaming_model_path('preview'))
