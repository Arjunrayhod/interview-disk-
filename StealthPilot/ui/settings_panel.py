"""Collapsible Settings Drawer for StealthPilot."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from core.audio_capture import list_audio_devices
from core.config import AppConfig


class SettingsPanel(QFrame):
    """Collapsible drawer for API key, role, resume, audio, and opacity settings."""

    settings_saved = pyqtSignal(AppConfig)
    opacity_preview = pyqtSignal(float)

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self.setObjectName("SettingsDrawer")
        self.setVisible(False)
        self._build_ui()
        self.load_from_config(config)

    def _build_ui(self) -> None:
        self.setStyleSheet(
            """
            QFrame#SettingsDrawer {
                background-color: #18181D;
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 10px;
                margin: 4px 10px;
            }
            QLabel.FieldLabel {
                color: #A0A5B1;
                font-size: 11px;
                font-weight: 600;
            }
            QLineEdit, QPlainTextEdit, QComboBox {
                background-color: #111114;
                color: #F1F3F5;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 6px;
                padding: 5px 8px;
                font-size: 12px;
                selection-background-color: #00E676;
                selection-color: #111114;
            }
            QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {
                border: 1px solid #00E676;
            }
            QPushButton#SaveSettingsBtn {
                background-color: #00E676;
                color: #111114;
                font-weight: 700;
                font-size: 12px;
                border-radius: 6px;
                padding: 6px 14px;
            }
            QPushButton#SaveSettingsBtn:hover {
                background-color: #26FF93;
            }
            QPushButton#ToggleKeyBtn {
                background-color: #25252D;
                color: #D0D4DC;
                border-radius: 6px;
                padding: 5px 10px;
                font-size: 11px;
            }
            QSlider::groove:horizontal {
                height: 4px;
                background: #2C2C36;
                border-radius: 2px;
            }
            QSlider::handle:horizontal {
                background: #00E676;
                width: 14px;
                height: 14px;
                margin: -5px 0;
                border-radius: 7px;
            }
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        # Gemini API Key
        lbl_key = QLabel("Gemini API Key (stored locally in config.json)")
        lbl_key.setProperty("class", "FieldLabel")
        layout.addWidget(lbl_key)

        key_row = QHBoxLayout()
        key_row.setSpacing(6)
        self.api_key_input = QLineEdit()
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_input.setPlaceholderText("AIzaSy...")
        key_row.addWidget(self.api_key_input, 1)

        self.toggle_key_btn = QPushButton("Show")
        self.toggle_key_btn.setObjectName("ToggleKeyBtn")
        self.toggle_key_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_key_btn.clicked.connect(self._toggle_api_key_visibility)
        key_row.addWidget(self.toggle_key_btn)
        layout.addLayout(key_row)

        # Target Role
        lbl_role = QLabel("Target Role")
        lbl_role.setProperty("class", "FieldLabel")
        layout.addWidget(lbl_role)
        self.role_input = QLineEdit()
        self.role_input.setPlaceholderText("e.g., Senior Cloud / DevOps Engineer")
        layout.addWidget(self.role_input)

        # Resume / Projects Summary
        lbl_resume = QLabel("Resume / Projects Summary (injected into AI context)")
        lbl_resume.setProperty("class", "FieldLabel")
        layout.addWidget(lbl_resume)
        self.resume_input = QPlainTextEdit()
        self.resume_input.setPlaceholderText(
            "Key skills, metrics, and projects (e.g., 5 yrs AWS/K8s, cut CI/CD deploy time by 60%)..."
        )
        self.resume_input.setFixedHeight(68)
        layout.addWidget(self.resume_input)

        # Audio Source & Listen Mode row
        audio_row = QHBoxLayout()
        audio_row.setSpacing(8)

        src_col = QVBoxLayout()
        src_col.setSpacing(3)
        lbl_src = QLabel("Audio Source")
        lbl_src.setProperty("class", "FieldLabel")
        src_col.addWidget(lbl_src)
        self.audio_source_combo = QComboBox()
        self.audio_source_combo.addItem("System Audio (Interviewer)", "system")
        self.audio_source_combo.addItem("Microphone (Self)", "mic")
        src_col.addWidget(self.audio_source_combo)
        audio_row.addLayout(src_col, 1)

        mode_col = QVBoxLayout()
        mode_col.setSpacing(3)
        lbl_mode = QLabel("Listen Mode")
        lbl_mode.setProperty("class", "FieldLabel")
        mode_col.addWidget(lbl_mode)
        self.listen_mode_combo = QComboBox()
        self.listen_mode_combo.addItem("Manual (Ctrl+Shift+L)", "manual")
        self.listen_mode_combo.addItem("Auto-Silence (1.7s)", "auto")
        mode_col.addWidget(self.listen_mode_combo)
        audio_row.addLayout(mode_col, 1)

        stt_col = QVBoxLayout()
        stt_col.setSpacing(3)
        lbl_stt = QLabel("Speech-to-Text")
        lbl_stt.setProperty("class", "FieldLabel")
        stt_col.addWidget(lbl_stt)
        self.stt_combo = QComboBox()
        self.stt_combo.addItem("Google STT", "google")
        self.stt_combo.addItem("Faster-Whisper", "faster-whisper")
        stt_col.addWidget(self.stt_combo)
        audio_row.addLayout(stt_col, 1)

        layout.addLayout(audio_row)

        # Detected device hint
        devices = list_audio_devices()
        self.device_hint = QLabel(
            f"Loopback: {devices['system'][:38]} | Mic: {devices['mic'][:28]}"
        )
        self.device_hint.setStyleSheet("color: #6C727F; font-size: 10px;")
        layout.addWidget(self.device_hint)

        # Opacity slider + Save button
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(10)

        self.opacity_label = QLabel("Opacity: 92%")
        self.opacity_label.setProperty("class", "FieldLabel")
        self.opacity_label.setFixedWidth(78)
        bottom_row.addWidget(self.opacity_label)

        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(30, 100)
        self.opacity_slider.setValue(92)
        self.opacity_slider.valueChanged.connect(self._on_opacity_slider_changed)
        bottom_row.addWidget(self.opacity_slider, 1)

        self.save_btn = QPushButton("Save & Apply")
        self.save_btn.setObjectName("SaveSettingsBtn")
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.clicked.connect(self._on_save_clicked)
        bottom_row.addWidget(self.save_btn)

        layout.addLayout(bottom_row)

    def _toggle_api_key_visibility(self) -> None:
        if self.api_key_input.echoMode() == QLineEdit.EchoMode.Password:
            self.api_key_input.setEchoMode(QLineEdit.EchoMode.Normal)
            self.toggle_key_btn.setText("Hide")
        else:
            self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.toggle_key_btn.setText("Show")

    def _on_opacity_slider_changed(self, value: int) -> None:
        self.opacity_label.setText(f"Opacity: {value}%")
        self.opacity_preview.emit(value / 100.0)

    def set_opacity_value(self, opacity: float) -> None:
        pct = int(round(max(0.30, min(1.00, opacity)) * 100))
        self.opacity_slider.blockSignals(True)
        self.opacity_slider.setValue(pct)
        self.opacity_slider.blockSignals(False)
        self.opacity_label.setText(f"Opacity: {pct}%")

    def load_from_config(self, cfg: AppConfig) -> None:
        self._config = cfg
        self.api_key_input.setText(cfg.gemini_api_key)
        self.role_input.setText(cfg.target_role)
        self.resume_input.setPlainText(cfg.resume_summary)

        idx_src = self.audio_source_combo.findData(cfg.audio_source)
        if idx_src >= 0:
            self.audio_source_combo.setCurrentIndex(idx_src)

        idx_mode = self.listen_mode_combo.findData(cfg.listen_mode)
        if idx_mode >= 0:
            self.listen_mode_combo.setCurrentIndex(idx_mode)

        idx_stt = self.stt_combo.findData(cfg.stt_engine)
        if idx_stt >= 0:
            self.stt_combo.setCurrentIndex(idx_stt)

        self.set_opacity_value(cfg.clamped_opacity())

    def _on_save_clicked(self) -> None:
        self._config.gemini_api_key = self.api_key_input.text().strip()
        self._config.target_role = self.role_input.text().strip()
        self._config.resume_summary = self.resume_input.toPlainText().strip()
        self._config.audio_source = str(self.audio_source_combo.currentData())
        self._config.listen_mode = str(self.listen_mode_combo.currentData())
        self._config.stt_engine = str(self.stt_combo.currentData())
        self._config.opacity = self.opacity_slider.value() / 100.0
        self.settings_saved.emit(self._config)
