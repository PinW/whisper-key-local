import os
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path


def install_update(launcher, previous, version):
    print(f'Downloading and installing Whisper Key {version}...', flush=True)
    launcher.rename(previous)
    try:
        shutil.copyfile(previous, launcher)
        subprocess.run([
            sys.executable, '-P', '-m', 'pip', 'install', '--upgrade', f'whisper-key-local=={version}',
        ], check=True)
    except (OSError, subprocess.CalledProcessError):
        previous.replace(launcher)
        raise


def run_windows_launcher(launcher):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    signal.signal(signal.SIGINT, lambda *_: None)
    previous = launcher.with_suffix('.exe.whisper-key-previous')
    try:
        previous.unlink(missing_ok=True)
    except PermissionError:
        pass

    with tempfile.TemporaryDirectory() as directory:
        request = Path(directory) / 'update'
        environment = dict(os.environ, WK_UPDATE_REQUEST=str(request))
        command = [sys.executable, '-P', str(launcher), *sys.argv[1:]]
        while True:
            result = subprocess.run(command, env=environment)
            if result.returncode or not request.exists():
                return result.returncode

            version = request.read_text(encoding='utf-8')
            request.unlink()
            try:
                install_update(launcher, previous, version)
            except subprocess.CalledProcessError:
                print('   ✗ Update failed. Please try again later.')
                return 1
            except OSError as error:
                print(f'   ✗ Update failed: {error}')
                return 1
            print(f'   ✓ Whisper Key {version} installed. Restarting...', flush=True)


def main():
    request = None
    if sys.platform == 'win32' and not os.environ.get('PYAPP'):
        request = os.environ.pop('WK_UPDATE_REQUEST', None)
        if not request:
            return run_windows_launcher(Path(sys.argv[0]).with_suffix('.exe').resolve())

    from .main import main as run_app
    if request:
        from .platform.windows import pip_update
        pip_update.update_request = Path(request)
    return run_app()
