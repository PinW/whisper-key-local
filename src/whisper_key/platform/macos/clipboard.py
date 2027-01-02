from AppKit import NSPasteboard


def change_count():
    return NSPasteboard.generalPasteboard().changeCount()
