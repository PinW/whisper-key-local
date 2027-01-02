import platform as _platform

PLATFORM = 'macos' if _platform.system() == 'Darwin' else 'windows'
IS_MACOS = PLATFORM == 'macos'
IS_WINDOWS = PLATFORM == 'windows'

if IS_MACOS:
    from .macos import instance_lock, keyboard, clipboard, hotkeys, paths, app, permissions, icons, gpu, console, audio_devices
else:
    from .windows import instance_lock, keyboard, clipboard, hotkeys, paths, app, permissions, icons, gpu, console, audio_devices
