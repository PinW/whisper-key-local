import sys
import threading

from huggingface_hub import snapshot_download
from huggingface_hub.utils import tqdm


def download_whisper_model(source: str) -> str:
    from faster_whisper.utils import _MODELS

    repo_id = source if "/" in source else _MODELS.get(source)
    if not repo_id:
        raise ValueError(f"Unknown Whisper model: {source}")

    progress = None
    stop_refresh = threading.Event()
    refresh_thread = None

    def refresh_progress():
        while not stop_refresh.wait(1):
            progress.refresh()

    class DownloadProgress(tqdm):
        def __init__(self, *args, **kwargs):
            nonlocal progress, refresh_thread
            if kwargs.get("unit") != "B":
                kwargs["disable"] = True
                super().__init__(*args, **kwargs)
                return
            kwargs.update(
                file=sys.stdout,
                leave=False,
                dynamic_ncols=True,
                mininterval=float("inf"),
                smoothing=0,
                bar_format="   {bar:24} {percentage:3.0f}%  {n_fmt}B/{total_fmt}B  {rate_fmt}  ETA {remaining}",
            )
            super().__init__(*args, **kwargs)
            progress = self
            if not self.disable:
                refresh_thread = threading.Thread(target=refresh_progress, daemon=True)
                refresh_thread.start()

        def display(self, *args, **kwargs):
            if self.total:
                return super().display(*args, **kwargs)

    print("📥 Downloading model...", flush=True)
    try:
        path = snapshot_download(
            repo_id,
            allow_patterns=["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"],
            tqdm_class=DownloadProgress,
        )
    finally:
        if refresh_thread is not None:
            stop_refresh.set()
            refresh_thread.join()
        if progress is not None:
            progress.close()

    if progress is not None and progress.total:
        print(f"   ✓ Downloaded {tqdm.format_sizeof(progress.total)}B")
    return path
