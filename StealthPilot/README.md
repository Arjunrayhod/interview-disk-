# StealthPilot — Undetectable Windows 11 AI Interview Copilot

**StealthPilot** is a lightweight, frameless Windows 11 desktop overlay powered by `PyQt6`, `pyaudiowpatch` (WASAPI Loopback), and `gemini-2.5-flash` streaming. It stays visible to you on your monitor while remaining **completely invisible** to screen-sharing apps (Zoom, Google Meet, Microsoft Teams, Discord, OBS) and Windows screenshots.

---

## Project Structure

```text
StealthPilot/
├── main.py                  # App entry point & PyQt6 initialization
├── core/
│   ├── stealth.py           # Windows API (WDA_EXCLUDEFROMCAPTURE, WS_EX_TOOLWINDOW)
│   ├── audio_capture.py     # WASAPI Loopback (pyaudiowpatch) + Mic + STT
│   ├── ai_engine.py         # Gemini 2.5 Flash streaming text & vision client
│   ├── hotkeys.py           # Global hotkey listener thread
│   └── config.py            # Local JSON config manager (API key, resume, opacity)
├── ui/
│   ├── overlay.py           # Main frameless stealth window & Markdown renderer
│   └── settings_panel.py    # Collapsible API key / Resume / Audio device settings
├── requirements.txt         # Pinned dependencies
├── build.bat                # PyInstaller single-file build script
└── README.md                # Setup, hotkeys, and stealth verification
```

---

## Setup & Running

1. **Install Python 3.11+** on Windows 11.
2. **Install dependencies:**
   ```powershell
   cd StealthPilot
   pip install -r requirements.txt
   ```
3. **Run StealthPilot:**
   ```powershell
   python main.py
   ```
4. **Configure Settings (`⚙` button):**
   - Paste your **Gemini API Key** (saved locally in `config.json`).
   - Set your **Target Role** and **Resume / Projects Summary**.
   - Choose **System Audio (Interviewer)** (default, works with headphones via WASAPI Loopback) or **Microphone (Self)**.
   - Choose **Manual** (`Ctrl+Shift+L`) or **Auto-Silence Detection** (triggers after 1.7s pause).

### Build Standalone `.exe`
Run `build.bat` to compile `dist\StealthPilot.exe`.

---

## Global Hotkeys (Zero Mouse Needed)

| Hotkey | Action |
| :--- | :--- |
| `Ctrl + Shift + H` | Instantly **Hide / Show** overlay |
| `Ctrl + Shift + L` | **Start / Stop** listening & generate answer |
| `Ctrl + Shift + R` | **Read Entire Screen & Answer** (all visible text, prompts, docs, errors) |
| `Ctrl + Shift + S` | **Screen Vision Solve** (captures primary monitor for coding/MCQ) |
| `Ctrl + Shift + C` | **Clear** current answer |
| `Ctrl + Shift + Up` | **Increase** overlay opacity (+5%) |
| `Ctrl + Shift + Down` | **Decrease** overlay opacity (-5%) |

---

## Stealth Verification Steps (Windows 11)

1. **Top-Bar Indicator:** Verify the top-left badge reads **`● Stealth Active`** in green (confirms `SetWindowDisplayAffinity(hwnd, 0x00000011)` returned non-zero).
2. **Screenshot Test:** Press **`Win + Shift + S`** (Snipping Tool) or **`PrtScn`** while StealthPilot is open on your screen. The captured screenshot should show your desktop/browser *behind* StealthPilot with **no trace of the overlay**.
3. **Taskbar & Alt+Tab Test:** Confirm StealthPilot does **not** appear in the Windows Taskbar or `Alt + Tab` switcher (`WS_EX_TOOLWINDOW` applied).
4. **Screen-Share Test:** Start a test Zoom / Google Meet / OBS Display Capture session and share your entire screen — the overlay will remain invisible to viewers and window-picker lists.
