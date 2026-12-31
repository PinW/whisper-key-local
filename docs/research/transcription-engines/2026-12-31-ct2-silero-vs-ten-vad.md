# Silero VAD in CTranslate2 4.9.5

Keep TEN VAD for this upgrade. Whisper Key uses one detector for both the pre-transcription speech check and live silence detection. The [TEN VAD Python API](https://github.com/TEN-framework/ten-vad) processes 256 samples every 16 ms at 16 kHz. [Upstream recently added error reporting](https://github.com/TEN-framework/ten-vad/pull/98) for native processing failures.

[CT2 4.9.5](https://github.com/OpenNMT/CTranslate2/releases/tag/v4.9.5) adds CPU inference for [Silero v6](https://github.com/OpenNMT/CTranslate2/blob/v4.9.5/docs/guides/silero_vad.md). It requires a separately converted 1.2 MB model and returns a probability per 512 samples (32 ms). Its [Python API](https://github.com/OpenNMT/CTranslate2/blob/v4.9.5/python/cpp/silero_vad.cc) accepts a whole waveform and exposes no streaming state. Replacing only the precheck would leave two detectors to maintain.

## Windows smoke test

Converted the [v6.3](https://github.com/snakers4/silero-vad/releases/tag/v6.3) 16 kHz ONNX model with the CT2 converter. Compared it with the existing TEN precheck using Windows speech synthesis and digital silence.

| Input | TEN precheck | Silero peak probability |
|---|---|---|
| One second of silence | No speech | 0.039 |
| The quick brown fox jumps over the lazy dog | Speech | 1.000 |

These two examples verify basic operation only. Before switching, compare clipped starts, short commands, quiet speech and background noise on the same recordings. Tune thresholds separately and check the live auto-stop timing.
