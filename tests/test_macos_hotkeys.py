import sys
import unittest
from unittest.mock import Mock, patch

from src.whisper_key import hotkey_listener


class MacHotkeyTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(sys.modules, {'AppKit': Mock(), 'fcntl': Mock()}):
            from src.whisper_key.platform.macos import hotkeys

        self.hotkeys = hotkeys
        self.enterContext(patch.object(hotkey_listener, 'hotkeys', hotkeys))
        self.enterContext(patch.object(hotkeys, 'NSEvent'))
        self.enterContext(patch.object(hotkeys, 'threading', Mock()))
        hotkeys.threading.Thread.side_effect = lambda target, daemon: Mock(start=target)

    def modifiers(self, flags):
        self.hotkeys._handle_event(Mock(type=lambda: 12, modifierFlags=lambda: flags))

    def test_toggle_requires_fresh_fn_press_to_stop(self):
        fn = self.hotkeys.MODIFIER_FLAGS['fn']
        for key in ('ctrl', 'command'):
            modifier = self.hotkeys.MODIFIER_FLAGS[key]
            for first in (fn, modifier):
                for remaining in (fn, modifier):
                    with self.subTest(key=key, first=first, remaining=remaining):
                        state = Mock()
                        hotkey_listener.HotkeyListener(state, 'fn+ctrl', 'fn', command_hotkey='fn+command')
                        self.modifiers(first)
                        state.stop_recording.reset_mock()
                        self.modifiers(fn | modifier)
                        self.modifiers(remaining)
                        self.modifiers(0)
                        start = state.start_recording if key == 'ctrl' else state.start_command_recording
                        start.assert_called_once()
                        state.stop_recording.assert_not_called()
                        self.modifiers(fn)
                        state.stop_recording.assert_called_once()

    def test_push_to_talk_still_stops_on_release(self):
        state = Mock()
        hotkey_listener.HotkeyListener(state, 'fn+ctrl', 'fn', recording_mode='push_to_talk')
        fn = self.hotkeys.MODIFIER_FLAGS['fn']
        self.modifiers(fn | self.hotkeys.MODIFIER_FLAGS['ctrl'])
        self.modifiers(fn)
        self.modifiers(0)
        state.start_recording.assert_called_once()
        state.stop_recording.assert_called_once()
