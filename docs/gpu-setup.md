# GPU Acceleration Setup

GPU acceleration lets you run bigger Whisper models with faster transcription. On CPU, `tiny` and `base` models work well. With a GPU, you can comfortably run `medium`, `large`, and `large-v3-turbo` for significantly better accuracy.

## Automatic Setup (Recommended)

On first launch, Whisper Key detects your GPU and offers to install the required runtime libraries automatically:

```
🖥️ System check...
   ✓ Detected NVIDIA GeForce RTX 4070
   ✓ CTranslate2 4.9.5 (CUDA)
   ✗ Cannot load cublas64_12.dll: [WinError 126] The specified module could not be found.
   ✗ Cannot load cublasLt64_12.dll: [WinError 126] The specified module could not be found.
   Check the CUDA 12 cuBLAS installation, even with a newer toolkit.

  ┌─────────────────────────────────────────────────────────┐
  │ GPU acceleration available                              │
  │ Use NVIDIA GeForce RTX 4070 for fast transcription?     │
  │                                                         │
  │ [1] Setup GPU, install CUDA 12 libraries                │
  │     560 MB download, 790 MB disk space                  │
  │                                                         │
  │ [2] Skip for now                                        │
  │     Use CPU transcription for this session              │
  │                                                         │
  │ [3] Use CPU only                                        │
  │     Don't ask again                                     │
  └─────────────────────────────────────────────────────────┘

  Press a number to choose:
```

## Manual Setup

If you prefer to install GPU dependencies yourself, have an [AMD RDNA 1 GPU](#amd--rdna-1-rocm-62), or need to troubleshoot, follow the instructions below.

To enable GPU mode, set these in your [user settings](../README.md#️-configuration):
```yaml
whisper:
  device: cuda
  compute_type: float16
```
Note: `cuda` applies to both [NVIDIA](#nvidia-cuda) and [AMD](#amd--rdna-2-rocm) GPUs.

## NVIDIA (CUDA)

**Requirements:** NVIDIA GPU with CUDA support (GTX 900 series or newer)

Whisper Key needs CUDA 12 cuBLAS even if CUDA 13 is installed. Keep your newer toolkit and install the CUDA 12 libraries alongside it. The [official CTranslate2 wheels](https://github.com/OpenNMT/CTranslate2/pull/2296) no longer require a separate cuDNN installation.

### Option A: pip packages (simplest)

Run this in the Python environment that runs Whisper Key. For the Windows executable, use automatic setup.

```
pip install nvidia-cuda-runtime-cu12 nvidia-cublas-cu12
```

### Option B: CUDA Toolkit installer

Install CUDA Toolkit 12 if you prefer a system-wide installation.
```
winget install Nvidia.CUDA --version 12.9
```
Or download from [nvidia.com/cuda-downloads](https://developer.nvidia.com/cuda-downloads)

Restart Whisper Key and transcribe a short recording. The CUDA version in `nvidia-smi` shows driver support. It cannot confirm that Whisper Key can load `cublas64_12.dll` and `cublasLt64_12.dll`.

## AMD — RDNA 2+ (ROCm)

**Requirements:** AMD GPU with RDNA 2 or newer (RX 6000, 7000, 9000 series)

Automatic setup installs ROCm 7.2 and the official CTranslate2 4.9.5 ROCm wheel for your Python version. A fresh setup downloads about 1.2 GB and uses 3.7 GB on disk. The [wheel mirror](https://github.com/PinW/ctranslate2-rocm-wheels/releases/tag/v4.9.5) serves individual files from the [upstream archive](https://github.com/OpenNMT/CTranslate2/releases/tag/v4.9.5).

**Upgrades** — If you already enabled AMD acceleration through setup, the built-in updater restores the matching ROCm wheel before restarting. Upgrades from 0.8.4 and manual pip updates do this during the next launch. No extra restart is needed.

The Python 3.13 wheel is about 22 MB. Whisper Key reuses a compatible ROCm runtime or installs ROCm 7.2 if needed. If installation fails, you can retry, use CPU for this session, or exit.

### Manual ROCm 7.2 installation

**Prerequisite:** [AMD Adrenalin 26.1.1](https://www.amd.com/en/resources/support-articles/release-notes/RN-RAD-WIN-26-1-1.html) graphics driver or newer

For pip:
```powershell
pip install --no-cache-dir `
    https://repo.radeon.com/rocm/windows/rocm-rel-7.2/rocm_sdk_core-7.2.0.dev0-py3-none-win_amd64.whl `
    https://repo.radeon.com/rocm/windows/rocm-rel-7.2/rocm_sdk_libraries_custom-7.2.0.dev0-py3-none-win_amd64.whl `
    https://repo.radeon.com/rocm/windows/rocm-rel-7.2/rocm-7.2.0.dev0.tar.gz
```

For pipx:
```powershell
pipx runpip whisper-key-local install --no-cache-dir `
    https://repo.radeon.com/rocm/windows/rocm-rel-7.2/rocm_sdk_core-7.2.0.dev0-py3-none-win_amd64.whl `
    https://repo.radeon.com/rocm/windows/rocm-rel-7.2/rocm_sdk_libraries_custom-7.2.0.dev0-py3-none-win_amd64.whl `
    https://repo.radeon.com/rocm/windows/rocm-rel-7.2/rocm-7.2.0.dev0.tar.gz
```

Then install the ROCm CTranslate2 wheel matching your Python version. The examples use standard Python 3.13.

### pip

1. Install the ROCm CTranslate2 wheel matching your Python version from [ctranslate2-rocm-wheels](https://github.com/PinW/ctranslate2-rocm-wheels/releases/tag/v4.9.5):
   ```
   pip install ctranslate2-4.9.5-cp313-cp313-win_amd64.whl --force-reinstall --no-deps
   ```
2. Set `device: cuda` and `compute_type: float16`
3. Restart Whisper Key

### pipx

1. Install the ROCm CTranslate2 wheel into the pipx venv from [ctranslate2-rocm-wheels](https://github.com/PinW/ctranslate2-rocm-wheels/releases/tag/v4.9.5):
   ```
   pipx runpip whisper-key-local install ctranslate2-4.9.5-cp313-cp313-win_amd64.whl --force-reinstall --no-deps
   ```
2. Set `device: cuda` and `compute_type: float16`
3. Restart Whisper Key

## AMD — RDNA 1 (ROCm 6.2)

**Requirements:** AMD GPU with RDNA 1 architecture (RX 5000 series)

> **Note:** The portable exe AMD variant ships with RDNA 2+ support. RDNA 1 users should install via pip or pipx.

1. Follow the instructions at **[ctranslate2-rocm-rdna1](https://github.com/PinW/ctranslate2-rocm-rdna1)** to install the custom wheel and prerequisites
   - For pip: `pip install <wheel> --force-reinstall --no-deps`
   - For pipx: `pipx runpip whisper-key-local install <wheel> --force-reinstall --no-deps`
2. Set `device: cuda` and `compute_type: float16`
3. Restart Whisper Key

## CPU (no setup needed)

CPU mode works out of the box with no extra dependencies.

- Use `compute_type: int8` for the best speed (default)
- `tiny` and `base` models transcribe quickly on most machines
- `small` is usable but slower — larger models will be very slow on CPU
