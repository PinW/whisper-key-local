# Testing Whisper Key on Windows with NVIDIA GPUs

Our local Windows machine has an AMD RX 9070 XT. It can test ROCm, but NVIDIA onboarding needs a real CUDA inference run. The main risk is that a preinstalled CUDA Toolkit could hide missing pip dependencies or DLL search path problems.

## Options

Start with **AirGPU** for occasional interactive testing. Check the Singapore rate and GPU availability before buying the minimum $10 credit. Confirm CUDA works and inspect the image for preinstalled libraries before treating it as a clean environment.

Prices below are in USD as of 2026-12-31. We haven't tested these services.

| Option | Best use | Cost and constraints |
|---|---|---|
| [AirGPU](https://airgpu.com/pricing/) | Interactive installer and desktop checks | Tesla T4 with 16 GB VRAM from $1.75/hour on demand. [Singapore](https://help.airgpu.com/guides/gpus-regions-and-availability) costs more. [Windows Server 2025 with administrator access](https://help.airgpu.com/guides/technical-details). Storage costs $7/month per 100 GB, billed daily even while stopped. Delete the machine after testing to end storage charges. |
| [AWS EC2 G4dn](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/install-nvidia-driver.html) | Repeatable clean installs | Usage-based pricing. Start with Windows Server, install only the NVIDIA driver, then save a machine image to restore between tests. Budget for image storage. |
| [GitHub Actions Windows GPU runners](https://docs.github.com/en/actions/reference/runners/larger-runners) | Manually triggered regression tests with prerecorded audio | Tesla T4 at [$0.102/minute](https://docs.github.com/en/billing/reference/actions-runner-pricing), or $0.51 for five minutes. Requires a GitHub Team or Enterprise Cloud organization. Check what the runner image already includes. |
| Used GeForce RTX 2060 or 3060 | Frequent Windows 11 testing | One-time purchase if a compatible machine has enough space and power. Closest match to a consumer desktop. |

Windows Server with a datacenter GPU can exercise CUDA installation and transcription. Desktop audio, hotkeys and consumer driver behavior still warrant a Windows 11 check.

## Test plan

Run each scenario from a known baseline. Record the GPU, driver, installed toolkit and DLL locations. The CUDA version shown by `nvidia-smi` alone doesn't establish which toolkit is installed.

- **Driver only** — install the packaged app and let onboarding install its dependencies. Verify pip-installed cuBLAS works without a separate cuDNN installation or manual PATH edits.
- **CUDA 12 installed** — confirm detection and transcription with existing libraries.
- **CUDA 13 only** — confirm onboarding supplies or requests the CUDA 12 libraries required by CT2 4.9.5. Check both `cublas64_12.dll` and `cublasLt64_12.dll`.
- **Upgrade** — start with a working Whisper Key installation using CT2 4.7.1, update it and verify GPU settings survive.

For each run, restart the app, confirm the model runs on the GPU, transcribe the same prerecorded speech sample and compare the text with the expected phrase. Capture logs and fail the test on CPU fallback. GPU detection alone can miss DLL errors that appear during inference.

See [upstream cuDNN findings](https://github.com/OpenNMT/CTranslate2/pull/2296), [Whisper Key onboarding](../../../src/whisper_key/onboarding.py) and [Windows GPU detection](../../../src/whisper_key/platform/windows/gpu.py).
