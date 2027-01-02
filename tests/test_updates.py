import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.whisper_key import main, update_checker


@unittest.skipUnless(update_checker.IS_WINDOWS, 'Requires Windows pip launchers')
class WindowsLauncherTests(unittest.TestCase):
    def test_pip_launchers_hand_off_update_before_exit(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict('os.environ', PYAPP=''))
        self.enterContext(patch('builtins.print'))
        install = self.enterContext(patch('subprocess.run'))
        for name in ('wk.exe', 'whisper-key.exe'):
            launcher = directory / name
            launcher.touch()
            with self.subTest(name=name), patch.object(sys, 'argv', [str(launcher)]), patch('subprocess.Popen') as start:
                with self.assertRaises(SystemExit) as exit_status:
                    update_checker.run_update('1.0.1', Mock())
                self.assertEqual(exit_status.exception.code, 0)
                start.assert_called_once()
                self.assertEqual(start.call_args.args[0][-2:], [str(launcher.resolve()), '1.0.1'])
                install.assert_not_called()


class UpdateTests(unittest.TestCase):
    def setUp(self):
        def replace(module, name, **kwargs):
            return self.enterContext(patch.object(module, name, **kwargs))

        self.arguments = ['whisper-key']
        replace(sys, 'argv', new=self.arguments)
        replace(sys, 'stdout', new=Mock())
        for name in ('setup_logging', 'setup_exception_handler', 'setup_signal_handlers',
                     'guard_against_multiple_instances', 'run_gpu_onboarding', 'ModelRegistry',
                     'setup_terminal_title', 'setup_vad'):
            replace(main, name)
        replace(main.app, 'setup')
        replace(main.console, 'setup')
        self.config = replace(main, 'ConfigManager').return_value
        self.settings = {'check': 'startup', 'mode': 'prompt'}
        self.config.get_update_config.return_value = self.settings
        self.version = replace(main, 'get_version', return_value='1.0.0')
        replace(update_checker, 'get_version', return_value='1.0.0')
        self.fetch = replace(main, 'fetch_latest_version', return_value='1.0.1')
        self.prompt = replace(update_checker, 'prompt_choice', return_value=update_checker.NOT_NOW)
        self.install = replace(update_checker.subprocess, 'run')
        if update_checker.IS_WINDOWS:
            from src.whisper_key.platform.windows import pip_update
            replace(pip_update, 'start_update', return_value=False)
        self.install.return_value.returncode = 0
        self.restart = replace(main, 'restart_after_update')
        self.load = replace(main, 'setup_whisper_engine')
        self.close = replace(main, 'close_whisper_engine')
        self.streaming = replace(main, 'setup_streaming').return_value
        self.streaming.initialize.side_effect = SystemExit

    def continue_startup(self):
        with self.assertRaises(SystemExit):
            main.main()
        self.streaming.initialize.assert_called_once()

    def test_disabled_skips_network_even_in_auto_mode(self):
        self.settings.update(check='disabled', mode='auto')
        self.continue_startup()
        self.fetch.assert_not_called()
        self.install.assert_not_called()

    def test_startup_installs_before_loading(self):
        self.prompt.return_value = update_checker.ALWAYS_UPDATE
        main.main()
        self.config.update_user_setting.assert_called_once_with('update', 'mode', 'auto')
        self.install.assert_called_once()
        self.restart.assert_called_once_with('1.0.1')
        self.load.assert_not_called()

    def test_parallel_lookup_prompts_on_main_thread_after_loading(self):
        self.settings['check'] = 'after_model'
        checking = threading.Event()
        loaded = threading.Event()
        events = []

        def fetch():
            checking.set()
            if loaded.wait(2):
                events.append('lookup finished')
            return '1.0.1'

        def load(*args):
            if checking.wait(2):
                events.append('loaded')
            loaded.set()
            return Mock()

        self.fetch.side_effect = fetch
        self.load.side_effect = load
        self.prompt.side_effect = lambda *args: events.append(threading.current_thread())
        self.continue_startup()
        self.assertEqual(events, ['loaded', 'lookup finished', threading.main_thread()])
        self.fetch.assert_called_once()
        self.install.assert_not_called()

    def test_parallel_auto_update_releases_model_before_restart(self):
        self.settings.update(check='after_model', mode='auto')
        events = []
        self.config.config = {'onboarding': {'gpu': 'complete', 'gpu_class': 'amd_rdna2+'}}
        self.config.get_whisper_config.return_value = {'device': 'cuda'}
        self.enterContext(patch.object(update_checker, 'restore_amd_wheel', side_effect=lambda: events.append('restore') or True))
        self.close.side_effect = lambda engine: events.append('close')
        self.restart.side_effect = lambda version: events.append('restart')
        main.main()
        self.assertEqual(events, ['restore', 'close', 'restart'])
        self.install.assert_called_once()
        self.prompt.assert_not_called()

    def test_failed_install_continues_startup(self):
        self.settings.update(check='after_model', mode='auto')
        self.install.return_value.returncode = 1
        self.continue_startup()
        self.install.assert_called_once()
        self.restart.assert_not_called()

    def test_failed_lookup_continues_startup(self):
        self.settings['check'] = 'after_model'
        self.fetch.return_value = None
        self.continue_startup()
        self.prompt.assert_not_called()
        self.install.assert_not_called()

    def test_preview_cannot_install_or_save_a_preference(self):
        self.version.return_value = '1.0.0-dev'
        self.arguments.append('--simulate-update')
        self.prompt.return_value = update_checker.ALWAYS_UPDATE
        self.continue_startup()
        self.assertEqual(self.prompt.call_args.args[0], 'Update available: 1.0.0 -> 1.0.1')
        self.fetch.assert_not_called()
        self.config.update_user_setting.assert_not_called()
        self.install.assert_not_called()
        self.restart.assert_not_called()
