import logging
import time
import threading
from pathlib import Path
from typing import Optional, Callable

import numpy as np
from huggingface_hub.errors import LocalEntryNotFoundError


class WhisperEngine:
    def __init__(self,
                 model_key: str = "tiny",
                 device: str = "cpu",
                 compute_type: str = "int8",
                 language: str = None,
                 beam_size: int = 5,
                 initial_prompt: str = "",
                 hotwords: list = None,
                 vad_manager = None,
                 model_registry = None):

        self.model_key = model_key
        self.device = device
        self.compute_type = compute_type
        self.language = None if language == 'auto' else language
        self.beam_size = beam_size
        self.initial_prompt = initial_prompt or None
        self.hotwords = ", ".join(hotwords) if hotwords else None
        self.model = None
        self.logger = logging.getLogger(__name__)
        self.registry = model_registry

        self._loading_thread = None
        self._progress_callback = None
        self._model_lock = threading.Lock()
        self._closed = False

        self.vad_manager = vad_manager

        self._load_model()
    
    def _get_model_source(self, model_key: str) -> str:
        if self.registry:
            return self.registry.get_source(model_key)
        return model_key

    def _cached_model_path(self, source: str) -> Optional[str]:
        if Path(source).is_dir():
            return source

        from faster_whisper.utils import download_model

        try:
            snapshot = Path(download_model(source, local_files_only=True))
        except LocalEntryNotFoundError:
            return None

        required_files = ("model.bin", "config.json", "tokenizer.json")
        if not all((snapshot / filename).is_file() for filename in required_files):
            return None
        if not any((snapshot / filename).is_file() for filename in ("vocabulary.json", "vocabulary.txt")):
            return None
        return str(snapshot)

    def _create_model(self, model_key: str, progress_callback=None):
        from faster_whisper import WhisperModel

        source = self._get_model_source(model_key)
        cached_path = self._cached_model_path(source)
        if progress_callback:
            progress_callback("Loading cached model..." if cached_path else "Downloading model...")
        elif not cached_path:
            print("Downloading model, this may take a few minutes....")

        model = WhisperModel(
            cached_path or source,
            device=self.device,
            compute_type=self.compute_type
        )
        if not cached_path and not progress_callback:
            print("\n")
        return model

    def _load_model(self):
        try:
            print(f"🧠 Loading Whisper AI model [{self.model_key}]...")

            self.model = self._create_model(self.model_key)

            print(f"   ✓ Whisper model [{self.model_key}] ready!")
            device_label = "GPU" if self.device == "cuda" else "CPU"
            print(f"   ✓ Running on {device_label} with {self.compute_type} precision")

        except Exception as e:
            self.logger.error(f"Failed to load Whisper model: {e}")
            raise
    
    def _load_model_async(self,
                          new_model_key: str,
                          progress_callback: Optional[Callable[[str], None]] = None):
        def _background_loader():
            try:
                if progress_callback:
                    progress_callback("Checking model cache...")

                old_model_key = self.model_key
                self.logger.info(f"Loading Whisper model: {new_model_key} (async)")
                new_model = self._create_model(new_model_key, progress_callback)
                with self._model_lock:
                    if self._closed:
                        return
                    self.model = new_model
                    self.model_key = new_model_key
                self.logger.info(f"Whisper model [{new_model_key}] loaded successfully (async)")

                if progress_callback:
                    progress_callback("Model ready!")

            except Exception as e:
                self.model_key = old_model_key
                self.logger.error(f"Failed to load Whisper model async: {e}")
                if progress_callback:
                    progress_callback(f"Failed to load model: {e}")
                raise
            finally:
                self._loading_thread = None
                self._progress_callback = None

        if self._loading_thread and self._loading_thread.is_alive():
            self.logger.warning("Model loading already in progress, ignoring new request")
            return
        
        self._progress_callback = progress_callback
        self._loading_thread = threading.Thread(target=_background_loader, daemon=True)
        self._loading_thread.start()
    
    def is_loading(self) -> bool:
        return self._loading_thread is not None and self._loading_thread.is_alive()

    def close(self):
        with self._model_lock:
            self._closed = True
            self.model = None
    

    def transcribe_audio(self,
                         audio_data: np.ndarray) -> Optional[str]:
        model = self.model
        if model is None:
            return None
        
        if audio_data is None or len(audio_data) == 0:
            self.logger.warning("No audio data to transcribe")
            return None
        
        try:
            speech_detected = True
            if self.vad_manager and self.vad_manager.is_available():
                speech_detected = self.vad_manager.check_audio_for_speech(audio_data)
            
            if not speech_detected:
                print("   ✗ No speech detected, skipping transcription")
                return None
                       
            start_time = time.time() # Time transcription for user feedback
            
            # Prep audio for faster-whisper
            if len(audio_data.shape) > 1:
                audio_data = audio_data.flatten()
            
            audio_data = audio_data.astype(np.float32)
            
            transcribe_kwargs = dict(
                beam_size=self.beam_size,
                language=self.language,
                condition_on_previous_text=False,
            )
            if self.initial_prompt:
                transcribe_kwargs["initial_prompt"] = self.initial_prompt
            if self.hotwords:
                transcribe_kwargs["hotwords"] = self.hotwords

            segments, info = model.transcribe(audio_data, **transcribe_kwargs)
            
            transcribed_text = ""
            for segment in segments:
                transcribed_text += segment.text
            
            transcribed_text = transcribed_text.strip()

            end_time = time.time()
            transcription_time = end_time - start_time
            print(f"   ✓ Transcription completed in {transcription_time:.1f} seconds")

            detected_language = info.language
            confidence = info.language_probability
            self.logger.info(f"Transcription complete. Language: {detected_language} (confidence: {confidence:.2f}) - Time: {transcription_time:.2f}s")

            if transcribed_text:
                return transcribed_text
            else:
                self.logger.info("Transcription was empty")
                return None
                
        except Exception as e:
            self.logger.error(f"Transcription failed: {e}")
            return None
    
    
    def change_model(self,
                     new_model_key: str,
                     progress_callback: Optional[Callable[[str], None]] = None):
        
        if self._closed:
            return
        if new_model_key == self.model_key:
            if progress_callback:
                progress_callback("Model already loaded")
            return
        
        self._load_model_async(new_model_key, progress_callback)
