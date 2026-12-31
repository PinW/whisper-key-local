import io
import unittest
from unittest.mock import patch

from src.whisper_key.model_download import download_whisper_model


class ModelDownloadTests(unittest.TestCase):
    def test_single_byte_bar_and_summary(self):
        def download(repo_id, allow_patterns, tqdm_class):
            self.assertEqual(repo_id, 'Systran/faster-whisper-small')
            self.assertIn('model.bin', allow_patterns)
            self.assertIn('preprocessor_config.json', allow_patterns)
            bar = tqdm_class(total=0, unit='B', unit_scale=True)
            bar.total = 484000000
            bar.update(242000000)
            bar.refresh()
            with tqdm_class(total=5, desc='Fetching files') as files:
                files.update(1)
            bar.update(242000000)
            bar.set_description('Download complete')
            return 'snapshot'

        with patch('sys.stdout', new_callable=io.StringIO) as output, patch(
            'src.whisper_key.model_download.snapshot_download', side_effect=download
        ):
            self.assertEqual(download_whisper_model('small'), 'snapshot')
        text = output.getvalue()
        self.assertIn('50%', text)
        self.assertIn('242MB/484MB', text)
        self.assertIn('ETA', text)
        self.assertNotIn('Fetching files', text)
        self.assertEqual(text.count('Downloaded 484MB'), 1)

    def test_failure_closes_progress_without_success_message(self):
        def download(repo_id, allow_patterns, tqdm_class):
            self.assertEqual(repo_id, 'owner/model')
            self.bar = tqdm_class(total=500, unit='B')
            raise OSError('offline')

        with patch('sys.stdout', new_callable=io.StringIO) as output, patch(
            'src.whisper_key.model_download.snapshot_download', side_effect=download
        ):
            with self.assertRaises(OSError):
                download_whisper_model('owner/model')
        self.assertTrue(self.bar.disable)
        self.assertNotIn('Downloaded', output.getvalue())
