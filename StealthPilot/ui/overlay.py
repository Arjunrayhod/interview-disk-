"""Main frameless dark glassmorphic StealthPilot overlay window."""

from __future__ import annotations

import html
import re
from collections import deque
from typing import Optional

from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QTextOption
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizeGrip,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

try:
    import markdown as md_lib
except ImportError:  # pragma: no cover
    md_lib = None  # type: ignore[assignment]

from core.ai_engine import GeminiEngine
from core.audio_capture import AudioCaptureWorker
from core.config import AppConfig, ConfigManager
from core.hotkeys import GlobalHotkeyManager
from core.stealth import apply_window_stealth
from ui.settings_panel import SettingsPanel

ANSWER_CSS = """
<style>
body, p, li, ul, ol, td, th, div, span {
    color: #F1F3F5;
    font-family: 'Segoe UI', sans-serif;
    font-size: 14px;
    line-height: 1.55;
}
body {
    margin: 0;
    padding: 0;
}
h1, h2, h3 {
    color: #00E676;
    font-size: 14px;
    margin: 8px 0 4px 0;
}
p {
    margin: 4px 0 8px 0;
}
ul, ol {
    margin: 4px 0 8px 0;
    padding-left: 18px;
}
li {
    margin-bottom: 5px;
}
strong {
    color: #FFFFFF;
    font-weight: 700;
}
code {
    background-color: #1E2029;
    color: #79FFB8;
    font-family: 'Cascadia Code', 'Consolas', monospace;
    font-size: 12.5px;
    padding: 1px 4px;
    border-radius: 3px;
}
pre {
    background-color: #16181F;
    border: 1px solid #2A2D3A;
    border-radius: 8px;
    padding: 10px 12px;
    margin: 8px 0;
    font-family: 'Cascadia Code', 'Consolas', monospace;
    font-size: 12px;
    color: #D6DEEB;
    white-space: pre-wrap;
}
</style>
"""


def render_markdown_html(text: str) -> str:
    """Convert Markdown text into dark-themed HTML for QTextBrowser."""
    if not text.strip():
        return (
            f"{ANSWER_CSS}"
            "<p style='color:#6C727F;'>"
            "Press <b>Ctrl+Shift+L</b> to listen to the interviewer, "
            "<b>Ctrl+Shift+R</b> to read the entire screen &amp; answer, "
            "<b>Ctrl+Shift+S</b> to solve a coding/MCQ screen, "
            "or type a question below."
            "</p>"
        )

    if md_lib is not None:
        body = md_lib.markdown(
            text, extensions=["fenced_code", "tables", "nl2br"]
        )
    else:
        escaped = html.escape(text)
        escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
        body = f"<p>{escaped.replace(chr(10), '<br>')}</p>"

    return f"{ANSWER_CSS}{body}"


class AudioWaveformBar(QWidget):
    """Compact live audio level/waveform visualizer."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(68, 18)
        self._bars: deque[float] = deque([0.05] * 14, maxlen=14)
        self._active = False

    def push_level(self, level: float) -> None:
        self._bars.append(max(0.06, min(1.0, level)))
        self.update()

    def set_active(self, active: bool) -> None:
        self._active = active
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        h = self.height()
        count = len(self._bars)
        bar_w = 3
        gap = max(1, (w - count * bar_w) // max(1, count - 1))

        active_color = QColor("#00E676") if self._active else QColor("#565C6B")
        for idx, val in enumerate(self._bars):
            bar_h = max(3, int(val * (h - 2)))
            x = idx * (bar_w + gap)
            y = (h - bar_h) // 2
            painter.setBrush(active_color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(x, y, bar_w, bar_h, 1.5, 1.5)


class StealthOverlayWindow(QWidget):
    """Frameless, always-on-top, screen-share-invisible interview copilot UI."""

    def __init__(self, config_manager: ConfigManager) -> None:
        super().__init__()
        self.config_manager = config_manager
        self.config: AppConfig = config_manager.config

        self._drag_pos: Optional[QPoint] = None
        self._answer_buffer: str = ""
        self._is_streaming: bool = False

        # Core workers
        self.audio_worker = AudioCaptureWorker(self)
        self.ai_engine = GeminiEngine(self)
        self.hotkey_manager = GlobalHotkeyManager(self)

        self._setup_window_flags()
        self._build_ui()
        self._wire_signals()
        self._apply_config_to_workers()

        # Apply Windows stealth immediately on creation
        self._enforce_stealth()

        # Start background audio & global hotkeys
        self.audio_worker.start()
        self.hotkey_manager.start()

    def _setup_window_flags(self) -> None:
        self.setWindowTitle("StealthPilot")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFont(QFont("Segoe UI", 10))
        self.resize(max(480, self.config.window_width), max(420, self.config.window_height))
        self.setMinimumSize(480, 420)
        self.setWindowOpacity(self.config.clamped_opacity())

    def _build_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        self.root_frame = QFrame()
        self.root_frame.setObjectName("RootContainer")
        self.root_frame.setStyleSheet(
            """
            QFrame#RootContainer {
                background-color: rgba(17, 17, 20, 240);
                border: 1px solid rgba(255, 255, 255, 0.11);
                border-radius: 14px;
            }
            """
        )
        outer_layout.addWidget(self.root_frame)

        main_layout = QVBoxLayout(self.root_frame)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ── Top Bar (Draggable) ──
        self.top_bar = QFrame()
        self.top_bar.setObjectName("TopBar")
        self.top_bar.setFixedHeight(44)
        self.top_bar.setStyleSheet(
            """
            QFrame#TopBar {
                background-color: #1E1E24;
                border-top-left-radius: 14px;
                border-top-right-radius: 14px;
                border-bottom: 1px solid rgba(255, 255, 255, 0.07);
            }
            QPushButton.TopBtn {
                background-color: #272730;
                color: #D8DCE3;
                border: none;
                border-radius: 6px;
                padding: 4px 8px;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton.TopBtn:hover {
                background-color: #343440;
                color: #FFFFFF;
            }
            QPushButton#ListenBtn[listening="true"] {
                background-color: rgba(0, 230, 118, 0.22);
                color: #00E676;
                border: 1px solid #00E676;
            }
            QPushButton#CloseBtn:hover {
                background-color: #D32F2F;
                color: #FFFFFF;
            }
            """
        )
        top_layout = QHBoxLayout(self.top_bar)
        top_layout.setContentsMargins(12, 0, 10, 0)
        top_layout.setSpacing(6)

        self.stealth_badge = QLabel("● Stealth Active")
        self.stealth_badge.setStyleSheet(
            "color: #00E676; font-size: 11.5px; font-weight: 700;"
        )
        top_layout.addWidget(self.stealth_badge)

        top_layout.addStretch(1)

        self.waveform = AudioWaveformBar()
        top_layout.addWidget(self.waveform)

        self.listen_btn = QPushButton("Listen")
        self.listen_btn.setObjectName("ListenBtn")
        self.listen_btn.setProperty("class", "TopBtn")
        self.listen_btn.setProperty("listening", False)
        self.listen_btn.setToolTip("Start / Stop Listening (Ctrl+Shift+L)")
        self.listen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.listen_btn.clicked.connect(self.on_toggle_listen)
        top_layout.addWidget(self.listen_btn)

        self.screen_btn = QPushButton("Solve")
        self.screen_btn.setProperty("class", "TopBtn")
        self.screen_btn.setToolTip("Capture Screen & Solve Coding/MCQ (Ctrl+Shift+S)")
        self.screen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.screen_btn.clicked.connect(self.on_screen_solve)
        top_layout.addWidget(self.screen_btn)

        self.read_screen_btn = QPushButton("Read")
        self.read_screen_btn.setProperty("class", "TopBtn")
        self.read_screen_btn.setToolTip("Read Entire Screen & Answer (Ctrl+Shift+R)")
        self.read_screen_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.read_screen_btn.clicked.connect(self.on_read_full_screen)
        top_layout.addWidget(self.read_screen_btn)

        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setProperty("class", "TopBtn")
        self.clear_btn.setToolTip("Clear Answer (Ctrl+Shift+C)")
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.clicked.connect(self.on_clear)
        top_layout.addWidget(self.clear_btn)

        self.settings_btn = QPushButton("⚙")
        self.settings_btn.setProperty("class", "TopBtn")
        self.settings_btn.setFixedWidth(28)
        self.settings_btn.setToolTip("Toggle Settings Drawer")
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.clicked.connect(self._toggle_settings)
        top_layout.addWidget(self.settings_btn)

        self.hide_btn = QPushButton("—")
        self.hide_btn.setProperty("class", "TopBtn")
        self.hide_btn.setFixedWidth(26)
        self.hide_btn.setToolTip("Hide Overlay — press Ctrl+Shift+H to restore")
        self.hide_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hide_btn.clicked.connect(self.on_toggle_hide)
        top_layout.addWidget(self.hide_btn)

        self.close_btn = QPushButton("×")
        self.close_btn.setObjectName("CloseBtn")
        self.close_btn.setProperty("class", "TopBtn")
        self.close_btn.setFixedWidth(26)
        self.close_btn.setToolTip("Quit StealthPilot")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.close)
        top_layout.addWidget(self.close_btn)

        main_layout.addWidget(self.top_bar)

        # ── Status & Question Preview Strip ──
        status_strip = QFrame()
        status_strip.setStyleSheet(
            "background-color: #15151A; border-bottom: 1px solid rgba(255,255,255,0.05);"
        )
        status_layout = QHBoxLayout(status_strip)
        status_layout.setContentsMargins(12, 5, 12, 5)
        status_layout.setSpacing(8)

        self.status_label = QLabel("Ready")
        self.status_label.setStyleSheet("color: #9AA0AE; font-size: 11px;")
        status_layout.addWidget(self.status_label)

        status_layout.addStretch(1)

        self.source_pill = QLabel("System Audio")
        self.source_pill.setStyleSheet(
            "background-color: #23232C; color: #00E676; font-size: 10.5px; "
            "font-weight: 600; padding: 2px 7px; border-radius: 4px;"
        )
        self.source_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.source_pill.setToolTip("Click to quick-toggle System Audio / Microphone")
        self.source_pill.mousePressEvent = self._quick_toggle_audio_source  # type: ignore[method-assign]
        status_layout.addWidget(self.source_pill)

        main_layout.addWidget(status_strip)

        # ── Collapsible Settings Drawer ──
        self.settings_panel = SettingsPanel(self.config, self.root_frame)
        main_layout.addWidget(self.settings_panel)

        # ── Heard Question Preview ──
        self.question_banner = QLabel("")
        self.question_banner.setWordWrap(True)
        self.question_banner.setVisible(False)
        self.question_banner.setStyleSheet(
            "background-color: #191920; color: #B4BAC7; font-size: 12px; "
            "padding: 6px 12px; border-bottom: 1px solid rgba(255,255,255,0.05);"
        )
        main_layout.addWidget(self.question_banner)

        # ── Scrollable Markdown Answer Box ──
        self.answer_view = QTextBrowser()
        self.answer_view.setOpenExternalLinks(True)
        self.answer_view.setFrameShape(QFrame.Shape.NoFrame)
        self.answer_view.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.answer_view.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.answer_view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.answer_view.document().setDocumentMargin(12)
        self.answer_view.setStyleSheet(
            """
            QTextBrowser {
                background-color: transparent;
                color: #E8EAED;
                selection-background-color: rgba(0, 230, 118, 0.35);
            }
            QScrollBar:vertical {
                background: transparent;
                width: 6px;
                margin: 4px 2px;
            }
            QScrollBar::handle:vertical {
                background: rgba(255, 255, 255, 0.16);
                border-radius: 3px;
                min-height: 24px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
            """
        )
        self.answer_view.setHtml(render_markdown_html(""))
        main_layout.addWidget(self.answer_view, 1)

        # ── Bottom Quick-Ask Input + Resize Grip ──
        bottom_bar = QFrame()
        bottom_bar.setStyleSheet(
            "background-color: #16161B; border-bottom-left-radius: 14px; "
            "border-bottom-right-radius: 14px; border-top: 1px solid rgba(255,255,255,0.06);"
        )
        bottom_layout = QHBoxLayout(bottom_bar)
        bottom_layout.setContentsMargins(10, 7, 4, 7)
        bottom_layout.setSpacing(6)

        self.quick_input = QLineEdit()
        self.quick_input.setPlaceholderText(
            "Type a question silently and press Enter..."
        )
        self.quick_input.setStyleSheet(
            """
            QLineEdit {
                background-color: #111114;
                color: #F1F3F5;
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 7px;
                padding: 6px 10px;
                font-size: 12.5px;
            }
            QLineEdit:focus {
                border: 1px solid #00E676;
            }
            """
        )
        self.quick_input.returnPressed.connect(self._on_quick_ask)
        bottom_layout.addWidget(self.quick_input, 1)

        self.send_btn = QPushButton("Ask")
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.setStyleSheet(
            """
            QPushButton {
                background-color: #00E676;
                color: #111114;
                font-weight: 700;
                font-size: 12px;
                border-radius: 7px;
                padding: 6px 12px;
            }
            QPushButton:hover {
                background-color: #26FF93;
            }
            """
        )
        self.send_btn.clicked.connect(self._on_quick_ask)
        bottom_layout.addWidget(self.send_btn)

        self.size_grip = QSizeGrip(bottom_bar)
        self.size_grip.setFixedSize(14, 14)
        bottom_layout.addWidget(
            self.size_grip, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom
        )

        main_layout.addWidget(bottom_bar)

    def _wire_signals(self) -> None:
        # Settings
        self.settings_panel.settings_saved.connect(self._on_settings_saved)
        self.settings_panel.opacity_preview.connect(self.setWindowOpacity)

        # Audio
        self.audio_worker.level_updated.connect(self.waveform.push_level)
        self.audio_worker.listening_state_changed.connect(self._on_listening_state)
        self.audio_worker.status_changed.connect(self.status_label.setText)
        self.audio_worker.transcript_ready.connect(self._on_transcript_ready)
        self.audio_worker.error_occurred.connect(self._show_error)

        # Gemini AI
        self.ai_engine.response_started.connect(self._on_ai_started)
        self.ai_engine.chunk_received.connect(self._on_ai_chunk)
        self.ai_engine.response_finished.connect(self._on_ai_finished)
        self.ai_engine.error_occurred.connect(self._show_error)

        # Global Hotkeys
        self.hotkey_manager.toggle_hide_requested.connect(self.on_toggle_hide)
        self.hotkey_manager.toggle_listen_requested.connect(self.on_toggle_listen)
        self.hotkey_manager.screen_solve_requested.connect(self.on_screen_solve)
        self.hotkey_manager.read_screen_requested.connect(self.on_read_full_screen)
        self.hotkey_manager.clear_requested.connect(self.on_clear)
        self.hotkey_manager.opacity_up_requested.connect(
            lambda: self._adjust_opacity(0.05)
        )
        self.hotkey_manager.opacity_down_requested.connect(
            lambda: self._adjust_opacity(-0.05)
        )
        self.hotkey_manager.error_occurred.connect(self._show_error)

    def _apply_config_to_workers(self) -> None:
        self.ai_engine.configure(
            self.config.gemini_api_key,
            self.config.target_role,
            self.config.resume_summary,
        )
        self.audio_worker.configure(
            self.config.audio_source,
            self.config.listen_mode,
            self.config.silence_threshold_sec,
            self.config.stt_engine,
        )
        self._update_source_pill()

    def _update_source_pill(self) -> None:
        src = "System Audio" if self.config.audio_source == "system" else "Microphone"
        mode = "Auto" if self.config.listen_mode == "auto" else "Manual"
        self.source_pill.setText(f"{src} · {mode}")

    def _enforce_stealth(self) -> None:
        hwnd = int(self.winId())
        status = apply_window_stealth(hwnd)
        if status.is_active:
            self.stealth_badge.setText("● Stealth Active")
            self.stealth_badge.setStyleSheet(
                "color: #00E676; font-size: 11.5px; font-weight: 700;"
            )
            self.stealth_badge.setToolTip(
                "WDA_EXCLUDEFROMCAPTURE + WS_EX_TOOLWINDOW active"
            )
        else:
            self.stealth_badge.setText("● Stealth Inactive")
            self.stealth_badge.setStyleSheet(
                "color: #FF5252; font-size: 11.5px; font-weight: 700;"
            )
            self.stealth_badge.setToolTip(status.error_message or "Stealth API failed")

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self._enforce_stealth)

    # ── Top Bar Dragging ──
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            if self.top_bar.geometry().contains(event.position().toPoint()):
                self._drag_pos = (
                    event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                )
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    # ── Actions ──
    def on_toggle_hide(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()
            self.activateWindow()
            self._enforce_stealth()

    def on_toggle_listen(self) -> None:
        self.audio_worker.toggle_manual_listen()

    def on_screen_solve(self) -> None:
        self.question_banner.setText("Screen Vision: Capturing primary monitor...")
        self.question_banner.setVisible(True)
        self.status_label.setText("Capturing & solving screen...")
        self.ai_engine.solve_screen()

    def on_read_full_screen(self) -> None:
        user_prompt = self.quick_input.text().strip()
        if user_prompt:
            self.quick_input.clear()
            self.question_banner.setText(f"Full Screen Read ({user_prompt})")
        else:
            self.question_banner.setText("Full Screen Read: Reading entire screen...")
        self.question_banner.setVisible(True)
        self.status_label.setText("Reading full screen...")
        self.ai_engine.read_full_screen(user_prompt)

    def on_clear(self) -> None:
        self.ai_engine.cancel_active()
        self._answer_buffer = ""
        self.question_banner.setVisible(False)
        self.question_banner.setText("")
        self.answer_view.setHtml(render_markdown_html(""))
        self.status_label.setText("Cleared")

    def _toggle_settings(self) -> None:
        self.settings_panel.setVisible(not self.settings_panel.isVisible())

    def _quick_toggle_audio_source(self, _event) -> None:
        self.config.audio_source = (
            "mic" if self.config.audio_source == "system" else "system"
        )
        self.config_manager.save(self.config)
        self.settings_panel.load_from_config(self.config)
        self._apply_config_to_workers()

    def _on_settings_saved(self, new_cfg: AppConfig) -> None:
        self.config = new_cfg
        self.config_manager.save(self.config)
        self.setWindowOpacity(self.config.clamped_opacity())
        self._apply_config_to_workers()
        self.settings_panel.setVisible(False)
        self.status_label.setText("Settings saved")

    def _adjust_opacity(self, delta: float) -> None:
        self.config.opacity = max(0.30, min(1.00, self.config.opacity + delta))
        self.setWindowOpacity(self.config.opacity)
        self.settings_panel.set_opacity_value(self.config.opacity)
        self.config_manager.save(self.config)
        self.status_label.setText(f"Opacity: {int(round(self.config.opacity * 100))}%")

    def _on_listening_state(self, is_listening: bool) -> None:
        self.waveform.set_active(is_listening)
        self.listen_btn.setProperty("listening", is_listening)
        self.listen_btn.setText("Stop" if is_listening else "Listen")
        self.listen_btn.style().unpolish(self.listen_btn)
        self.listen_btn.style().polish(self.listen_btn)

    def _on_transcript_ready(self, text: str) -> None:
        self.question_banner.setText(f"Heard: {text}")
        self.question_banner.setVisible(True)
        self.ai_engine.ask_text(text)

    def _on_quick_ask(self) -> None:
        text = self.quick_input.text().strip()
        if not text:
            return
        self.quick_input.clear()
        self.question_banner.setText(f"Asked: {text}")
        self.question_banner.setVisible(True)
        self.ai_engine.ask_text(text)

    def _on_ai_started(self) -> None:
        self._is_streaming = True
        self._answer_buffer = ""
        self.status_label.setText("Streaming Gemini 3.5 Flash Lite...")
        self.answer_view.setHtml(render_markdown_html("_Thinking..._"))

    def _on_ai_chunk(self, chunk: str) -> None:
        self._answer_buffer += chunk
        sb = self.answer_view.verticalScrollBar()
        at_bottom = sb.value() >= sb.maximum() - 30
        self.answer_view.setHtml(render_markdown_html(self._answer_buffer))
        if at_bottom:
            QTimer.singleShot(0, lambda: sb.setValue(sb.maximum()))

    def _on_ai_finished(self) -> None:
        self._is_streaming = False
        sb = self.answer_view.verticalScrollBar()
        at_bottom = sb.value() >= sb.maximum() - 30
        self.answer_view.setHtml(render_markdown_html(self._answer_buffer))
        if at_bottom:
            QTimer.singleShot(0, lambda: sb.setValue(sb.maximum()))
        self.status_label.setText("Done")

    def _show_error(self, message: str) -> None:
        self.status_label.setText("Error")
        err_md = f"**Error:** `{message}`"
        self.answer_view.setHtml(render_markdown_html(err_md))

    def closeEvent(self, event) -> None:  # noqa: N802
        # Reload latest config.json so external edits are not overwritten on exit
        latest = self.config_manager.load()
        latest.window_width = self.width()
        latest.window_height = self.height()
        self.config_manager.save(latest)
        self.hotkey_manager.stop()
        self.audio_worker.stop()
        super().closeEvent(event)
        QApplication.quit()
