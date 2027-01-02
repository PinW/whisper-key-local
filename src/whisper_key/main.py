#!/usr/bin/env python3

from .utils import setup_portaudio_path, setup_nvidia_dll_path
setup_portaudio_path()
setup_nvidia_dll_path()

import argparse
import faulthandler
import logging
import os
import signal
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

from .dependencies import warn_dependency_mismatches
from .utils import get_user_app_data_path, get_version

try:
    from .platform import IS_WINDOWS, app, permissions, console
    from .config_manager import ConfigManager, UserSettingsError
    from .terminal_ui import print_error
    from .audio_recorder import AudioRecorder
    from .audio_devices import AudioDeviceManager
    from .hotkey_listener import HotkeyListener
    from .whisper_engine import WhisperEngine
    from .voice_activity_detection import VadManager
    from .clipboard_manager import ClipboardManager
    from .state_manager import StateManager
    from .terminal_title import TerminalTitle
    from .text_postprocessor import TextPostProcessor
    from .system_tray import SystemTray
    from .audio_feedback import AudioFeedback
    from .instance_manager import guard_against_multiple_instances
    from .model_registry import ModelRegistry
    from .streaming_manager import StreamingManager
    from .voice_commands import VoiceCommandManager
    from .hardware_detection import detect_and_print as detect_hardware
    from .onboarding import check_gpu, ensure_amd_acceleration, uses_amd_acceleration
    from .update_checker import fetch_latest_version, install_available_update, preview_update, restart_after_update
except ImportError:
    warn_dependency_mismatches()
    raise

def setup_logging(config_manager: ConfigManager):
    log_config = config_manager.get_logging_config()
    
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)  # Set to lowest level, handlers will filter
    
    root_logger.handlers.clear()
    logging.getLogger('huggingface_hub').handlers.clear()
    
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    
    if log_config['file']['enabled']:
        whisperkey_dir = get_user_app_data_path()
        log_file_path = os.path.join(whisperkey_dir, log_config['file']['filename'])
        file_handler = logging.FileHandler(log_file_path, encoding='utf-8')
        file_handler.setLevel(getattr(logging, log_config['level']))
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)
    
    if log_config['console']['enabled']:
        console_handler = logging.StreamHandler()
        console_level = log_config['console'].get('level', 'WARNING')
        console_handler.setLevel(getattr(logging, console_level))
        console_handler.setFormatter(formatter)
        console_handler.addFilter(lambda record: not getattr(record, 'console_handled', False))
        console_handler.addFilter(lambda record: not (
            record.name == 'huggingface_hub.utils._http'
            and 'unauthenticated requests to the HF Hub' in record.getMessage()
        ))
        root_logger.addHandler(console_handler)

def setup_exception_handler():
    def exception_handler(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        
        logging.getLogger().error("Uncaught exception", 
                                 exc_info=(exc_type, exc_value, exc_traceback))
    
    sys.excepthook = exception_handler

def setup_audio_recorder(audio_config, state_manager, vad_manager, streaming_manager, audio_devices):
    return AudioRecorder(
        channels=audio_config['channels'],
        dtype=audio_config['dtype'],
        max_duration=audio_config['max_duration'],
        on_max_duration_reached=state_manager.handle_max_recording_duration_reached,
        on_vad_event=state_manager.handle_vad_event,
        vad_manager=vad_manager,
        streaming_manager=streaming_manager,
        on_streaming_result=state_manager.handle_streaming_result,
        on_recording_error=state_manager.handle_recording_error,
        device=audio_devices.device_id
    )

def setup_vad(vad_config):
    return VadManager(
        vad_precheck_enabled=vad_config['vad_precheck_enabled'],
        vad_realtime_enabled=vad_config['vad_realtime_enabled'],
        vad_onset_threshold=vad_config['vad_onset_threshold'],
        vad_offset_threshold=vad_config['vad_offset_threshold'],
        vad_min_speech_duration=vad_config['vad_min_speech_duration'],
        vad_silence_timeout_seconds=vad_config['vad_silence_timeout_seconds']
    )

def setup_streaming(streaming_config, model_registry):
    return StreamingManager(
        streaming_enabled=streaming_config.get('streaming_enabled', False),
        streaming_model=streaming_config.get('streaming_model', 'standard'),
        model_registry=model_registry
    )

def setup_whisper_engine(whisper_config, vad_manager, model_registry, config_manager=None):
    try:
        return WhisperEngine(
            model_key=whisper_config['model'],
            device=whisper_config['device'],
            compute_type=whisper_config['compute_type'],
            language=whisper_config['language'],
            beam_size=whisper_config['beam_size'],
            initial_prompt=whisper_config.get('initial_prompt', ''),
            hotwords=whisper_config.get('hotwords', []),
            vad_manager=vad_manager,
            model_registry=model_registry
        )
    except RuntimeError as e:
        if whisper_config['device'] != 'cuda' or not config_manager:
            raise
        return _handle_gpu_failure(e, whisper_config, vad_manager, model_registry, config_manager)

def setup_terminal_title(terminal_title_config):
    return TerminalTitle(frames_config=terminal_title_config)

def setup_text_postprocessor(post_processing_config):
    return TextPostProcessor(
        strip_trailing_period=post_processing_config.get('strip_trailing_period', False),
        corrections=post_processing_config.get('corrections') or {}
    )

def setup_clipboard_manager(clipboard_config):
    return ClipboardManager(
        auto_paste=clipboard_config['auto_paste'],
        delivery_method=clipboard_config['delivery_method'],
        copy_on_failure=clipboard_config['copy_on_failure'],
        paste_hotkey=clipboard_config['paste_hotkey'],
        paste_pre_paste_delay=clipboard_config['paste_pre_paste_delay'],
        paste_preserve_clipboard=clipboard_config['paste_preserve_clipboard'],
        paste_clipboard_restore_delay=clipboard_config['paste_clipboard_restore_delay'],
        type_also_copy_to_clipboard=clipboard_config['type_also_copy_to_clipboard'],
        type_auto_enter_delay=clipboard_config['type_auto_enter_delay'],
        type_auto_enter_delay_per_100_chars=clipboard_config['type_auto_enter_delay_per_100_chars'],
        macos_key_simulation_delay=clipboard_config['macos_key_simulation_delay']
    )

def setup_audio_feedback(audio_feedback_config):
    return AudioFeedback(
        enabled=audio_feedback_config['enabled'],
        transcription_complete_enabled=audio_feedback_config['transcription_complete_enabled'],
        ready_enabled=audio_feedback_config['ready_enabled'],
        start_sound=audio_feedback_config['start_sound'],
        stop_sound=audio_feedback_config['stop_sound'],
        cancel_sound=audio_feedback_config['cancel_sound'],
        transcription_complete_sound=audio_feedback_config['transcription_complete_sound'],
        ready_sound=audio_feedback_config['ready_sound']
    )

def setup_voice_commands(voice_commands_config, clipboard_manager, log_transcriptions=False):
    return VoiceCommandManager(
        enabled=voice_commands_config['enabled'],
        clipboard_manager=clipboard_manager,
        log_transcriptions=log_transcriptions
    )

def setup_system_tray(tray_config, config_manager, state_manager, model_registry, on_exit, console_config=None):
    return SystemTray(
        state_manager=state_manager,
        on_exit=on_exit,
        tray_config=tray_config,
        config_manager=config_manager,
        model_registry=model_registry,
        console_config=console_config
    )

def check_auto_paste_permission_for_startup(auto_paste_enabled, config_manager, clipboard_manager) -> bool:
    if not auto_paste_enabled or permissions.check_accessibility_permission():
        return True
    if not permissions.handle_missing_permission(config_manager):
        return False
    clipboard_manager.update_auto_paste(False)
    return True

def run_gpu_onboarding(config_manager, whisper_config):
    onboarding = config_manager.config.get('onboarding', {})
    gpu_status = onboarding.get('gpu', 'pending')
    if uses_amd_acceleration(onboarding, whisper_config):
        return ensure_amd_acceleration(whisper_config)
    if gpu_status != 'pending':
        return whisper_config
    gpu_class, gpu_name, ct2_works = detect_hardware(whisper_config['device'])
    check_gpu(gpu_class, gpu_name, ct2_works, whisper_config['device'], config_manager)
    return config_manager.get_whisper_config()


def _handle_gpu_failure(error, whisper_config, vad_manager, model_registry, config_manager):
    from .onboarding import handle_gpu_failure
    handle_gpu_failure(error, config_manager)
    whisper_config['device'] = 'cpu'
    whisper_config['compute_type'] = 'int8'
    return setup_whisper_engine(whisper_config, vad_manager, model_registry)


def setup_signal_handlers(shutdown_event):
    def signal_handler(signum, frame):
        shutdown_event.set()

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

def setup_hotkey_listener(hotkey_config, state_manager, voice_commands_enabled=True):
    return HotkeyListener(
        state_manager=state_manager,
        recording_hotkey=hotkey_config['recording_hotkey'],
        stop_key=hotkey_config['stop_key'],
        auto_send_key=hotkey_config.get('auto_send_key'),
        cancel_combination=hotkey_config.get('cancel_combination'),
        command_hotkey=hotkey_config.get('command_hotkey') if voice_commands_enabled else None,
        recording_mode=hotkey_config.get('recording_mode', 'toggle')
    )

def close_whisper_engine(engine: WhisperEngine):
    if not IS_WINDOWS or engine.device != 'cuda':
        engine.close()
        return

    faulthandler.dump_traceback_later(5, exit=True)
    try:
        engine.close()
    finally:
        faulthandler.cancel_dump_traceback_later()


def shutdown_app(hotkey_listener: HotkeyListener, state_manager: StateManager, logger: logging.Logger):
    try:
        if hotkey_listener and hotkey_listener.is_active():
            logger.info("Stopping hotkey listener...")
            hotkey_listener.stop_listening()
    except Exception as ex:
        logger.error(f"Error stopping hotkey listener: {ex}")

    if state_manager:
        state_manager.shutdown()

def main():
    console.setup()
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    app.setup()

    parser = argparse.ArgumentParser()
    parser.add_argument('--test', action='store_true', help='Run as separate test instance')
    version = get_version()
    parser.set_defaults(simulate_update=False)
    if version.endswith('-dev'):
        parser.add_argument('--simulate-update', action='store_true', help='Preview the update prompt after model loading')
    args = parser.parse_args()

    instance_name = "WhisperKeyLocal_test" if args.test else "WhisperKeyLocal"
    mutex_handle = guard_against_multiple_instances(instance_name)

    mode_label = " [TEST]" if args.test else ""
    print(f"Starting Whisper Key [{version}]{mode_label}...")
    dependency_warning = warn_dependency_mismatches()
    
    shutdown_event = threading.Event()
    setup_signal_handlers(shutdown_event)
    
    hotkey_listener = None
    state_manager = None
    whisper_engine = None
    logger = logging.getLogger(__name__)
    
    try:
        config_manager = ConfigManager()
        terminal_title = setup_terminal_title(config_manager.get_terminal_title_config())
        setup_logging(config_manager)
        setup_exception_handler()
        if dependency_warning and logger.hasHandlers():
            logger.warning(dependency_warning, extra={"console_handled": True})

        update_check = 'disabled' if args.simulate_update else config_manager.get_update_config()['check']
        if update_check == 'startup':
            latest = fetch_latest_version()
            if install_available_update(config_manager, latest, test_mode=args.test):
                restart_after_update(latest)
                return

        whisper_config = config_manager.get_whisper_config()
        audio_config = config_manager.get_audio_config()
        hotkey_config = config_manager.get_hotkey_config()
        clipboard_config = config_manager.get_clipboard_config()
        tray_config = config_manager.get_system_tray_config()
        audio_feedback_config = config_manager.get_audio_feedback_config()
        vad_config = config_manager.get_vad_config()
        streaming_config = config_manager.get_streaming_config()
        voice_commands_config = config_manager.get_voice_commands_config()
        post_processing_config = config_manager.get_post_processing_config()
        console_config = config_manager.get_console_config()
        log_config = config_manager.get_logging_config()
        log_transcriptions = log_config.get('log_transcriptions', False)

        whisper_config = run_gpu_onboarding(config_manager, whisper_config)

        model_registry = ModelRegistry(
            whisper_models_config=whisper_config.get('models', {}),
            streaming_models_config=streaming_config.get('models', {})
        )
        vad_manager = setup_vad(vad_config)
        streaming_manager = setup_streaming(streaming_config, model_registry)
        with ThreadPoolExecutor(max_workers=1) as executor:
            pending_update = executor.submit(fetch_latest_version) if update_check == 'after_model' else None
            whisper_engine = setup_whisper_engine(whisper_config, vad_manager, model_registry, config_manager)

        if shutdown_event.is_set():
            return
        if args.simulate_update:
            preview_update(version)
        elif pending_update:
            latest = pending_update.result()
            if install_available_update(config_manager, latest, test_mode=args.test):
                close_whisper_engine(whisper_engine)
                whisper_engine = None
                restart_after_update(latest)
                return

        streaming_manager.initialize()
        clipboard_manager = setup_clipboard_manager(clipboard_config)
        audio_feedback = setup_audio_feedback(audio_feedback_config)
        voice_command_manager = setup_voice_commands(voice_commands_config, clipboard_manager, log_transcriptions)
        text_postprocessor = setup_text_postprocessor(post_processing_config)
        audio_devices = AudioDeviceManager(
            source_mode=audio_config['source'],
            host_name=audio_config['host'],
            device_name=audio_config['input_device'],
            on_selection_changed=config_manager.update_audio_source,
            on_source_status_changed=audio_feedback.play_ready_sound,
        )
        audio_devices.print_startup_status()

        state_manager = StateManager(
            audio_recorder=None,
            whisper_engine=whisper_engine,
            clipboard_manager=clipboard_manager,
            system_tray=None,
            config_manager=config_manager,
            audio_feedback=audio_feedback,
            vad_manager=vad_manager,
            text_postprocessor=text_postprocessor,
            voice_command_manager=voice_command_manager,
            terminal_title=terminal_title,
            audio_devices=audio_devices,
        )
        audio_recorder = setup_audio_recorder(audio_config, state_manager, vad_manager, streaming_manager, audio_devices)
        system_tray = setup_system_tray(
            tray_config, config_manager, state_manager, model_registry,
            on_exit=shutdown_event.set, console_config=console_config,
        )
        state_manager.attach_components(audio_recorder, system_tray)
        
        hotkey_listener = setup_hotkey_listener(hotkey_config, state_manager, voice_commands_config['enabled'])

        system_tray.start()
        terminal_title.start()
        audio_devices.start()

        if not check_auto_paste_permission_for_startup(
            clipboard_config['auto_paste'], config_manager, clipboard_manager
        ):
            return

        print("🚀 Whisper Key ready!")
        audio_feedback.play_ready_sound()
        config_manager.print_startup_hotkey_instructions()
        print("   [CTRL+C] to quit", flush=True)
        audio_devices.print_startup_warning()

        system_tray.apply_console_settings()

        app.run_event_loop(shutdown_event, state_manager.refresh_audio_devices)
            
    except UserSettingsError as error:
        print_error(str(error))
        print("Fix the settings file and restart Whisper Key.", flush=True)
        if console.owns_console():
            print("Press any key to close...", end="", flush=True)
            app.getch()
        sys.exit(1)

    except KeyboardInterrupt:
        logger.info("Application shutting down...")
        print("\nShutting down application...")
        
    except Exception as e:
        logger.error(f"Unexpected error: {e}", exc_info=True)
        print(f"Error occurred: {e}")
        
    finally:
        try:
            shutdown_app(hotkey_listener, state_manager, logger)
        finally:
            if whisper_engine is not None:
                close_whisper_engine(whisper_engine)

if __name__ == "__main__":
    main()
