import sys
import threading
import unittest
from unittest.mock import Mock, patch

from src.whisper_key import main
from src.whisper_key.main import close_whisper_engine


class ShutdownTests(unittest.TestCase):
    def test_tray_exit_runs_normal_cleanup(self):
        config = main.ConfigManager(use_user_settings=False)
        config.config['update']['check'] = 'disabled'
        self.enterContext(patch.object(main, 'ConfigManager', return_value=config))
        self.enterContext(patch.object(sys, 'argv', ['wk']))
        self.enterContext(patch.object(sys, 'stdout', Mock()))
        kill = self.enterContext(patch('os.kill'))
        for name in ('setup_signal_handlers', 'setup_logging', 'setup_exception_handler',
                     'guard_against_multiple_instances', 'warn_dependency_mismatches',
                     'setup_audio_feedback', 'setup_voice_commands', 'setup_clipboard_manager',
                     'setup_streaming', 'setup_vad', 'check_auto_paste_permission_for_startup'):
            self.enterContext(patch.object(main, name))
        self.enterContext(patch.object(main.app, 'setup'))
        self.enterContext(patch.object(main.console, 'setup'))
        self.enterContext(patch.object(main, 'run_gpu_onboarding', return_value=config.get_whisper_config()))
        devices = self.enterContext(patch.object(main, 'AudioDeviceManager')).return_value
        devices.source_mode = 'default_input'
        devices.default_sources.return_value = [('default_input', 'Default')]
        devices.available_hosts.return_value = []
        recorder = self.enterContext(patch.object(main, 'setup_audio_recorder')).return_value
        recorder.get_recording_status.return_value = True
        hotkeys = self.enterContext(patch.object(main, 'setup_hotkey_listener')).return_value
        engine = self.enterContext(patch.object(main, 'setup_whisper_engine')).return_value
        engine.model_key = 'tiny'
        title = self.enterContext(patch.object(main, 'setup_terminal_title')).return_value
        self.enterContext(patch.object(main.SystemTray, 'apply_console_settings'))
        icon = Mock()

        def exit_from_tray(tray):
            tray.icon = icon
            tray.is_running = True
            exit_item = next(item for item in tray._create_menu().items if item.text == 'Exit')
            worker = threading.Thread(target=exit_item, args=(icon,))
            worker.start()
            worker.join(2)

        self.enterContext(patch.object(main.SystemTray, 'start', autospec=True, side_effect=exit_from_tray))
        loop = self.enterContext(patch.object(main.app, 'run_event_loop'))
        main.main()
        self.assertTrue(loop.call_args.args[0].is_set())
        kill.assert_not_called()
        hotkeys.stop_listening.assert_called_once()
        devices.stop.assert_called_once()
        recorder.stop_recording.assert_called_once()
        icon.stop.assert_called_once()
        title.stop.assert_called_once()
        engine.close.assert_called_once()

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
