# FAL — Fun Assistant Land

A tactile, matte-engineered Dynamic Island desktop utility for Windows 11, built with Python and PyQt6.

FAL anchors quietly at the top-center of your display (`210 x 36 px` collapsed, `540 x 250 px` expanded) and provides instant, zero-clutter access to your daily agenda, clipboard history, live prayer schedule with an animated solar arc, system telemetry, media playback controls, drag-and-drop file shelf, JARVIS AI bridge, and a standalone macOS-inspired settings window.

---

## Design System

FAL follows a strict **Matte Carbon** interface discipline inspired by hardware utilities and precision desktop tools—eliminating decorative gradients, heavy blur, and visual noise.

| Token | Hex | Role |
| :--- | :--- | :--- |
| Surface Base | `#0B0C0E` | Outer island shell and primary canvas |
| Surface Elevated | `#14161A` | Inner cards, active dock tabs, and controls |
| Hairline Border | `#242730` | Crisp 1px structural dividers |
| Text Primary | `#F4F5F7` | Headlines, active labels, and tabular clocks |
| Text Secondary | `#8B919E` | Metadata, timestamps, and inactive states |
| Accent | `#22C55E` | Active states, live indicators, and toggles |

---

## Core Modules

| Module | Description |
| :--- | :--- |
| **Agenda & Clipboard** | Interactive monthly calendar paired with a persistent checklist (`tasks_fal.json`) and a 5-item clipboard history with one-click copy. |
| **Prayer Times & Solar Arc** | Live 5-time prayer schedule with countdown and an animated semi-circular `SolarArcWidget` tracking the sun from Fajr to Maghrib and the moon overnight. |
| **Tools & Telemetry** | Real-time CPU and RAM utilization alongside a built-in Pomodoro focus timer (`25m`, `5m`, `Reset`). |
| **Media Controller** | Windows media session integration for Spotify, YouTube, and browsers with transport controls and a reactive audio equalizer. |
| **Drop Shelf** | Temporary drag-and-drop file staging area for fast transfers into WhatsApp Web, email clients, or other apps. |
| **JARVIS Bridge** | Local socket/HTTP bridge (`fal_bridge.py`) displaying live voice assistant state and a quick text-command input. |
| **Dojutsu Idle Mode** | Custom vector-rendered animated eyes (Eternal Mangekyo Sharingan and 6-Tomoe Rinnegan) centered cleanly in the idle pill with zero surrounding indicators. |
| **macOS Settings Window** | Standalone `820 x 560 px` frameless window (`settings_window.py`) featuring custom macOS traffic-light controls, search filtering, and live persistence (`config_fal.json`). |

---

## Project Structure

```text
FAL/
├── main.py                 # Application entry point and system tray controller
├── island_ui.py            # Dynamic Island UI, SolarArcWidget, Dojutsu renderer, and tabs
├── settings_window.py      # Standalone macOS-style Settings window
├── fal_bridge.py           # Local IPC bridge for JARVIS integration
├── media_service.py        # Windows GSMTC media watcher and transport controls
├── prayer_service.py       # Prayer schedule fetcher, city lookup, and countdown logic
├── config_fal.json         # User preferences persistence
├── tasks_fal.json          # Agenda checklist persistence
├── DESIGN_SYSTEM.md        # Visual architecture specification
├── JALANKAN_FAL.bat        # Console launcher
├── Mulai_FAL.vbs           # Silent background launcher (pythonw)
└── assets/                 # Reference visual assets
```

---

## Requirements

- **OS:** Windows 11 (x64)
- **Python:** 3.10 or higher (tested on Python 3.12)
- **Dependencies:**
  - `PyQt6`
  - `psutil`
  - `winsdk` / `winrt` (optional, for Windows media session metadata)

Install core dependencies:

```bash
pip install PyQt6 psutil
```

---

## Running FAL

### Direct Launch (Development)

```bash
python main.py
```

### Silent Background Launch (Windows)

Run `Mulai_FAL.vbs` (or enable **Start with Windows** inside the Settings window) to launch FAL silently via `pythonw.exe` without a console window.

---

## Verification

Run the automated test suite to verify UI initialization, state morphing, and settings integration:

```bash
python test_fal_suite.py
```

---

## License

Private personal project by Muhammad Faari Akbar.
