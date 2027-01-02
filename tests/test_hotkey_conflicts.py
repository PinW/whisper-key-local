import io
import tempfile
import unittest
from contextlib import redirect_stdout
from itertools import combinations
from pathlib import Path
from unittest.mock import patch

from src.whisper_key import config_manager


class HotkeyConflictTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.settings = Path(directory) / 'user_settings.yaml'
        self.enterContext(patch.object(config_manager, 'get_user_app_data_path', return_value=directory))

    def load(self, settings):
        self.settings.write_text(settings, encoding='utf-8')
        with redirect_stdout(io.StringIO()) as output:
            keys = config_manager.ConfigManager().get_hotkey_config()
        self.assertEqual(self.settings.read_text(encoding='utf-8'), settings)
        return keys, output.getvalue()

    def test_all_active_pairs_are_reported_after_loading(self):
        actions = ['recording_hotkey', 'stop_key', 'auto_send_key', 'cancel_combination', 'command_hotkey']
        for first, second in combinations(actions, 2):
            with self.subTest(first=first, second=second):
                keys, output = self.load(f'hotkey:\n  {first}: f8\n  {second}: F8\n')
                self.assertEqual(output.count('   ✗ '), 1)
                self.assertLess(output.index('Loading configuration'), output.index('   ✗ '))
                self.assertIn('[F8]', output)
                if first == 'stop_key' and second == 'auto_send_key':
                    self.assertEqual(keys[second], '')
                elif first == 'recording_hotkey' and second == 'command_hotkey':
                    self.assertEqual(keys[second], '')
                elif (first, second) != ('recording_hotkey', 'stop_key'):
                    self.assertEqual((keys[first], keys[second]), ('f8', 'F8'))

    def test_platform_fallback_and_secondary_conflict(self):
        for macos, stop, record in [(False, 'ctrl', 'ctrl+win'), (True, 'fn', 'fn+ctrl')]:
            with self.subTest(macos=macos), patch.object(config_manager, 'IS_MACOS', macos):
                keys, output = self.load(f'hotkey:\n  recording_hotkey: f8\n  stop_key: f8\n  auto_send_key: {stop}\n')
                self.assertEqual(keys['stop_key'], stop)
                self.assertEqual(keys['auto_send_key'], '')
                self.assertIn(f'\n     Defaulting to [{stop.upper()}] to stop recording', output)
                keys, output = self.load(f'hotkey:\n  recording_hotkey: {stop}\n')
                self.assertEqual(keys['recording_hotkey'], record)
                self.assertEqual(keys['stop_key'], stop)
                self.assertIn(f'\n     Defaulting to [{record.upper()}] to start recording', output)

    def test_aliases_and_reordered_modifiers_match(self):
        keys, output = self.load('hotkey:\n  recording_hotkey: ctrl+shift\n  command_hotkey: Shift + Control\n')
        self.assertEqual(keys['command_hotkey'], '')
        self.assertIn('Command hotkey disabled', output)

    def test_stop_fallback_keeps_conflicting_auto_send_disabled(self):
        keys, output = self.load('hotkey:\n  recording_hotkey: f8\n  stop_key: f8\n  auto_send_key: f8\n')
        self.assertEqual(keys['auto_send_key'], '')
        self.assertIn('Auto-send disabled', output)

    def test_disabled_shortcuts_and_default_overlap_are_ignored(self):
        keys, output = self.load('voice_commands:\n  enabled: false\nhotkey:\n  auto_send_key: ""\n'
                                 '  cancel_combination: ""\n  command_hotkey: f8\n  recording_hotkey: f8\n')
        self.assertEqual(keys['command_hotkey'], 'f8')
        self.assertNotIn('✗', output)
        self.assertNotIn('✗', self.load('')[1])
