import logging
import os
from pathlib import Path
from typing import Optional

from huggingface_hub import constants, snapshot_download
from huggingface_hub.errors import LocalEntryNotFoundError


class ModelRegistry:
    DEFAULT_CACHE_PREFIX = "models--Systran--faster-whisper-"

    def __init__(self, whisper_models_config: dict = None, streaming_models_config: dict = None):
        self.whisper_models = {}
        self.streaming_models = {}
        self.logger = logging.getLogger(__name__)

        if whisper_models_config:
            for key, config in whisper_models_config.items():
                if isinstance(config, dict):
                    self.whisper_models[key] = ModelDefinition(key, config, model_type="whisper")

        if streaming_models_config:
            for key, config in streaming_models_config.items():
                if isinstance(config, dict):
                    self.streaming_models[key] = ModelDefinition(key, config, model_type="streaming")

    def get_model(self, key: str):
        return self.whisper_models.get(key)

    def get_source(self, key: str) -> str:
        model = self.get_model(key)
        return model.source if model else key

    def get_cache_folder(self, key: str) -> str:
        model = self.get_model(key)
        if not model:
            return f"{self.DEFAULT_CACHE_PREFIX}{key}"
        return model.cache_folder

    def get_models_by_group(self, group: str) -> list:
        return [m for m in self.whisper_models.values() if m.group == group and m.enabled]

    def get_groups_ordered(self) -> list:
        return ["official", "custom"]

    def get_hf_cache_path(self) -> str:
        return str(Path(constants.HF_HUB_CACHE).expanduser().resolve())

    def is_model_cached(self, key: str) -> bool:
        model = self.get_model(key)
        if model and model.is_local_path:
            return os.path.exists(os.path.join(model.source, 'model.bin'))
        cache_folder = self.get_cache_folder(key)
        if not cache_folder:
            return False
        return os.path.exists(os.path.join(self.get_hf_cache_path(), cache_folder))

    def get_streaming_model_path(self, key: str) -> Optional[tuple]:
        model = self.streaming_models.get(key)
        if not model or not model.files:
            return None

        def complete(folder):
            return all((Path(folder) / filename).is_file() for filename in model.files.values())

        try:
            if model.is_local_path:
                folder = model.source
            else:
                try:
                    folder = snapshot_download(repo_id=model.source, local_files_only=True)
                except LocalEntryNotFoundError:
                    folder = None

                if folder and complete(folder):
                    return folder, model.files

                print(f"   Downloading streaming model: {model.label}...")
                folder = snapshot_download(repo_id=model.source, allow_patterns=list(model.files.values()))

            if not complete(folder):
                self.logger.warning(f"Streaming model files missing: {model.source}")
                return None
            return folder, model.files
        except Exception as error:
            self.logger.error(f"Could not load streaming model {model.source}: {error}")
            return None


class ModelDefinition:
    def __init__(self, key: str, config: dict, model_type: str = "whisper"):
        self.key = key
        self.model_type = model_type
        self.source = config.get("source", key)
        self.label = config.get("label", key.title())
        self.group = config.get("group", "custom")
        self.enabled = config.get("enabled", True)
        self.files = config.get("files", {})
        self.is_local_path = self._check_is_local_path()
        self.cache_folder = self._derive_cache_folder()

    def _check_is_local_path(self) -> bool:
        if self.source.startswith("\\\\") or (len(self.source) > 2 and self.source[1] == ":"):
            return True
        if "/" in self.source:
            return os.path.exists(self.source)
        return False

    def _derive_cache_folder(self) -> str:
        if self.is_local_path:
            return None

        if "/" in self.source:
            return "models--" + self.source.replace("/", "--")

        from faster_whisper.utils import _MODELS

        if self.source in _MODELS:
            repo = _MODELS[self.source]
            return "models--" + repo.replace("/", "--")

        return f"{ModelRegistry.DEFAULT_CACHE_PREFIX}{self.source}"
