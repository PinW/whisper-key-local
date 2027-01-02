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

    def key_event(self, event_type, key, flags=0, repeat=False):
        self.hotkeys._handle_event(Mock(type=lambda: event_type, keyCode=lambda: self.hotkeys.KEY_CODES[key],
                                        modifierFlags=lambda: flags, isARepeat=lambda: repeat))

    def test_push_to_talk_stops_once_on_first_required_key_release(self):
        cmd = self.hotkeys.MODIFIER_FLAGS['cmd']
        for modifier_first in (False, True):
            with self.subTest(modifier_first=modifier_first):
                state = Mock()
                hotkey_listener.HotkeyListener(state, 'cmd+r', 'fn', recording_mode='push_to_talk')
                self.modifiers(cmd)
                self.key_event(10, 'r', cmd)
                self.key_event(10, 'r', cmd, repeat=True)
                self.key_event(11, 'x', cmd)
                state.start_recording.assert_called_once()
                state.stop_recording.assert_not_called()
                if modifier_first:
                    self.modifiers(0)
                    state.stop_recording.assert_called_once()
                    self.key_event(10, 'r', cmd, repeat=True)
                    self.key_event(11, 'r')
                else:
                    self.key_event(11, 'r', cmd)
                    state.stop_recording.assert_called_once()
                    self.modifiers(0)
                state.start_recording.assert_called_once()
                state.stop_recording.assert_called_once()

    def test_regular_key_release_rearms_toggle_without_stopping(self):
        state = Mock()
        hotkey_listener.HotkeyListener(state, 'r', 'fn')
        monitor = self.hotkeys.NSEvent.addGlobalMonitorForEventsMatchingMask_handler_
        self.assertTrue(monitor.call_args.args[0] & (1 << 11))
        self.key_event(10, 'r')
        self.key_event(11, 'r')
        state.stop_recording.assert_not_called()
        self.modifiers(self.hotkeys.MODIFIER_FLAGS['fn'])
        state.stop_recording.assert_called_once()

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
