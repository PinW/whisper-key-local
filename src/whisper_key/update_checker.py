import json
import subprocess
import sys
import urllib.request
import urllib.error

from .platform import IS_WINDOWS
from .onboarding import restore_amd_wheel, uses_amd_acceleration
from .terminal_ui import BOLD_GREEN, BOLD_RED, RESET, prompt_choice
from .utils import get_version, restart_or_exit

PYPI_URL = "https://pypi.org/pypi/whisper-key-local/json"
PYPI_TIMEOUT = 3

UPDATE_NOW = 1
ALWAYS_UPDATE = 2
NOT_NOW = 3


def fetch_latest_version():
    try:
        req = urllib.request.Request(PYPI_URL)
        with urllib.request.urlopen(req, timeout=PYPI_TIMEOUT) as response:
            data = json.loads(response.read())
            return data["info"]["version"]
    except Exception:
        return None


def is_newer(latest, current):
    try:
        from packaging.version import Version
        return Version(latest) > Version(current)
    except Exception:
        return False


def prompt_for_update(version, latest):
    return prompt_choice(f"Update available: {version} -> {latest}", [
        ("Update now", "Downloads and installs the update"),
        ("Always keep up-to-date", "Update now and auto-install future updates"),
        ("Not now", "Skip for this session"),
    ])


def preview_update(version):
    current = version.removesuffix('-dev')
    prefix, patch_number = current.rsplit('.', 1)
    print("Update preview only. No installation or settings changes.")
    prompt_for_update(current, f"{prefix}.{int(patch_number) + 1}")


def install_available_update(config_manager, latest, test_mode=False) -> bool:
    version = get_version()
    is_dev = version.endswith("-dev") or test_mode

    compare_version = version.replace("-dev", "") if version.endswith("-dev") else version
    if not latest or not is_newer(latest, compare_version):
        return False

    if is_dev:
        print(f"   ** Update available: {version} -> {latest} (git pull to update)")
        return False

    update_config = config_manager.get_update_config()

    if update_config.get('mode') == 'auto':
        return run_update(latest, config_manager)

    choice = prompt_for_update(version, latest)
    if choice == ALWAYS_UPDATE:
        config_manager.update_user_setting('update', 'mode', 'auto')
    if choice in (UPDATE_NOW, ALWAYS_UPDATE):
        return run_update(latest, config_manager)
    print()
    return False


def run_update(version, config_manager) -> bool:
    if IS_WINDOWS:
        from .platform.windows.pip_update import start_update
        if start_update(version):
            print("Finishing the update in a new window...")
            sys.exit(0)

    update_amd = uses_amd_acceleration(
        config_manager.config.get('onboarding', {}), config_manager.get_whisper_config()
    )
    print(f"\n{BOLD_GREEN}Whisper Key {version} available. Downloading and installing update...{RESET}\n")
    result = subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", "whisper-key-local"])
    if result.returncode != 0:
        print(f"\n{BOLD_RED}Update failed. Please try again later.{RESET}\n")
        return False
    if update_amd and not restore_amd_wheel():
        print(f"{BOLD_RED}AMD GPU update failed. Whisper Key will retry on launch.{RESET}")
    return True


def restart_after_update(version):
    restart_or_exit(
        f"\n{BOLD_GREEN}Whisper Key {version} installed. Restarting...{RESET}\n",
        f"\n{BOLD_GREEN}Whisper Key {version} installed. Please relaunch the app.{RESET}\n",
    )
