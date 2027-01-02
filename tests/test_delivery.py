import io
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from src.whisper_key.main import ConfigManager, setup_clipboard_manager
from src.whisper_key.platform import keyboard


@unittest.skipUnless(sys.platform == 'win32', 'Requires Windows keyboard injection')
class WindowsDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.output = self.enterContext(redirect_stdout(io.StringIO()))
        self.config = ConfigManager(use_user_settings=False).get_clipboard_config()
        self.config.update(paste_pre_paste_delay=0, paste_clipboard_restore_delay=0,
                           type_auto_enter_delay=0, type_auto_enter_delay_per_100_chars=0)
        self.send = self.enterContext(patch.object(keyboard.user32, 'SendInput'))
        self.clipboard = self.enterContext(patch('src.whisper_key.clipboard_manager.pyperclip'))
        self.clipboard.paste.return_value = 'original'
        self.sequence = self.enterContext(patch('win32clipboard.GetClipboardSequenceNumber', return_value=42))

    def deliver(self):
        manager = setup_clipboard_manager(self.config)
        self.output.seek(0)
        self.output.truncate()
        return manager.deliver_transcription('hello', use_auto_enter=True)

    def test_rejected_and_partial_input_never_sends_enter(self):
        for method in ('paste', 'type'):
            for sent in (0, 1):
                for fallback in (True, False):
                    with self.subTest(method=method, sent=sent, fallback=fallback):
                        self.send.reset_mock()
                        self.send.return_value = sent
                        self.clipboard.copy.reset_mock()
                        self.config.update(delivery_method=method, copy_on_failure=fallback)
                        self.assertFalse(self.deliver())
                        self.send.assert_called_once()
                        if fallback:
                            self.clipboard.copy.assert_called_once_with('hello')
                            self.assertEqual(self.output.getvalue(), '   ✗ Auto-paste failed. Copied to clipboard\n'
                                             '   [CTRL+V] to paste manually\n')
                        else:
                            if method == 'type':
                                self.clipboard.copy.assert_not_called()
                            else:
                                self.clipboard.copy.assert_called_with('original')
                            self.assertEqual(self.output.getvalue(), '   ✗ Auto-paste failed\n')

    def test_manual_paste_hint_uses_configured_hotkey(self):
        self.config.update(paste_hotkey='shift+insert')
        self.send.return_value = 0
        self.assertFalse(self.deliver())
        self.assertIn('   [SHIFT+INSERT] to paste manually\n', self.output.getvalue())

    def test_disabled_fallback_restores_text_even_when_preservation_is_off(self):
        self.config.update(copy_on_failure=False, paste_preserve_clipboard=False)
        self.send.return_value = 0
        self.assertFalse(self.deliver())
        self.clipboard.copy.assert_called_with('original')

    def test_failed_recovery_does_not_claim_clipboard_success(self):
        self.config.update(delivery_method='type')
        self.send.return_value = 0
        self.clipboard.copy.side_effect = OSError('busy')
        self.assertFalse(self.deliver())
        self.assertEqual(self.output.getvalue(), '   ✗ Auto-paste failed\n')

    def test_enter_failure_does_not_repeat_delivery(self):
        self.send.side_effect = [4, 0]
        self.assertFalse(self.deliver())
        self.assertEqual(self.send.call_count, 2)
        self.assertNotIn('Text submitted', self.output.getvalue())
        self.assertNotIn('paste manually', self.output.getvalue())

    def test_success_restores_clipboard_and_sends_enter(self):
        self.assertTrue(self.config['copy_on_failure'])
        self.send.side_effect = [4, 2]
        self.assertTrue(self.deliver())
        self.clipboard.copy.assert_called_with('original')
        self.assertIn('Text submitted', self.output.getvalue())

    def test_new_copy_during_restore_delay_is_kept_silently(self):
        self.sequence.side_effect = [42, 43]
        self.send.side_effect = [4, 2]
        self.assertTrue(self.deliver())
        self.clipboard.copy.assert_called_once_with('hello')
        self.assertNotIn('clipboard', self.output.getvalue())

    def test_failed_paste_does_not_overwrite_new_copy(self):
        self.config.update(copy_on_failure=False)
        self.sequence.side_effect = [42, 43]
        self.send.return_value = 0
        self.assertFalse(self.deliver())
        self.clipboard.copy.assert_called_once_with('hello')

    def test_unavailable_change_count_skips_restore(self):
        self.sequence.return_value = 0
        self.send.side_effect = [4, 2]
        self.assertTrue(self.deliver())
        self.clipboard.copy.assert_called_once_with('hello')

    def test_restore_error_is_reported_once(self):
        self.clipboard.copy.side_effect = [None, OSError('busy')]
        self.send.return_value = 4
        self.assertFalse(self.deliver())
        self.send.assert_called_once()
        self.assertEqual(self.output.getvalue().count('   ✗ Could not restore clipboard\n'), 1)
