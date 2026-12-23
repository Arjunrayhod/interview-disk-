"""Dual audio capture (Windows WASAPI Loopback + Mic) and chunked STT."""

from __future__ import annotations

import threading
import time
from typing import Optional

import numpy as np
from PyQt6.QtCore import QObject, pyqtSignal

try:
    import pyaudiowpatch as pyaudio
except ImportError:  # pragma: no cover - fallback for non-Windows test environments
    pyaudio = None  # type: ignore[assignment]

try:
    import speech_recognition as sr
except ImportError:  # pragma: no cover
    sr = None  # type: ignore[assignment]

TARGET_SAMPLE_RATE = 16000
CHUNK_FRAMES = 1024
SPEECH_RMS_THRESHOLD = 0.014
MIN_UTTERANCE_SEC = 0.45
MAX_UTTERANCE_SEC = 25.0


def pcm_to_mono_16k(
    raw_bytes: bytes, src_rate: int, src_channels: int
) -> tuple[bytes, float]:
    """Convert raw 16-bit PCM to 16kHz mono PCM and return (bytes, normalized_rms)."""
    if not raw_bytes:
        return b"", 0.0

    samples = np.frombuffer(raw_bytes, dtype=np.int16)
    if samples.size == 0:
        return b"", 0.0

    if src_channels > 1:
        usable = (samples.size // src_channels) * src_channels
        if usable == 0:
            return b"", 0.0
        samples_f = samples[:usable].reshape(-1, src_channels).astype(np.float32).mean(axis=1)
    else:
        samples_f = samples.astype(np.float32)

    rms = float(np.sqrt(np.mean((samples_f / 32768.0) ** 2)))

    if src_rate != TARGET_SAMPLE_RATE and samples_f.size > 1:
        new_len = max(1, int(round(samples_f.size * TARGET_SAMPLE_RATE / src_rate)))
        old_idx = np.linspace(0.0, 1.0, num=samples_f.size, endpoint=False)
        new_idx = np.linspace(0.0, 1.0, num=new_len, endpoint=False)
        samples_f = np.interp(new_idx, old_idx, samples_f)

    mono_int16 = np.clip(samples_f, -32768, 32767).astype(np.int16)
    return mono_int16.tobytes(), min(1.0, rms * 6.0)


def find_wasapi_loopback_device(pa) -> dict:
    """Locate the WASAPI loopback device matching the default output speakers."""
    wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
    default_speakers = pa.get_device_info_by_index(wasapi_info["defaultOutputDevice"])

    if default_speakers.get("isLoopbackDevice", False):
        return default_speakers

    target_name = default_speakers.get("name", "")
    for loopback in pa.get_loopback_device_info_generator():
        if target_name and target_name in loopback.get("name", ""):
            return loopback

    # Fallback to first available loopback device
    for loopback in pa.get_loopback_device_info_generator():
        return loopback

    raise RuntimeError("No WASAPI loopback device found. Check Windows audio output.")


def list_audio_devices() -> dict[str, str]:
    """Return a summary of detected default WASAPI loopback and microphone devices."""
    info = {"system": "Unavailable", "mic": "Unavailable"}
    if pyaudio is None:
        return info
    pa = pyaudio.PyAudio()
    try:
        try:
            lb = find_wasapi_loopback_device(pa)
            info["system"] = lb.get("name", "Default Loopback")
        except Exception:
            pass
        try:
            mic = pa.get_default_input_device_info()
            info["mic"] = mic.get("name", "Default Microphone")
        except Exception:
            pass
    finally:
        pa.terminate()
    return info


class AudioCaptureWorker(QObject):
    """Background audio capture + VAD + Speech-to-Text worker."""

    level_updated = pyqtSignal(float)
    transcript_ready = pyqtSignal(str)
    status_changed = pyqtSignal(str)
    listening_state_changed = pyqtSignal(bool)
    error_occurred = pyqtSignal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._audio_source: str = "system"  # "system" | "mic"
        self._listen_mode: str = "manual"   # "manual" | "auto"
        self._silence_threshold_sec: float = 1.7
        self._stt_engine: str = "google"    # "google" | "faster-whisper"

        self._manual_recording = False
        self._manual_buffer: list[bytes] = []
        self._whisper_model = None

    def configure(
        self,
        audio_source: str,
        listen_mode: str,
        silence_threshold_sec: float = 1.7,
        stt_engine: str = "google",
    ) -> None:
        """Update capture settings; restarts stream if audio source changed."""
        with self._lock:
            source_changed = audio_source != self._audio_source
            mode_changed = listen_mode != self._listen_mode
            self._audio_source = audio_source
            self._listen_mode = listen_mode
            self._silence_threshold_sec = max(0.8, min(4.0, silence_threshold_sec))
            self._stt_engine = stt_engine

        if source_changed or (mode_changed and listen_mode == "auto"):
            self.restart_stream()
        elif mode_changed and listen_mode == "manual":
            self._manual_recording = False
            self.listening_state_changed.emit(False)
            self.status_changed.emit("Idle (Manual)")

    def start(self) -> None:
        """Start the background audio capture thread."""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._capture_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the background audio capture thread."""
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def restart_stream(self) -> None:
        self.stop()
        self.start()

    def toggle_manual_listen(self) -> bool:
        """Toggle manual recording on/off. Returns new recording state."""
        if self._listen_mode == "auto":
            # In auto mode, toggling switches to manual or forces flush
            with self._lock:
                self._listen_mode = "manual"
                self._manual_recording = False
            self.listening_state_changed.emit(False)
            self.status_changed.emit("Idle (Manual)")
            return False

        with self._lock:
            if not self._manual_recording:
                self._manual_buffer.clear()
                self._manual_recording = True
                src_label = "System" if self._audio_source == "system" else "Mic"
                self.listening_state_changed.emit(True)
                self.status_changed.emit(f"Listening ({src_label})...")
                return True
            else:
                self._manual_recording = False
                pcm_data = b"".join(self._manual_buffer)
                self._manual_buffer.clear()
                self.listening_state_changed.emit(False)
                self._dispatch_transcription(pcm_data)
                return False

    def _capture_loop(self) -> None:
        if pyaudio is None:
            self.error_occurred.emit(
                "pyaudiowpatch is not installed. Run: pip install pyaudiowpatch"
            )
            return

        pa = pyaudio.PyAudio()
        stream = None
        try:
            if self._audio_source == "system":
                dev = find_wasapi_loopback_device(pa)
            else:
                dev = pa.get_default_input_device_info()

            sample_rate = int(dev.get("defaultSampleRate", 48000))
            channels = max(1, int(dev.get("maxInputChannels", 2)))
            dev_index = int(dev["index"])

            stream = pa.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=sample_rate,
                input=True,
                input_device_index=dev_index,
                frames_per_buffer=CHUNK_FRAMES,
            )

            src_label = "System" if self._audio_source == "system" else "Mic"
            if self._listen_mode == "auto":
                self.status_changed.emit(f"Auto-Monitoring ({src_label})")
                self.listening_state_changed.emit(True)
            else:
                self.status_changed.emit(f"Ready ({src_label})")
                self.listening_state_changed.emit(False)

            auto_buffer: list[bytes] = []
            speech_active = False
            last_speech_time = 0.0
            utterance_start_time = 0.0

            while not self._stop_event.is_set():
                try:
                    raw = stream.read(CHUNK_FRAMES, exception_on_overflow=False)
                except Exception:
                    time.sleep(0.02)
                    continue

                mono_16k, level = pcm_to_mono_16k(raw, sample_rate, channels)
                self.level_updated.emit(level)

                if not mono_16k:
                    continue

                with self._lock:
                    mode = self._listen_mode
                    manual_active = self._manual_recording
                    silence_limit = self._silence_threshold_sec

                if mode == "manual":
                    if manual_active:
                        with self._lock:
                            self._manual_buffer.append(mono_16k)
                    continue

                # Auto-silence detection mode
                now = time.monotonic()
                raw_rms = level / 6.0
                if raw_rms >= SPEECH_RMS_THRESHOLD:
                    if not speech_active:
                        speech_active = True
                        utterance_start_time = now
                        self.status_changed.emit(f"Hearing speech ({src_label})...")
                    last_speech_time = now
                    auto_buffer.append(mono_16k)
                elif speech_active:
                    auto_buffer.append(mono_16k)
                    silent_for = now - last_speech_time
                    total_dur = now - utterance_start_time
                    if silent_for >= silence_limit or total_dur >= MAX_UTTERANCE_SEC:
                        pcm_data = b"".join(auto_buffer)
                        auto_buffer.clear()
                        speech_active = False
                        self._dispatch_transcription(pcm_data)
                        self.status_changed.emit(f"Auto-Monitoring ({src_label})")

        except Exception as exc:
            self.error_occurred.emit(f"Audio error: {exc}")
            self.status_changed.emit("Audio Error")
        finally:
            if stream is not None:
                try:
                    stream.stop_stream()
                    stream.close()
                except Exception:
                    pass
            pa.terminate()
            self.level_updated.emit(0.0)

    def _dispatch_transcription(self, pcm_16k_mono: bytes) -> None:
        duration_sec = len(pcm_16k_mono) / (TARGET_SAMPLE_RATE * 2)
        if duration_sec < MIN_UTTERANCE_SEC:
            self.status_changed.emit("Audio too short — ignored")
            return
        self.status_changed.emit("Transcribing...")
        threading.Thread(
            target=self._transcribe_worker, args=(pcm_16k_mono,), daemon=True
        ).start()

    def _transcribe_worker(self, pcm_16k_mono: bytes) -> None:
        try:
            if self._stt_engine == "faster-whisper":
                text = self._transcribe_faster_whisper(pcm_16k_mono)
            else:
                text = self._transcribe_google(pcm_16k_mono)

            cleaned = text.strip()
            if cleaned:
                self.transcript_ready.emit(cleaned)
            else:
                self.status_changed.emit("No speech detected")
        except Exception as exc:
            self.error_occurred.emit(f"STT error: {exc}")
            self.status_changed.emit("STT Error")

    @staticmethod
    def _transcribe_google(pcm_16k_mono: bytes) -> str:
        if sr is None:
            raise RuntimeError("SpeechRecognition is not installed.")
        recognizer = sr.Recognizer()
        audio_data = sr.AudioData(pcm_16k_mono, TARGET_SAMPLE_RATE, 2)
        try:
            return recognizer.recognize_google(audio_data)
        except sr.UnknownValueError:
            return ""
        except sr.RequestError as exc:
            raise RuntimeError(f"Google STT request failed: {exc}") from exc

    def _transcribe_faster_whisper(self, pcm_16k_mono: bytes) -> str:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError(
                "faster-whisper not installed; switch STT engine to Google in Settings."
            ) from exc

        if self._whisper_model is None:
            self._whisper_model = WhisperModel(
                "tiny.en", device="cpu", compute_type="int8"
            )
        audio_f32 = (
            np.frombuffer(pcm_16k_mono, dtype=np.int16).astype(np.float32) / 32768.0
        )
        segments, _ = self._whisper_model.transcribe(
            audio_f32, beam_size=1, vad_filter=True
        )
        return " ".join(seg.text.strip() for seg in segments)
