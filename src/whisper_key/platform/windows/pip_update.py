import os
import subprocess
import sys
import time
from pathlib import Path


def start_update(version):
    launcher = Path(sys.argv[0]).with_suffix(".exe")
    if os.environ.get("PYAPP") or launcher.name.lower() not in {"wk.exe", "whisper-key.exe"}:
        return False
    if not launcher.is_file():
        return False

    subprocess.Popen(
        [sys.executable, "-P", __file__, str(launcher.resolve()), version],
        creationflags=subprocess.CREATE_NEW_CONSOLE,
    )
    return True


def wait_for_launchers(directory, timeout=30):
    deadline = time.monotonic() + timeout
    for name in ("whisper-key.exe", "wk.exe"):
        while True:
            try:
                with (directory / name).open("r+b"):
                    break
            except FileNotFoundError:
                break
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Cannot replace {name}. Close Whisper Key and try again.")
                time.sleep(0.1)


def install_and_restart(launcher, version):
    print(f"Waiting for Whisper Key to close before installing {version}...", flush=True)
    wait_for_launchers(launcher.parent)
    subprocess.run(
        [sys.executable, "-P", "-m", "pip", "install", "--upgrade", f"whisper-key-local=={version}"],
        check=True,
    )
    print(f"Whisper Key {version} installed. Restarting...", flush=True)
    subprocess.Popen([str(launcher)])


if __name__ == "__main__":
    try:
        install_and_restart(Path(sys.argv[1]), sys.argv[2])
    except (OSError, subprocess.CalledProcessError) as error:
        print(f"Update failed: {error}")
        input("Press Enter to close.")
        sys.exit(1)
