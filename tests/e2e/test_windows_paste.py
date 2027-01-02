import os
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch


@unittest.skipUnless(sys.platform == 'win32' and os.getenv('WK_TEST_PASTE') == '1',
                     'Set WK_TEST_PASTE=1 on an idle Windows desktop with a plain text clipboard')
class WindowsPasteTests(unittest.TestCase):
    def test_paste_and_clipboard_restoration(self):
        import pyperclip
        import win32clipboard
        import win32con
        import win32gui

        from src.whisper_key.main import ConfigManager, setup_clipboard_manager
        from src.whisper_key.platform import keyboard

        manager = setup_clipboard_manager(ConfigManager(use_user_settings=False).get_clipboard_config())
        text_formats = {win32con.CF_TEXT, win32con.CF_UNICODETEXT, win32con.CF_OEMTEXT, win32con.CF_LOCALE}
        win32clipboard.OpenClipboard()
        try:
            clipboard_format = 0
            while clipboard_format := win32clipboard.EnumClipboardFormats(clipboard_format):
                if clipboard_format not in text_formats:
                    self.skipTest('Clipboard contains more than plain text')
            original = ''
            if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                original = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()

        style = win32con.WS_OVERLAPPEDWINDOW | win32con.WS_VISIBLE | win32con.ES_MULTILINE
        window = win32gui.CreateWindow('EDIT', '', style, 100, 100, 340, 120, 0, 0, 0, None)
        self.addCleanup(win32gui.DestroyWindow, window)
        win32gui.SetFocus(window)
        send_hotkey = keyboard.send_hotkey

        def paste_into_test_window(*keys):
            self.assertEqual(win32gui.GetForegroundWindow(), window)
            send_hotkey(*keys)

        transcription = 'Whisper Key — café\r\n第二行'
        new_copy = 'Copied during paste'
        try:
            with patch.object(keyboard, 'send_hotkey', paste_into_test_window), ThreadPoolExecutor(1) as worker:
                for change_clipboard in (False, True):
                    with self.subTest(change_clipboard=change_clipboard):
                        win32gui.SetWindowText(window, '')
                        self.assertEqual(win32gui.GetForegroundWindow(), window)
                        delivery = worker.submit(manager.deliver_transcription, transcription)
                        copied = False
                        while not delivery.done():
                            win32gui.PumpWaitingMessages()
                            if change_clipboard and not copied and win32gui.GetWindowText(window) == transcription:
                                pyperclip.copy(new_copy)
                                copied = True
                            time.sleep(0.01)
                        self.assertTrue(delivery.result())
                        self.assertTrue(win32gui.GetWindowText(window) == transcription, 'Unexpected pasted text')
                        self.assertEqual(copied, change_clipboard)
                        expected = new_copy if change_clipboard else original
                        self.assertTrue(pyperclip.paste() == expected, 'Unexpected clipboard contents after paste')
        finally:
            if pyperclip.paste() in (transcription, new_copy):
                pyperclip.copy(original)
