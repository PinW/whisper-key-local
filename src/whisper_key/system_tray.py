import logging
import os
from typing import Callable, Optional, TYPE_CHECKING
from pathlib import Path

from .utils import open_file
from .platform import app, permissions, icons, console

try:
    import pystray
    from PIL import Image
    TRAY_AVAILABLE = True
except ImportError:
    TRAY_AVAILABLE = False
    pystray = None
    Image = None

if TYPE_CHECKING:
    from .state_manager import StateManager
    from .config_manager import ConfigManager

class SystemTray:
    def __init__(self,
                 state_manager: 'StateManager',
                 on_exit: Callable[[], None],
                 tray_config: dict = None,
                 config_manager: Optional['ConfigManager'] = None,
                 model_registry = None,
                 console_config: dict = None):

        self.state_manager = state_manager
        self.on_exit = on_exit
        self.tray_config = tray_config or {}
        self.config_manager = config_manager
        self.model_registry = model_registry
        self.console_config = console_config or {}
        self.logger = logging.getLogger(__name__)
               
        self.icon = None  # pystray object, holds menu, state, etc.
        self.is_running = False
        self.current_state = "idle"
        self.available = True
        
        if self._check_tray_availability():
            self._load_icons_to_cache()
    
    def _check_tray_availability(self) -> bool:
        if not self.tray_config['enabled']:
            self.logger.warning("   ✗ System tray disabled in configuration")
            self.available = False

        elif not TRAY_AVAILABLE:
            self.logger.warning("   ✗ System tray not available - pystray or Pillow not installed")
            self.available = False

        return self.available

    def _load_icons_to_cache(self):
        try:
            self.icons = icons.get_tray_icons()
        except Exception as e:
            self.logger.error(f"Failed to load tray icons: {e}")
            self.icons = {
                "idle": self._create_fallback_icon("idle"),
                "recording": self._create_fallback_icon("recording"),
                "processing": self._create_fallback_icon("processing"),
            }
        
    def _create_fallback_icon(self, state: str) -> Image.Image:
        colors = {
            'idle': (128, 128, 128),      # Gray
            'recording': (34, 139, 34),   # Green  
            'processing': (255, 165, 0)   # Orange
        }
        
        color = colors.get(state, (128, 128, 128))  # Default to gray
        icon = Image.new('RGBA', (16, 16), color + (255,))

        return icon
    
    def _build_model_menu_items(self, current_model: str, is_model_loading: bool) -> list:
        items = []

        if not self.model_registry:
            return items

        def make_model_selector(model_key):
            return lambda icon, item: self._select_model(model_key)

        def make_is_current(model_key):
            return lambda item: model_key == current_model

        def model_selection_enabled(item):
            return not is_model_loading

        first_group = True
        for group in self.model_registry.get_groups_ordered():
            models = self.model_registry.get_models_by_group(group)
            if not models:
                continue

            if not first_group:
                items.append(pystray.Menu.SEPARATOR)
            first_group = False

            for model in models:
                items.append(pystray.MenuItem(
                    model.label,
                    make_model_selector(model.key),
                    radio=True,
                    checked=make_is_current(model.key),
                    enabled=model_selection_enabled
                ))

        return items

    def _audio_source_label(self):
        source_mode, _, selected_name = self.state_manager.get_audio_source_selection()
        if source_mode == 'default_input':
            return 'Source: System input'
        if source_mode == 'default_output':
            return 'Source: System output'
        device_label = selected_name if isinstance(selected_name, str) else 'Unavailable'
        if len(device_label) > 24:
            device_label = device_label[:23].rstrip() + '…'
        return f'Source: {device_label}'

    def _build_audio_source_menu(self):
        source_mode, selected_host, selected_name = self.state_manager.get_audio_source_selection()

        def select_default(mode):
            return lambda icon, item: self._select_default_audio_source(mode)

        def is_default_selected(mode):
            return lambda item: source_mode == mode

        def select_device(name, host):
            return lambda icon, item: self._select_audio_device(name, host)

        def is_device_selected(name, host):
            return lambda item: source_mode == 'device' and (selected_host, selected_name) == (host, name)

        def is_host_selected(host):
            return lambda item: source_mode == 'device' and selected_host == host

        items = [
            pystray.MenuItem(label, select_default(mode), radio=True, checked=is_default_selected(mode))
            for mode, label in self.state_manager.get_default_audio_sources()
        ]
        host_items = []
        for host in self.state_manager.get_available_audio_hosts():
            host_name = host['name']
            device_items = [
                pystray.MenuItem(
                    device['name'], select_device(device['name'], host_name),
                    radio=True, checked=is_device_selected(device['name'], host_name),
                )
                for device in self.state_manager.get_available_audio_devices(host_name)
            ]
            if device_items:
                display_host = 'WASAPI' if host_name == 'Windows WASAPI' else host_name
                host_items.append(pystray.MenuItem(
                    display_host, pystray.Menu(*device_items), radio=True, checked=is_host_selected(host_name),
                ))
        items.append(pystray.Menu.SEPARATOR)
        if host_items:
            items.extend(host_items)
        else:
            items.append(pystray.MenuItem('No devices available', None, enabled=False))
        return pystray.Menu(*items)

    def _create_menu(self):
        try:
            app_state = self.state_manager.get_application_state()
            is_model_loading = app_state.get('model_loading', False)

            auto_paste_enabled = self.config_manager.get_setting('clipboard', 'auto_paste')
            current_model = app_state['model']

            if app_state.get('model_downloading'):
                model_item = pystray.MenuItem("Model: Downloading...", None, enabled=False)
            else:
                model_items = self._build_model_menu_items(current_model, is_model_loading)
                model_item = pystray.MenuItem(f"Model: {current_model.title()}", pystray.Menu(*model_items))

            voice_commands_enabled = self.config_manager.get_setting('voice_commands', 'enabled')

            menu_items = []

            if console.owns_console():
                menu_items.append(pystray.MenuItem("Show Console", self._show_console, default=True))
                menu_items.append(pystray.Menu.SEPARATOR)

            menu_items += [
                pystray.MenuItem("Open log file...", self._open_log_file),
                pystray.MenuItem("Open model cache...", self._open_model_cache),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Open config folder...", self._open_config_folder),
                pystray.MenuItem("Open settings file...", self._open_config_file),
                pystray.MenuItem("Open commands file...", self._open_commands_file) if voice_commands_enabled else None,
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    self._audio_source_label(),
                    self._build_audio_source_menu()
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Auto-paste", lambda icon, item: self._set_transcription_mode(True), radio=True, checked=lambda item: auto_paste_enabled),
                pystray.MenuItem("Copy to clipboard", lambda icon, item: self._set_transcription_mode(False), radio=True, checked=lambda item: not auto_paste_enabled),
                pystray.Menu.SEPARATOR,
                model_item,
            ]

            menu_items.extend([
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Exit", self._quit_application_from_tray)
            ])

            menu = pystray.Menu(*[item for item in menu_items if item is not None])

            return menu 
                
        except Exception as e:
            self.logger.error(f"Error in _create_menu: {e}")
            raise

    def _open_config_folder(self, icon=None, item=None):
        try:
            config_dir = os.path.dirname(self.config_manager.user_settings_path)
            open_file(config_dir)
        except Exception as e:
            self.logger.error(f"Failed to open config folder: {e}")

    def _open_config_file(self, icon=None, item=None):
        try:
            open_file(self.config_manager.user_settings_path)
        except Exception as e:
            self.logger.error(f"Failed to open config file: {e}")

    def _open_commands_file(self, icon=None, item=None):
        try:
            commands_path = os.path.join(
                os.path.dirname(self.config_manager.user_settings_path),
                "commands.yaml"
            )
            open_file(commands_path)
        except Exception as e:
            self.logger.error(f"Failed to open commands file: {e}")

    def _open_log_file(self, icon=None, item=None):
        try:
            log_path = self.config_manager.get_log_file_path()
            open_file(log_path)
        except Exception as e:
            self.logger.error(f"Failed to open log file: {e}")

    def _open_model_cache(self, icon=None, item=None):
        try:
            cache_path = self.model_registry.get_hf_cache_path()
            os.makedirs(cache_path, exist_ok=True)
            open_file(cache_path)
        except Exception as e:
            self.logger.error(f"Failed to open model cache: {e}")

    def _set_transcription_mode(self, auto_paste: bool):
        if auto_paste:
            if not permissions.check_accessibility_permission():
                if not permissions.handle_missing_permission(self.config_manager):
                    return
                auto_paste = False

        self.state_manager.update_transcription_mode(auto_paste)
        self.refresh_menu()

    def _select_model(self, model_key: str):
        try:
            success = self.state_manager.request_model_change(model_key)

            if success:
                self.refresh_menu()
            else:
                self.logger.warning(f"Request to change model to {model_key} was not accepted")

        except Exception as e:
            self.logger.error(f"Error selecting model {model_key}: {e}")

    def _select_audio_host(self, host_name: str):
        try:
            success = self.state_manager.set_audio_host(host_name)
            if success:
                self.refresh_menu()
            else:
                self.logger.warning(f"Request to change audio host to {host_name} was not accepted")
        except Exception as e:
            self.logger.error(f"Error selecting audio host {host_name}: {e}")

    def _select_audio_device(self, device_name: str, host_name: str):
        success = self.state_manager.request_audio_device_change(device_name, host_name)

        if success:
            self.refresh_menu()
        else:
            self.logger.warning(f"Request to change audio device to '{device_name}' was not accepted")

    def _select_default_audio_source(self, source_mode):
        if self.state_manager.request_default_audio_source(source_mode):
            self.refresh_menu()

    def _show_console(self, icon=None, item=None):
        console.show()

    def apply_console_settings(self):
        if not console.owns_console() or not self.available:
            return
        if self.console_config.get('start_hidden', False):
            console.hide()
        console.start_minimize_monitor(console.hide)

    def _quit_application_from_tray(self, icon=None, item=None):
        self.on_exit()
    
    def update_state(self, new_state: str):
        if not TRAY_AVAILABLE or not self.is_running:
            return
        
        self.current_state = new_state
        self._dispatch_ui_update(self._apply_state)

    def _dispatch_ui_update(self, update):
        icon = self.icon

        def apply_update():
            if not self.is_running or self.icon is not icon:
                return
            try:
                update()
            except Exception as error:
                self.logger.error(f'Failed to update system tray: {error}')

        try:
            app.dispatch_ui(apply_update)
        except Exception as error:
            self.logger.error(f'Failed to schedule system tray update: {error}')

    def _apply_state(self):
        self.icon.icon = self.icons[self.current_state]
        self._apply_menu()

    def _apply_menu(self):
        self.icon.menu = self._create_menu()

    def refresh_menu(self):
        if not self.is_running or not self.icon:
            return
        self._dispatch_ui_update(self._apply_menu)

    def _setup_icon(self, icon):
        def show_icon():
            if self.icon is icon:
                icon.visible = True

        self._dispatch_ui_update(show_icon)
    
    def start(self):
        if not self.available:
            return False

        if self.is_running:
            self.logger.warning("System tray is already running")
            return True

        try:
            idle_icon = self.icons.get("idle")
            menu = self._create_menu()

            self.icon = pystray.Icon(
                name="whisper-key",
                icon=idle_icon,
                title="Whisper Key",
                menu=menu
            )

            self.is_running = True
            self.icon.run_detached(setup=self._setup_icon)
            print("   ✓ System tray icon is running...")

            return True

        except Exception as e:
            self.is_running = False
            self.logger.error(f"Failed to start system tray: {e}")
            return False
    
    def stop(self):
        if not self.is_running:
            return

        self.is_running = False
        icon = self.icon

        def stop_icon():
            try:
                icon.stop()
            except Exception as error:
                self.logger.error(f'Error stopping system tray: {error}')

        try:
            app.dispatch_ui(stop_icon)
        except Exception as error:
            self.logger.error(f'Failed to schedule system tray shutdown: {error}')
