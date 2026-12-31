import unittest
from unittest.mock import Mock, patch

from src.whisper_key.main import close_whisper_engine


class ShutdownTests(unittest.TestCase):
    @patch('src.whisper_key.main.IS_WINDOWS', True)
    @patch('src.whisper_key.main.faulthandler')
    def test_windows_gpu_cleanup_is_bounded(self, watchdog):
        engine = Mock(device='cuda')
        engine.close.side_effect = RuntimeError('cleanup failed')
        with self.assertRaises(RuntimeError):
            close_whisper_engine(engine)
        watchdog.dump_traceback_later.assert_called_once_with(5, exit=True)
        watchdog.cancel_dump_traceback_later.assert_called_once_with()

    @patch('src.whisper_key.main.faulthandler')
    def test_other_devices_close_without_timeout(self, watchdog):
        for windows, device in [(True, 'cpu'), (False, 'cuda')]:
            with patch('src.whisper_key.main.IS_WINDOWS', windows):
                engine = Mock(device=device)
                close_whisper_engine(engine)
                engine.close.assert_called_once_with()
        watchdog.dump_traceback_later.assert_not_called()
