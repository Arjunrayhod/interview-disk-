"""Gemini 2.5 Flash streaming text & screen vision engine for StealthPilot."""

from __future__ import annotations

import io
import threading
from typing import Optional

from PyQt6.QtCore import QObject, pyqtSignal

try:
    from google import genai
    from google.genai import types
except ImportError:  # pragma: no cover
    genai = None  # type: ignore[assignment]
    types = None  # type: ignore[assignment]

try:
    import mss
    from PIL import Image
except ImportError:  # pragma: no cover
    mss = None  # type: ignore[assignment]
    Image = None  # type: ignore[assignment]

GEMINI_MODEL = "gemini-3.5-flash-lite"


def build_system_prompt(target_role: str, resume_summary: str) -> str:
    """Build the interviewer-copilot system instruction."""
    role = target_role.strip() or "Software / Cloud Engineer"
    resume_block = (
        f"\nCandidate Background & Projects (GROUND TRUTH — DO NOT INVENT ANYTHING OUTSIDE THIS):\n"
        f"{resume_summary.strip()}\n"
        if resume_summary.strip()
        else ""
    )
    return (
        f"You are an undetectable real-time interview copilot assisting a candidate "
        f"interviewing for: {role}.{resume_block}\n"
        "Strict Output Rules:\n"
        "1. NEVER use robotic intros or filler (no 'Sure', 'Great question', "
        "'Here is the answer', 'Certainly'). Start immediately with the substance.\n"
        "2. Speak naturally in first-person ('I', 'my') in simple, clear, easy-to-speak English.\n"
        "3. STRICT GROUNDING: For personal or background questions (like 'Tell me about yourself', "
        "'What are your projects?', 'Why should we hire you?'), ONLY use the candidate's actual "
        "education, internships, projects, and skills listed above. NEVER invent fake seniority "
        "or unmentioned tools (e.g., Kubernetes, Terraform, microservices) if not in their background.\n"
        "4. Format as **3–4 crisp, glanceable bullet points** with **bold keywords** "
        "so the candidate can scan and speak naturally in 2 seconds without breaking eye contact.\n"
        "5. Include clean, minimal code blocks ONLY when asked a coding, SQL, "
        "CLI, or technical implementation question."
    )


def build_vision_prompt(target_role: str, resume_summary: str) -> str:
    """Build the prompt for solving on-screen coding/MCQ questions."""
    role = target_role.strip() or "Senior Software Engineer"
    return (
        f"You are assisting a candidate for {role}. "
        "Analyze the captured screenshot of their primary monitor and identify the "
        "coding problem, system design prompt, or multiple-choice question.\n"
        "Strict Output Rules:\n"
        "- No intro filler.\n"
        "- If **MCQ**: State the **exact correct option** first, followed by a 1-2 bullet justification.\n"
        "- If **Coding Problem**: Briefly state the **optimal approach** in 2 bullets, "
        "provide the **clean optimal code**, and finish with **Time & Space Complexity**."
    )


def build_full_screen_read_prompt(
    target_role: str, resume_summary: str, user_prompt: str = ""
) -> str:
    """Build the prompt for reading the entire screen and answering everything visible."""
    role = target_role.strip() or "Senior Software Engineer"
    resume_block = (
        f"\nCandidate Background & Projects:\n{resume_summary.strip()}\n"
        if resume_summary.strip()
        else ""
    )
    extra = (
        f"\nSpecific User Request: {user_prompt.strip()}\n"
        if user_prompt.strip()
        else ""
    )
    return (
        f"You are an undetectable real-time AI copilot assisting a candidate for: {role}."
        f"{resume_block}{extra}\n"
        "Read ALL visible content across the entire captured screen (questions, "
        "interview prompts, chat messages, documents, slides, terminal errors, or code).\n"
        "Strict Output Rules:\n"
        "- No robotic intros or filler.\n"
        "- Identify the main question, task, or context visible on the screen.\n"
        "- Provide a direct, natural answer in **3–4 crisp, glanceable bullet points** "
        "with **bold keywords** so the candidate can read it in 2 seconds.\n"
        "- Include clean code, commands, or exact answers if the screen shows a "
        "technical problem, error, or multiple-choice question."
    )


class GeminiEngine(QObject):
    """Thread-safe streaming client for Gemini 2.5 Flash."""

    response_started = pyqtSignal()
    chunk_received = pyqtSignal(str)
    response_finished = pyqtSignal()
    error_occurred = pyqtSignal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._request_id = 0
        self._api_key = ""
        self._target_role = ""
        self._resume_summary = ""
        self._client = None

    def configure(self, api_key: str, target_role: str, resume_summary: str) -> None:
        with self._lock:
            key_changed = api_key.strip() != self._api_key
            self._api_key = api_key.strip()
            self._target_role = target_role
            self._resume_summary = resume_summary
            if key_changed:
                self._client = None

    def _get_client(self):
        if genai is None:
            raise RuntimeError("google-genai is not installed. Run: pip install google-genai")
        if not self._api_key:
            raise ValueError(
                "Gemini API Key is not set. Open Settings (gear icon) to add your key."
            )
        if self._client is None:
            self._client = genai.Client(api_key=self._api_key)
        return self._client

    def cancel_active(self) -> None:
        with self._lock:
            self._request_id += 1

    def ask_text(self, question: str) -> None:
        """Stream an interview answer for a transcribed or typed question."""
        cleaned = question.strip()
        if not cleaned:
            return
        with self._lock:
            self._request_id += 1
            req_id = self._request_id
            role = self._target_role
            resume = self._resume_summary

        threading.Thread(
            target=self._stream_text_worker,
            args=(req_id, cleaned, role, resume),
            daemon=True,
        ).start()

    def solve_screen(self) -> None:
        """Capture the primary monitor and stream the optimal solution."""
        with self._lock:
            self._request_id += 1
            req_id = self._request_id
            role = self._target_role
            resume = self._resume_summary

        threading.Thread(
            target=self._stream_vision_worker,
            args=(req_id, role, resume, False, ""),
            daemon=True,
        ).start()

    def read_full_screen(self, user_prompt: str = "") -> None:
        """Capture the entire virtual screen, read all visible content, and stream an answer."""
        with self._lock:
            self._request_id += 1
            req_id = self._request_id
            role = self._target_role
            resume = self._resume_summary

        threading.Thread(
            target=self._stream_vision_worker,
            args=(req_id, role, resume, True, user_prompt),
            daemon=True,
        ).start()

    def _is_current(self, req_id: int) -> bool:
        with self._lock:
            return req_id == self._request_id

    def _stream_text_worker(
        self, req_id: int, question: str, role: str, resume: str
    ) -> None:
        try:
            client = self._get_client()
            sys_prompt = build_system_prompt(role, resume)
            if not self._is_current(req_id):
                return

            self.response_started.emit()
            stream = client.models.generate_content_stream(
                model=GEMINI_MODEL,
                contents=question,
                config=types.GenerateContentConfig(
                    system_instruction=sys_prompt,
                    temperature=0.4,
                ),
            )
            for chunk in stream:
                if not self._is_current(req_id):
                    return
                text = getattr(chunk, "text", None)
                if text:
                    self.chunk_received.emit(text)

            if self._is_current(req_id):
                self.response_finished.emit()
        except Exception as exc:
            if self._is_current(req_id):
                self.error_occurred.emit(str(exc))

    def _stream_vision_worker(
        self,
        req_id: int,
        role: str,
        resume: str,
        full_screen: bool = False,
        user_prompt: str = "",
    ) -> None:
        try:
            if mss is None or Image is None:
                raise RuntimeError("mss and Pillow are required for Screen Vision.")
            client = self._get_client()

            with mss.mss() as sct:
                if full_screen:
                    monitor = sct.monitors[0]  # Entire virtual desktop (all monitors)
                else:
                    monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
                raw_shot = sct.grab(monitor)
                img = Image.frombytes(
                    "RGB", raw_shot.size, raw_shot.bgra, "raw", "BGRX"
                )
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                png_bytes = buf.getvalue()

            if not self._is_current(req_id):
                return

            self.response_started.emit()
            if full_screen:
                prompt = build_full_screen_read_prompt(role, resume, user_prompt)
            else:
                prompt = build_vision_prompt(role, resume)
            image_part = types.Part.from_bytes(data=png_bytes, mime_type="image/png")

            stream = client.models.generate_content_stream(
                model=GEMINI_MODEL,
                contents=[image_part, prompt],
                config=types.GenerateContentConfig(temperature=0.25),
            )
            for chunk in stream:
                if not self._is_current(req_id):
                    return
                text = getattr(chunk, "text", None)
                if text:
                    self.chunk_received.emit(text)

            if self._is_current(req_id):
                self.response_finished.emit()
        except Exception as exc:
            if self._is_current(req_id):
                self.error_occurred.emit(str(exc))
