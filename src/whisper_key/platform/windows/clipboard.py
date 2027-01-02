import win32clipboard


def change_count():
    return win32clipboard.GetClipboardSequenceNumber() or None
