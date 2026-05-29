import sys
import os
import ctypes
from ctypes import windll, byref, Structure, c_float, c_bool, POINTER
from ctypes.wintypes import BOOL, RECT
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QSlider, QLabel, QPushButton, QCheckBox, QSystemTrayIcon,
                             QMenu, QHBoxLayout, QGroupBox, QListWidget, QLineEdit,
                             QTabWidget, QComboBox, QMessageBox)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QPalette, QColor, QIcon, QAction
import winreg
import json

class MAGCOLOREFFECT(Structure):
    _fields_ = [('transform', c_float * 5 * 5)]

try:
    magnification = ctypes.WinDLL('Magnification.dll')
    magnification.MagInitialize.restype = BOOL
    magnification.MagUninitialize.restype = BOOL
    magnification.MagSetFullscreenColorEffect.argtypes = [POINTER(MAGCOLOREFFECT)]
    magnification.MagSetFullscreenColorEffect.restype = BOOL
    magnification.MagGetFullscreenColorEffect.argtypes = [POINTER(MAGCOLOREFFECT)]
    magnification.MagGetFullscreenColorEffect.restype = BOOL
except:
    magnification = None

user32 = windll.user32

class MonitorInfo(Structure):
    _fields_ = [
        ('cbSize', ctypes.c_ulong),
        ('rcMonitor', RECT),
        ('rcWork', RECT),
        ('dwFlags', ctypes.c_ulong)
    ]

class VibrancticController(QMainWindow):
    def __init__(self):
        super().__init__()
        self.saturation_value = 100
        self.enabled = False
        self.mag_initialized = False
        self.monitors = []
        self.settings_file = os.path.join(os.getenv('APPDATA'), 'vibrantic_settings.json')
        
        self.settings = {
            'run_on_startup': False,
            'run_in_background': True,
            'enabled_monitors': [],
            'target_programs': [],
            'last_saturation': 100,
            'auto_enable': False
        }
        
        self.load_settings()
        
        if magnification:
            self.mag_initialized = magnification.MagInitialize()
        
        self.enumerate_monitors()
        self.init_ui()
        self.setup_tray()
        self.setup_process_monitor()
        
        if self.settings['auto_enable']:
            self.enable_checkbox.setChecked(True)
        
    def init_ui(self):
        self.setWindowTitle('vibrantic')
        self.setGeometry(100, 100, 500, 600)
        
        self.set_dark_theme()
        
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(15, 15, 15, 15)
        
        # Title
        title = QLabel('vibrantic')
        title.setStyleSheet("font-size: 24px; font-weight: bold; padding: 10px;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        main_layout.addWidget(title)
        
        # Tabs
        tabs = QTabWidget()
        tabs.addTab(self.create_main_tab(), "main")
        tabs.addTab(self.create_monitors_tab(), "monitors")
        tabs.addTab(self.create_programs_tab(), "programs")
        tabs.addTab(self.create_settings_tab(), "settings")
        main_layout.addWidget(tabs)
        
    def create_main_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(15)
        
        # Enable checkbox
        self.enable_checkbox = QCheckBox('enable saturation control')
        self.enable_checkbox.stateChanged.connect(self.toggle_saturation)
        layout.addWidget(self.enable_checkbox)
        
        # Saturation label
        self.label = QLabel('saturation: 100%')
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setStyleSheet("font-size: 16px; padding: 5px;")
        layout.addWidget(self.label)
        
        # Saturation slider
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setMinimum(0)
        self.slider.setMaximum(200)
        self.slider.setValue(self.settings['last_saturation'])
        self.slider.setEnabled(False)
        self.slider.valueChanged.connect(self.on_slider_change)
        layout.addWidget(self.slider)
        
        # Range indicator
        range_label = QLabel('0% | grayscale | normal | vibrant | 200%')
        range_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        range_label.setStyleSheet("font-size: 10px; color: #888;")
        layout.addWidget(range_label)
        
        # Quick presets
        presets_group = QGroupBox("quick presets")
        presets_layout = QHBoxLayout()
        
        preset_values = [
            ("grayscale", 0),
            ("subtle", 75),
            ("normal", 100),
            ("vibrant", 150),
            ("extreme", 200)
        ]
        
        for name, value in preset_values:
            btn = QPushButton(name)
            btn.clicked.connect(lambda checked, v=value: self.set_preset(v))
            presets_layout.addWidget(btn)
        
        presets_group.setLayout(presets_layout)
        layout.addWidget(presets_group)
        
        # Reset button
        self.reset_btn = QPushButton('reset to default')
        self.reset_btn.clicked.connect(self.reset_saturation)
        layout.addWidget(self.reset_btn)
        
        # Status
        self.status_label = QLabel('ready')
        if not self.mag_initialized:
            self.status_label.setText('magnification api not available')
            self.status_label.setStyleSheet("color: #ff0000; padding: 5px;")
            self.enable_checkbox.setEnabled(False)
        else:
            self.status_label.setStyleSheet("color: #888; padding: 5px;")
            
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.status_label)
        
        layout.addStretch()
        return widget
    
    def create_monitors_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        
        info_label = QLabel('select specific monitors to apply saturation')
        info_label.setStyleSheet("color: #888; padding: 5px;")
        layout.addWidget(info_label)
        
        # Monitor list
        self.monitor_list = QListWidget()
        self.monitor_list.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        
        for i, monitor in enumerate(self.monitors):
            item_text = f"monitor {i + 1}"
            self.monitor_list.addItem(item_text)
            
            if i in self.settings['enabled_monitors'] or not self.settings['enabled_monitors']:
                self.monitor_list.item(i).setSelected(True)
        
        self.monitor_list.itemSelectionChanged.connect(self.on_monitor_selection_changed)
        layout.addWidget(self.monitor_list)
        
        # Buttons
        btn_layout = QHBoxLayout()
        
        select_all_btn = QPushButton('select all')
        select_all_btn.clicked.connect(self.select_all_monitors)
        btn_layout.addWidget(select_all_btn)
        
        deselect_all_btn = QPushButton('deselect all')
        deselect_all_btn.clicked.connect(self.deselect_all_monitors)
        btn_layout.addWidget(deselect_all_btn)
        
        layout.addLayout(btn_layout)
        
        note_label = QLabel('note: currently affects all monitors system-wide due to windows api limitations')
        note_label.setStyleSheet("color: #ff8800; padding: 5px; font-size: 10px;")
        note_label.setWordWrap(True)
        layout.addWidget(note_label)
        
        return widget
    
    def create_programs_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        
        info_label = QLabel('apply saturation only when specific programs are running')
        info_label.setStyleSheet("color: #888; padding: 5px;")
        layout.addWidget(info_label)
        
        # Program list
        self.program_list = QListWidget()
        self.update_program_list()
        layout.addWidget(self.program_list)
        
        # Add program
        add_layout = QHBoxLayout()
        self.program_input = QLineEdit()
        self.program_input.setPlaceholderText('enter program name (e.g., chrome.exe)')
        add_layout.addWidget(self.program_input)
        
        add_btn = QPushButton('add')
        add_btn.clicked.connect(self.add_program)
        add_layout.addWidget(add_btn)
        
        layout.addLayout(add_layout)
        
        # Remove button
        remove_btn = QPushButton('remove selected')
        remove_btn.clicked.connect(self.remove_program)
        layout.addWidget(remove_btn)
        
        # Enable program filtering
        self.program_filter_checkbox = QCheckBox('only apply to listed programs')
        self.program_filter_checkbox.setChecked(len(self.settings['target_programs']) > 0)
        self.program_filter_checkbox.stateChanged.connect(self.on_program_filter_changed)
        layout.addWidget(self.program_filter_checkbox)
        
        return widget
    
    def create_settings_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        
        # Startup
        startup_group = QGroupBox("startup options")
        startup_layout = QVBoxLayout()
        
        self.startup_checkbox = QCheckBox('run on windows startup')
        self.startup_checkbox.setChecked(self.settings['run_on_startup'])
        self.startup_checkbox.stateChanged.connect(self.toggle_startup)
        startup_layout.addWidget(self.startup_checkbox)
        
        self.auto_enable_checkbox = QCheckBox('automatically enable on startup')
        self.auto_enable_checkbox.setChecked(self.settings['auto_enable'])
        self.auto_enable_checkbox.stateChanged.connect(self.toggle_auto_enable)
        startup_layout.addWidget(self.auto_enable_checkbox)
        
        startup_group.setLayout(startup_layout)
        layout.addWidget(startup_group)
        
        # Background
        background_group = QGroupBox("background options")
        background_layout = QVBoxLayout()
        
        self.background_checkbox = QCheckBox('run in background after close')
        self.background_checkbox.setChecked(self.settings['run_in_background'])
        self.background_checkbox.stateChanged.connect(self.toggle_background)
        background_layout.addWidget(self.background_checkbox)
        
        background_group.setLayout(background_layout)
        layout.addWidget(background_group)
        
        # Info
        info_group = QGroupBox("information")
        info_layout = QVBoxLayout()
        
        monitors_detected = QLabel(f'monitors detected: {len(self.monitors)}')
        monitors_detected.setStyleSheet("color: #888;")
        info_layout.addWidget(monitors_detected)
        
        api_status = QLabel(f'api status: {"available" if self.mag_initialized else "unavailable"}')
        api_status.setStyleSheet("color: #888;")
        info_layout.addWidget(api_status)
        
        info_group.setLayout(info_layout)
        layout.addWidget(info_group)
        
        layout.addStretch()
        return widget
    
    def set_dark_theme(self):
        palette = QPalette()
        palette.setColor(QPalette.ColorRole.Window, QColor(30, 30, 30))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(255, 255, 255))
        palette.setColor(QPalette.ColorRole.Base, QColor(25, 25, 25))
        palette.setColor(QPalette.ColorRole.AlternateBase, QColor(35, 35, 35))
        palette.setColor(QPalette.ColorRole.Text, QColor(255, 255, 255))
        palette.setColor(QPalette.ColorRole.Button, QColor(45, 45, 45))
        palette.setColor(QPalette.ColorRole.ButtonText, QColor(255, 255, 255))
        
        self.setPalette(palette)
        
        self.setStyleSheet("""
            QMainWindow, QWidget, QTabWidget::pane {
                background-color: #1e1e1e;
                color: white;
            }
            
            QTabWidget::tab-bar {
                alignment: center;
            }
            
            QTabBar::tab {
                background-color: #2a2a2a;
                color: white;
                padding: 10px 20px;
                border: 1px solid #3a3a3a;
                border-bottom: none;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
            }
            
            QTabBar::tab:selected {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 #0066ff, stop:1 #0044cc);
                border: 1px solid #0088ff;
            }
            
            QTabBar::tab:hover:!selected {
                background-color: #3a3a3a;
            }
            
            QSlider::groove:horizontal {
                border: 1px solid #444;
                height: 10px;
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #2a2a2a, stop:0.5 #3a3a3a, stop:1 #2a2a2a);
                margin: 2px 0;
                border-radius: 5px;
            }
            
            QSlider::groove:horizontal:disabled {
                background: #2a2a2a;
            }
            
            QSlider::handle:horizontal {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 #4a9eff, stop:0.5 #2171db, stop:1 #1557b0);
                border: 2px solid #5dafff;
                width: 20px;
                height: 20px;
                margin: -7px 0;
                border-radius: 10px;
            }
            
            QSlider::handle:horizontal:hover {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 #6bb3ff, stop:0.5 #3d8eeb, stop:1 #2674d1);
            }
            
            QSlider::handle:horizontal:disabled {
                background: #555555;
                border: 2px solid #444;
            }
            
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 #3a3a3a, stop:1 #2d2d2d);
                border: 1px solid #555;
                padding: 8px;
                border-radius: 5px;
                color: white;
                font-weight: bold;
            }
            
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 #4a4a4a, stop:1 #3d3d3d);
                border: 1px solid #666;
            }
            
            QPushButton:pressed {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 #2a2a2a, stop:1 #1d1d1d);
            }
            
            QCheckBox {
                color: white;
                spacing: 10px;
                font-size: 13px;
                padding: 5px;
            }
            
            QCheckBox::indicator {
                width: 24px;
                height: 24px;
                border: 2px solid #555;
                border-radius: 5px;
                background-color: #2a2a2a;
            }
            
            QCheckBox::indicator:hover {
                border: 2px solid #4a9eff;
                background-color: #2f2f2f;
            }
            
            QCheckBox::indicator:checked {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #0066ff, stop:0.3 #0088ff, stop:0.7 #00aaff, stop:1 #00ccff);
                border: 2px solid #00aaff;
            }
            
            QCheckBox::indicator:checked:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #1177ff, stop:0.3 #1199ff, stop:0.7 #11bbff, stop:1 #11ddff);
            }
            
            QGroupBox {
                border: 1px solid #444;
                border-radius: 5px;
                margin-top: 10px;
                padding-top: 10px;
                font-weight: bold;
            }
            
            QGroupBox::title {
                color: white;
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
            }
            
            QListWidget {
                background-color: #252525;
                border: 1px solid #444;
                border-radius: 5px;
                padding: 5px;
                color: white;
            }
            
            QListWidget::item {
                padding: 8px;
                border-radius: 3px;
            }
            
            QListWidget::item:selected {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #0066ff, stop:1 #00aaff);
                border: none;
            }
            
            QListWidget::item:hover {
                background-color: #353535;
            }
            
            QLineEdit {
                background-color: #252525;
                border: 1px solid #444;
                border-radius: 5px;
                padding: 8px;
                color: white;
            }
            
            QLineEdit:focus {
                border: 1px solid #4a9eff;
            }
            
            QLabel {
                color: white;
                background: transparent;
            }
        """)
    
    def setup_tray(self):
        self.tray_icon = QSystemTrayIcon(self)
        self.tray_icon.setIcon(self.style().standardIcon(self.style().StandardPixmap.SP_ComputerIcon))
        
        tray_menu = QMenu()
        
        show_action = QAction("show vibrantic", self)
        show_action.triggered.connect(self.show)
        tray_menu.addAction(show_action)
        
        tray_menu.addSeparator()
        
        toggle_action = QAction("toggle saturation", self)
        toggle_action.triggered.connect(lambda: self.enable_checkbox.setChecked(not self.enable_checkbox.isChecked()))
        tray_menu.addAction(toggle_action)
        
        tray_menu.addSeparator()
        
        quit_action = QAction("quit", self)
        quit_action.triggered.connect(self.quit_application)
        tray_menu.addAction(quit_action)
        
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(self.on_tray_activated)
        self.tray_icon.show()
    
    def setup_process_monitor(self):
        self.process_timer = QTimer()
        self.process_timer.timeout.connect(self.check_active_programs)
        self.process_timer.start(2000)
    
    def enumerate_monitors(self):
        self.monitors = []
        
        def callback(hMonitor, hdcMonitor, lprcMonitor, dwData):
            self.monitors.append(hMonitor)
            return 1
        
        MONITOR_ENUM_PROC = ctypes.WINFUNCTYPE(
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_void_p,
            POINTER(RECT),
            ctypes.c_double
        )
        
        user32.EnumDisplayMonitors(None, None, MONITOR_ENUM_PROC(callback), 0)
    
    def toggle_saturation(self, state):
        self.enabled = state == Qt.CheckState.Checked.value
        self.slider.setEnabled(self.enabled)
        
        if self.enabled:
            self.apply_saturation(self.saturation_value)
            self.status_label.setText('saturation control active')
            self.status_label.setStyleSheet("color: #00ff00; padding: 5px;")
        else:
            self.reset_saturation()
            self.status_label.setText('ready')
            self.status_label.setStyleSheet("color: #888; padding: 5px;")
    
    def on_slider_change(self, value):
        self.saturation_value = value
        self.label.setText(f'saturation: {value}%')
        self.settings['last_saturation'] = value
        self.save_settings()
        
        if value == 0:
            self.label.setStyleSheet("font-size: 16px; padding: 5px; color: #888;")
        elif value < 100:
            self.label.setStyleSheet("font-size: 16px; padding: 5px; color: #ffaa00;")
        elif value == 100:
            self.label.setStyleSheet("font-size: 16px; padding: 5px; color: #00ff00;")
        else:
            self.label.setStyleSheet("font-size: 16px; padding: 5px; color: #ff44aa;")
        
        if self.enabled:
            self.apply_saturation(value)
    
    def set_preset(self, value):
        self.slider.setValue(value)
    
    def apply_saturation(self, saturation):
        if not self.mag_initialized:
            return
        
        # Check program filter
        if self.settings['target_programs'] and self.program_filter_checkbox.isChecked():
            if not self.is_target_program_active():
                return
        
        sat = saturation / 100.0
        
        effect = MAGCOLOREFFECT()
        
        rw = 0.2126
        gw = 0.7152
        bw = 0.0722
        
        matrix = effect.transform
        
        for i in range(5):
            for j in range(5):
                matrix[i][j] = 1.0 if i == j else 0.0
        
        matrix[0][0] = sat + (1 - sat) * rw
        matrix[0][1] = (1 - sat) * rw
        matrix[0][2] = (1 - sat) * rw
        
        matrix[1][0] = (1 - sat) * gw
        matrix[1][1] = sat + (1 - sat) * gw
        matrix[1][2] = (1 - sat) * gw
        
        matrix[2][0] = (1 - sat) * bw
        matrix[2][1] = (1 - sat) * bw
        matrix[2][2] = sat + (1 - sat) * bw
        
        result = magnification.MagSetFullscreenColorEffect(byref(effect))
        
        if not result:
            self.status_label.setText('failed to apply effect')
            self.status_label.setStyleSheet("color: #ff8800; padding: 5px;")
    
    def reset_saturation(self):
        self.slider.setValue(100)
        self.saturation_value = 100
        self.label.setText('saturation: 100%')
        self.label.setStyleSheet("font-size: 16px; padding: 5px; color: #00ff00;")
        
        if self.mag_initialized:
            effect = MAGCOLOREFFECT()
            matrix = effect.transform
            for i in range(5):
                for j in range(5):
                    matrix[i][j] = 1.0 if i == j else 0.0
            
            magnification.MagSetFullscreenColorEffect(byref(effect))
    
    def on_monitor_selection_changed(self):
        selected_monitors = []
        for i in range(self.monitor_list.count()):
            if self.monitor_list.item(i).isSelected():
                selected_monitors.append(i)
        
        self.settings['enabled_monitors'] = selected_monitors
        self.save_settings()
    
    def select_all_monitors(self):
        for i in range(self.monitor_list.count()):
            self.monitor_list.item(i).setSelected(True)
    
    def deselect_all_monitors(self):
        for i in range(self.monitor_list.count()):
            self.monitor_list.item(i).setSelected(False)
    
    def add_program(self):
        program_name = self.program_input.text().strip()
        if program_name and program_name not in self.settings['target_programs']:
            self.settings['target_programs'].append(program_name)
            self.save_settings()
            self.update_program_list()
            self.program_input.clear()
    
    def remove_program(self):
        selected_items = self.program_list.selectedItems()
        for item in selected_items:
            program_name = item.text()
            if program_name in self.settings['target_programs']:
                self.settings['target_programs'].remove(program_name)
        
        self.save_settings()
        self.update_program_list()
    
    def update_program_list(self):
        self.program_list.clear()
        for program in self.settings['target_programs']:
            self.program_list.addItem(program)
    
    def on_program_filter_changed(self, state):
        self.save_settings()
    
    def is_target_program_active(self):
        import psutil
        
        running_processes = [p.name().lower() for p in psutil.process_iter(['name'])]
        
        for target in self.settings['target_programs']:
            if target.lower() in running_processes:
                return True
        
        return False
    
    def check_active_programs(self):
        if self.enabled and self.settings['target_programs'] and self.program_filter_checkbox.isChecked():
            if self.is_target_program_active():
                self.apply_saturation(self.saturation_value)
            else:
                self.reset_saturation()
    
    def toggle_startup(self, state):
        self.settings['run_on_startup'] = state == Qt.CheckState.Checked.value
        self.save_settings()
        
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        app_name = "Vibrantic"
        app_path = os.path.abspath(sys.argv[0])
        
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
            
            if self.settings['run_on_startup']:
                winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, f'"{app_path}"')
            else:
                try:
                    winreg.DeleteValue(key, app_name)
                except FileNotFoundError:
                    pass
            
            winreg.CloseKey(key)
        except Exception as e:
            QMessageBox.warning(self, "error", f"failed to modify startup settings: {str(e)}")
    
    def toggle_auto_enable(self, state):
        self.settings['auto_enable'] = state == Qt.CheckState.Checked.value
        self.save_settings()
    
    def toggle_background(self, state):
        self.settings['run_in_background'] = state == Qt.CheckState.Checked.value
        self.save_settings()
    
    def on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show()
            self.activateWindow()
    
    def closeEvent(self, event):
        if self.settings['run_in_background']:
            event.ignore()
            self.hide()
            self.tray_icon.showMessage(
                "vibrantic",
                "running in background. right-click tray icon to quit.",
                QSystemTrayIcon.MessageIcon.Information,
                2000
            )
        else:
            self.quit_application()
    
    def quit_application(self):
        self.reset_saturation()
        if self.mag_initialized:
            magnification.MagUninitialize()
        QApplication.quit()
    
    def load_settings(self):
        try:
            if os.path.exists(self.settings_file):
                with open(self.settings_file, 'r') as f:
                    loaded_settings = json.load(f)
                    self.settings.update(loaded_settings)
        except Exception as e:
            print(f"failed to load settings: {e}")
    
    def save_settings(self):
        try:
            with open(self.settings_file, 'w') as f:
                json.dump(self.settings, f, indent=4)
        except Exception as e:
            print(f"failed to save settings: {e}")

def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setQuitOnLastWindowClosed(False)
    
    window = VibrancticController()
    window.show()
    
    sys.exit(app.exec())

if __name__ == '__main__':
    main()