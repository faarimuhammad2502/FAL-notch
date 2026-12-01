# FAL (Fun Assistant Land) — Design System & Rules
*Engineered under Anti-Slop UI & Figma Design System Standards*

---

## 1. Design Philosophy & Anti-Slop Manifesto
FAL is an executive desktop Dynamic Island utility for Windows 11. It rejects generic AI tropes:
- **No Emoji Clutter:** Navigation and buttons rely on crisp typography and deliberate vector icons, not decorative emoji soup (`🚀`, `🔥`, `✅`, `⚡`, `🤖`).
- **No Rainbow Gradients:** Colors are restricted to a cohesive 2-layer neutral palette with **one deliberate accent** (`#38BDF8` Sky Blue) and functional status markers (`#22C55E` Emerald for battery/success).
- **Restrained Elevation & Glass:** No frosted glass blur everywhere. Flat matte surfaces with razor-sharp 1px subtle borders (`#192033`).
- **Purposeful Radii:** Strict hierarchy of corner radiuses (`4px` for chips, `6px` for cards/inputs, `16px` for stadium notch pill).

---

## 2. Design Tokens

### A. Color Palette
```python
# Neutral Base & Surfaces
COLOR_BG_BASE          = "#05070B"  # Notch root container & idle bar
COLOR_BG_SURFACE       = "#0C0F17"  # Card background & panels
COLOR_BG_SURFACE_HOVER = "#121723"  # Interactive hover state
COLOR_BG_ELEVATED      = "#161C2B"  # Active tabs, inner pill inputs

# Borders & Separators
COLOR_BORDER_SUBTLE    = "#192033"  # Standard 1px divider/card border
COLOR_BORDER_HOVER     = "#273352"  # Hover state border
COLOR_BORDER_ACTIVE    = "#38BDF8"  # Selected tab / focused element border

# Typography Scale
COLOR_TEXT_PRIMARY     = "#F8FAFC"  # High contrast crisp white
COLOR_TEXT_SECONDARY   = "#94A3B8"  # Slate secondary / captions
COLOR_TEXT_MUTED       = "#64748B"  # Subdued timestamps / placeholders
COLOR_TEXT_ACCENT      = "#38BDF8"  # Focused / active text

# Functional Status (Only when marking real state)
COLOR_SUCCESS          = "#22C55E"  # Battery charging, checked task
COLOR_WARNING          = "#F59E0B"  # Timer break
COLOR_DANGER           = "#EF4444"  # Delete / low battery
```

### B. Typography
- **Primary Font Family:** `'Segoe UI Variable Display', 'Segoe UI', -apple-system, sans-serif`
- **Monospace (Only for Timers & Code/Telemetry):** `'Segoe UI Variable Small', 'Consolas', monospace`
- **Scale:**
  - `Header Title`: 11px, Bold (700/800), tracking 0.2px
  - `Body / Tabs`: 9.5px, Semi-Bold (600)
  - `Subtitles & Badges`: 8px - 8.5px, Regular/Medium (500)
  - `Micro Badges`: 7.5px, Bold (700)

### C. Spacing & Dimensions
- **Idle Notch Bar:** `148 x 32 px` (Radius: `16px`)
- **Banner Notification HUD:** `320 x 32 px` (Radius: `16px`)
- **Expanded Dashboard:** `430 x 158 px` (Radius: `16px`)
- **Dock Bar (Bottom):** Height `22px`, Button Height `20px`
- **Padding Scale:** `2px`, `4px`, `6px`, `8px`, `12px`

---

## 3. Component Architecture

### 1. `BottomDockBar`
A docked pill at the very bottom of the expanded window:
`[ ‹ ]  [ Agenda ]  [ Sholat ]  [ Tools ]  [ Media ]  [ Shelf ]  [ JARVIS ]  |  [ ⚙ ]  [ › ]`
- Flat dark background `#080F26` with 1px border `#192033`.
- Active tab highlighted in `#161C2B` background with `#38BDF8` text and `1.2px` solid `#1e40af` border.
- The `⚙` button sits at the bottom-right as a compact `20x20 px` gear trigger.

### 2. `InteractiveCalendarWidget`
- Left panel (`175px` width): `< Month Year >` header with minimal chevron arrows.
- Mon-Sun 7-column grid with muted `#64748B` headers.
- Today highlighted with crisp circular border `rgba(56, 189, 248, 0.25)` and text `#38BDF8`.

### 3. `TasksAndClipboardPanel`
- Right panel (`235px` width):
- Header: `Sabtu, 14 November 2026` • `Libur Natal: 41 hari lagi`.
- Minimalist segmented switch: `[ Tasks ]  [ Clipboard ]` + count badge.
- Tasks: Minimalist circular radio `○` (uncompleted) / `●` (completed with strike-through).
- Input: Flush dark input with `Add task...` and `+` action.

### 4. `HUDNotificationBanner` (Matches Figma Stadium Design)
- Dimensions: `320 x 32 px` stadium pill.
- Left: Vector capsule/dash for Caps Lock, or speaker icon for Volume.
- Center: Inner container `#171F33` with `#333A4C` border.
- Right: Single glowing status dot `#00E5FF` (only visible when notifying).

---

## 4. Anti-Slop Audit Checklist (All Passed)
- [x] No decorative emojis in tab buttons, headers, or action items.
- [x] Palette capped at 2 neutrals + 1 deliberate accent (`#38BDF8`).
- [x] No infinite pulsing animations; motion is tied to user actions or periodic cycles.
- [x] Deep sleep mode (0% CPU) when idle or notch is closed.
- [x] All interactive controls have working callbacks with persistent local state.
