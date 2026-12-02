<p align="center">
  <img src="docs/assets/fal-logo-3d.jpg" alt="FAL Official 3D Brand Logo" width="132" />
</p>

# FAL — Fun Assistant Land

<p align="left">
  <a href="https://github.com/faarimuhammad2502/FAL-notch/archive/refs/heads/main.zip">
    <img src="https://img.shields.io/badge/Download_for_Windows_11_(x64)-0284C7?style=for-the-badge&logo=windows11&logoColor=white" alt="Download FAL for Windows 11 (x64)" />
  </a>
  <img src="https://img.shields.io/badge/macOS_%26_Linux-Coming_Soon-1E293B?style=for-the-badge" alt="macOS and Linux Coming Soon" />
</p>

> **Package Size & Footprint:** Source download `~12.5 MB` (ZIP) &bull; Runtime RAM `~140–165 MB` (`fal_backend.py` ~60 MB + Electron GPU Notch ~80–105 MB).

A GPU-accelerated Dynamic Island desktop utility for Windows 11, powered by an **Electron 33** compositing shell and a **Python** local backend (`127.0.0.1:5056`).

FAL anchors cleanly to the top-center display bezel with concave hardware ears (`244 x 38 px` idle, `560 x 274 px` expanded on cursor hover, or Floating Dynamic Island mode) and provides instant access to your daily agenda, clipboard history, live prayer schedule with an animated Solar Arc horizon, Windows GSMTC media playback with synced LRCLIB lyrics, hydration telemetry, drag-and-drop file staging, a reactive 3D Cyber-Kitsune companion, and a standalone macOS-styled Settings window. *(Coming Soon: JARVIS Voice Assistant integration.)*

![FAL Notch Hero with 3D Cyber-Kitsune Mascot](docs/assets/fal-hero-kitsune.png)

---

## Official 3D Mascot: Cyber-Kitsune

FAL features **Cyber-Kitsune**, a sculpted 3D Deep Navy cybernetic fox mascot built directly into the top bezel companion slot. Rendered with matte anodized Deep Navy armor, brushed metallic trim, glowing `#38BDF8` inner ears, and a glossy obsidian visor (`#03060C`), Cyber-Kitsune responds dynamically to workspace state:

![Cyber-Kitsune 3D Mascot Render](docs/assets/kitsune-3d-mascot.jpg)

### Switchable 3D Micro-Companions

Inside **FAL Settings**, switch the animated `25 x 25 px` top-bezel companion between Cyber-Kitsune and four additional studio-rendered 3D companions (plus Dojutsu HUD):

| Cyber-Kitsune 3D (Primary) | Kuro-Neko 3D | Aegis-Owl 3D | Mini-Bot 3D | Pulse-Orb 3D |
| :---: | :---: | :---: | :---: | :---: |
| <img src="docs/assets/kitsune-3d-mascot.jpg" width="110" alt="Cyber-Kitsune 3D" /> | <img src="docs/assets/mascot-kuro-neko-3d.jpg" width="110" alt="Kuro-Neko 3D" /> | <img src="docs/assets/mascot-aegis-owl-3d.jpg" width="110" alt="Aegis-Owl 3D" /> | <img src="docs/assets/mascot-mini-bot-3d.jpg" width="110" alt="Mini-Bot 3D" /> | <img src="docs/assets/mascot-pulse-orb-3d.jpg" width="110" alt="Pulse-Orb 3D" /> |

- **Cursor Focus Tracking:** Eyes follow pointer movement cleanly inside the visor.
- **Natural Blink & Breathing:** Organic idle blink cycle paired with subtle vertical hover kinematics.
- **Battery & Mood Expressions:** Automatically shifts into curved happy eyes (`MOOD: CHARGING HAPPY`) when AC power is connected or interaction mode triggers.
- **Dojutsu Idle Companion Option:** Switchable inside Settings between Clock & Battery, Cyber-Kitsune 3D, Eternal Mangekyo Sharingan, and 6-Tomoe Rinnegan HUD modes.

![3D Cyber-Kitsune Mascot and Standalone macOS Settings Window](docs/assets/fal-mascot-settings.png)

---

## 3D Feature Showcase

### 60 FPS Hover Reveal & Today Workspace

Spring-eased bezel dropdown reveals a monthly calendar paired with a persistent task list (`tasks_fal.json`) and a 5-slot clipboard manager with one-click copy.

![60 FPS Hover Reveal and Today Dashboard](docs/assets/fal-feature-today.png)

### Prayer Times & Real-Time Solar Arc

Resolves local 5-time prayer schedules automatically by city (`prayer_service.py`) and animates a live semicircular Solar Arc showing sun progression from Subuh to Maghrib, transitioning to a crescent moon overnight.

![Live Prayer Schedule and Animated Solar Arc](docs/assets/fal-feature-prayer.png)

### Windows Media Integration & Synced LRCLIB Lyrics

Captures active playback metadata and timeline progress from Spotify, YouTube, and browsers via Windows GSMTC (`media_service.py`), fetches timed LRC lyrics via LRCLIB, supports manual lyric search (`Cari Lirik`), and includes live `-0.5s` / `+0.5s` timing sync controls.

![Music Controller and Live LRCLIB Synced Lyrics](docs/assets/fal-feature-music.png)

---

## Design System: Deep Dark Navy 3D

| Token | Hex | Role |
| :--- | :--- | :--- |
| Surface Base | `#050A14` | Primary notch shell and dark canvas |
| Surface Secondary | `#091120` | Sidebar navigation and recessed chrome |
| Surface Elevated | `#0E1729` | Bento cards, task items, and active tabs |
| Surface Keycap Top | `#15223D` | 3D tactile keycap bevel highlights |
| Hairline Border | `#1C2D4D` | Crisp structural dividers and frame strokes |
| Text Primary | `#F8FAFC` | Headlines, active states, tabular clocks |
| Text Secondary | `#94A3B8` | Metadata, timestamps, inactive labels |
| Primary Accent | `#38BDF8` | Active tabs, glow visor, audio visualizer |
| Solar Accent | `#F59E0B` | Real-time Solar Arc orb and prayer indicator |

---

## Project Structure

```text
FAL/
├── main.py                     # Launcher orchestrating Python backend and Electron UI
├── fal_backend.py              # Local HTTP state/action server on 127.0.0.1:5056
├── media_service.py            # Windows GSMTC media watcher + LRCLIB timed lyrics engine
├── prayer_service.py           # City prayer schedule lookup, Solar Arc math, countdowns
├── fal_bridge.py               # Local IPC bridge for JARVIS assistant commands
├── electron_ui/
│   ├── main.js                 # Frameless 60 FPS Electron BrowserWindow & tray host
│   ├── preload.js              # Context-isolated IPC preload bridge
│   ├── notch.html              # Interactive Deep Navy 3D Dynamic Island UI & 3D Kitsune
│   └── settings.html           # Standalone 960 x 620 macOS-styled Preferences window
├── docs/
│   ├── index.html              # GitHub Pages live interactive demo & 3D gallery
│   └── assets/                 # Rendered 3D showcase PNG assets
├── config_fal.json             # Persisted user preferences
├── tasks_fal.json              # Persisted daily tasks
├── JALANKAN_FAL.bat            # Console development launcher
└── Mulai_FAL.vbs               # Silent background launcher via pythonw.exe
```

---

## Requirements & Running FAL

### Prerequisites

- **OS:** Windows 11 (x64) *(macOS & Linux coming soon)*
- **Python:** 3.10+ (`psutil`, `winsdk`)
- **Node.js:** 18+ (for `electron_ui` runtime)

### Option A — Download ZIP (from Website or GitHub Button)

1. Click **Download for Windows 11 (x64)** above and extract `FAL-notch-main.zip`.
2. Open **Windows Terminal / PowerShell** inside the extracted folder:
   ```powershell
   pip install psutil winsdk
   cd electron_ui
   npm install
   cd ..
   python main.py
   ```

### Option B — Clone via Git

```bash
git clone https://github.com/faarimuhammad2502/FAL-notch.git
cd FAL-notch
pip install psutil winsdk
cd electron_ui && npm install && cd ..
python main.py
```

For console-free background startup on Windows 11, run `run_fal_silent.vbs` (or `Mulai_FAL.vbs`) or toggle **Start with Windows** inside **FAL Settings**.

---

## Roadmap

- **Soon:** JARVIS Voice Assistant integration
- **Planned:** macOS & Linux platform builds

---

## License

Private personal project by Muhammad Faari Akbar.
