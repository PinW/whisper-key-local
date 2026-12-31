import importlib.metadata
import subprocess
import sys
import sysconfig
import webbrowser

from .platform import app, gpu
from .terminal_ui import BOLD_GREEN, BOLD_RED, RESET, prompt_choice
from .utils import restart_or_exit

INSTALL_GPU = 1
USE_CPU = 2
NEVER_ASK = 3

_PY_TAG = f"cp{sys.version_info.major}{sys.version_info.minor}"

NVIDIA_PACKAGES = [
    "nvidia-cuda-runtime-cu12",
    "nvidia-cublas-cu12",
]

_ROCM_72_BASE = "https://repo.radeon.com/rocm/windows/rocm-rel-7.2"
_CT2_RDNA2_BASE = "https://github.com/PinW/ctranslate2-rocm-wheels/releases/download"

ROCM_72_PACKAGES = [
    f"{_ROCM_72_BASE}/rocm_sdk_core-7.2.0.dev0-py3-none-win_amd64.whl",
    f"{_ROCM_72_BASE}/rocm_sdk_libraries_custom-7.2.0.dev0-py3-none-win_amd64.whl",
    f"{_ROCM_72_BASE}/rocm-7.2.0.dev0.tar.gz",
]

RDNA1_SETUP_URL = "https://github.com/PinW/ctranslate2-rocm-rdna1"

GPU_SIZES = {
    'nvidia': {'download': '560 MB', 'disk': '790 MB'},
    'amd_rdna2+': {'download': '1.2 GB', 'disk': '3.7 GB'},
}


def handle_gpu_failure(error, config_manager):
    import logging
    logging.getLogger(__name__).error(f"GPU model load failed: {error}")
    print(f"\n{BOLD_RED}GPU acceleration failed:{RESET} {error}\n")

    choice = prompt_choice(
        "GPU recovery",
        [
            ("Re-run GPU setup", "Reinstall GPU packages and restart"),
            ("Fall back to CPU", "Continue this session using CPU"),
        ],
    )

    if choice == INSTALL_GPU:
        config_manager.update_user_setting('onboarding', 'gpu', 'pending')
        restart_or_exit(
            f"\n{BOLD_GREEN}Restarting for GPU setup...{RESET}\n",
            f"\n{BOLD_GREEN}Please restart Whisper Key to re-run GPU setup.{RESET}\n",
        )

    print(f"\n{BOLD_GREEN}Falling back to CPU for this session.{RESET}\n")


def uses_amd_acceleration(onboarding, whisper_config):
    return (
        onboarding.get('gpu') == 'complete'
        and onboarding.get('gpu_class') == 'amd_rdna2+'
        and whisper_config['device'] == 'cuda'
    )


def restore_amd_wheel():
    if gpu.detect_ct2_variant() == 'rocm':
        return True

    print("Updating AMD GPU acceleration...")
    if not gpu.has_compatible_rocm_runtime():
        print("   Installing ROCm 7.2 (1.2 GB download)...")
        if not _pip_install(ROCM_72_PACKAGES):
            return False
    if not _install_rocm_wheel():
        return False
    importlib.invalidate_caches()
    if gpu.detect_ct2_variant() != 'rocm':
        print(f"{BOLD_RED}CTranslate2 still lacks ROCm support after installation.{RESET}")
        return False
    print(f"{BOLD_GREEN}AMD GPU acceleration updated.{RESET}")
    return True


def ensure_amd_acceleration(whisper_config):
    while not restore_amd_wheel():
        choice = prompt_choice(
            "AMD GPU update failed",
            [
                ("Retry installation", ""),
                ("Use CPU this session", "Keep your GPU settings for next launch"),
                ("Exit Whisper Key", ""),
            ],
        )
        if choice == USE_CPU:
            return {**whisper_config, 'device': 'cpu', 'compute_type': 'int8'}
        if choice != INSTALL_GPU:
            sys.exit(1)
    return whisper_config


def check_gpu(gpu_class, gpu_name, ct2_works, configured_device, config_manager):
    if not gpu_class:
        config_manager.update_user_setting('onboarding', 'gpu', 'no_gpu')
        return

    if ct2_works and configured_device == 'cuda':
        config_manager.update_user_setting('onboarding', 'gpu_class', gpu_class)
        config_manager.update_user_setting('onboarding', 'gpu', 'complete')
        return

    if ct2_works:
        _prompt_enable_manually_installed_gpu(gpu_class, gpu_name, config_manager)
        return

    if gpu_class == 'amd_rdna1':
        _prompt_rdna1(gpu_name, config_manager)
        return

    _prompt_and_install(gpu_class, gpu_name, config_manager)


RUNTIME_LABELS = {
    'nvidia': 'CUDA 12 libraries',
    'amd_rdna2+': 'ROCm 7.2',
}


def _prompt_enable_manually_installed_gpu(gpu_class, gpu_name, config_manager):
    choice = prompt_choice(
        "GPU acceleration available",
        [
            (
                "Enable GPU in config",
                "Use manually installed GPU setup"
            ),
            (
                "Skip for now",
                "Use CPU this session"
            ),
            (
                "Use CPU only",
                "Don't ask again"
            ),
        ],
        subtitle=f"Use {gpu_name} for fast transcription?",
    )

    print()

    if choice == INSTALL_GPU:
        config_manager.update_user_setting('whisper', 'device', 'cuda')
        config_manager.update_user_setting('whisper', 'compute_type', 'float16')
        config_manager.update_user_setting('onboarding', 'gpu_class', gpu_class)
        config_manager.update_user_setting('onboarding', 'gpu', 'complete')
        print(f"{BOLD_GREEN}GPU acceleration enabled.{RESET}\n")
    elif choice == NEVER_ASK:
        _ensure_cpu_config(config_manager)
        config_manager.update_user_setting('onboarding', 'gpu_class', gpu_class)
        config_manager.update_user_setting('onboarding', 'gpu', 'skipped')


def _prompt_and_install(gpu_class, gpu_name, config_manager):
    sizes = GPU_SIZES.get(gpu_class, {'download': '1 GB', 'disk': '1 GB'})
    runtime = RUNTIME_LABELS.get(gpu_class, 'GPU')

    choice = prompt_choice(
        "GPU acceleration available",
        [
            (
                f"Setup GPU, install {runtime}",
                f"{sizes['download']} download, {sizes['disk']} disk space"
            ),
            (
                "Skip for now",
                "Use CPU this session"
            ),
            (
                "Use CPU only",
                "Don't ask again"
            ),
        ],
        subtitle=f"Use {gpu_name} for fast transcription?",
    )

    print()

    if choice == INSTALL_GPU:
        _install_gpu_packages(gpu_class, gpu_name, config_manager)
    elif choice == NEVER_ASK:
        _ensure_cpu_config(config_manager)
        config_manager.update_user_setting('onboarding', 'gpu_class', gpu_class)
        config_manager.update_user_setting('onboarding', 'gpu', 'skipped')
    else:
        _ensure_cpu_config(config_manager)


def _ensure_cpu_config(config_manager):
    config_manager.update_user_setting('whisper', 'device', 'cpu')
    config_manager.update_user_setting('whisper', 'compute_type', 'int8')


def _install_gpu_packages(gpu_class, gpu_name, config_manager):
    runtime = RUNTIME_LABELS.get(gpu_class, 'GPU')
    print(f"{BOLD_GREEN}Installing {runtime} to enable GPU acceleration for {gpu_name}...{RESET}\n")

    success = True

    if gpu_class == 'nvidia':
        success = _pip_install(NVIDIA_PACKAGES)
    elif gpu_class == 'amd_rdna2+':
        success = _pip_install(ROCM_72_PACKAGES) and _install_rocm_wheel()

    if not success:
        print(f"\n{BOLD_RED}GPU setup failed. You'll be prompted again next launch.{RESET}\n")
        return

    config_manager.update_user_setting('whisper', 'device', 'cuda')
    config_manager.update_user_setting('whisper', 'compute_type', 'float16')

    restart_or_exit(
        f"\n{BOLD_GREEN}GPU acceleration installed. Restarting...{RESET}\n",
        f"\n{BOLD_GREEN}GPU acceleration installed. Please restart Whisper Key.{RESET}\n",
    )


def _prompt_rdna1(gpu_name, config_manager):
    choice = prompt_choice(
        "GPU acceleration available",
        [
            (
                "Open setup guide in browser",
                "RDNA 1 GPUs require manual setup"
            ),
            (
                "Skip for now",
                "Use CPU transcription for this session"
            ),
            (
                "Use CPU only",
                "Don't ask again"
            ),
        ],
        subtitle=f"Use {gpu_name} for fast transcription?",
    )

    print()

    if choice == INSTALL_GPU:
        webbrowser.open(RDNA1_SETUP_URL)
        print(f"   Setup guide: {RDNA1_SETUP_URL}")
        print()
        print("   Press any key to exit...", end="", flush=True)
        app.getch()
        sys.exit(0)
    elif choice == NEVER_ASK:
        _ensure_cpu_config(config_manager)
        config_manager.update_user_setting('onboarding', 'gpu_class', 'amd_rdna1')
        config_manager.update_user_setting('onboarding', 'gpu', 'skipped')
    else:
        _ensure_cpu_config(config_manager)


def _pip_install(packages):
    cmd = [sys.executable, "-m", "pip", "install", "--no-cache-dir"] + packages
    print("   Downloading runtime libraries... (this may take a few minutes)")
    result = subprocess.run(cmd)
    return result.returncode == 0


def _install_rocm_wheel():
    abi = _PY_TAG + ('t' if sysconfig.get_config_var('Py_GIL_DISABLED') else '')
    version = importlib.metadata.version('ctranslate2')
    url = f"{_CT2_RDNA2_BASE}/v{version}/ctranslate2-{version}-{_PY_TAG}-{abi}-win_amd64.whl"
    print("   Installing GPU-optimized CTranslate2...")
    result = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--force-reinstall", "--no-deps", url]
    )
    return result.returncode == 0
