# FAL Notch — Windows Notifications, Adzan & Realtime HUD

Date: 2026-12-06
Status: Approved (user: "okee buatkan yaa, dan pastikan semua fitur, tombol dan menu yang ada di FAL notch itu bekerja semua yaa realtime")

## Goals

1. Every Windows toast notification appears in the notch in real time.
2. The notch stays in sync with the laptop: date, month, time, battery, volume, mute, Caps Lock, foreground app.
3. When a normal application window is focused, the notch collapses to a small date + time pill.
4. At prayer time FAL shows an adzan banner and plays a bundled CC0 adhan recording.
5. HUD messages never exceed the notch width; long text is truncated with `...` and can be opened in full.
6. Every existing notch control (tabs, tasks, clipboard, prayer, music, timer, water, shelf, JARVIS, settings) keeps working in real time.

## Notification capture

- `notification_service.py` uses the official `UserNotificationListener` from `winsdk`.
- Access status is reported in the snapshot (`notification_access`) and in Settings.
- At startup the existing notifications are seeded into the seen set and history but are **not** re-announced.
- Polling interval: 1 s. Only new IDs are emitted. History keeps the latest 30 items.
- If the API or permission is unavailable the backend keeps running and Settings shows a "Minta Akses" button.

## Adzan

- Bundled asset: `assets/adhan.ogg` — "Beautiful adhan" by Adam-synagda, Wikimedia Commons, CC0 1.0. See `assets/ADHAN_LICENSE.txt`.
- Playback uses `winsdk.windows.media.playback.MediaPlayer` on its own asyncio thread.
- A user file wins over the bundled one: `config.adzan_file`, `adzan.mp3` in the FAL folder, then `assets/adhan.ogg`.
- Trigger compares the current datetime to the scheduled prayer time and fires when `0 <= late_by <= 90 s`, so an alert is not missed after sleep.
- Prayer flow: banner "Waktu <prayer>" (10 s), optional pause of current music (`pause_music_adzan`), then adzan at `adzan_volume`.
- `adzan_test` plays an 8 s preview; `adzan_stop` stops playback.

## Compact states

| State | Width | Content |
|---|---|---|
| Idle | 210 px | clock + battery |
| App focused | 176 px | `06 Des · 14:32` |
| Media playing | 380 px | icon + lyric/title + equalizer |
| HUD caps/status | 210 px | one line, ellipsis |
| HUD volume | 226 px | label + level bar |
| HUD notification | 360 px | app icon + title + `Lihat` chip |
| Expanded | 620 px | full dashboard |

HUD banners take priority over media/app-focus. After the banner timeout the notch returns to media or app-focus state. Hovering always expands the full dashboard.

## Notifications UI

- The Today tab gets a third segment: `Tasks | Clipboard | Notif`.
- The list shows the 30 most recent notifications: app name, time, title, full body.
- Clicking the compact `Lihat` chip or the banner opens the notch, switches to Today → Notif.
- The list has a "Bersihkan" button (`notifications_clear`).
- Settings shows notification access status and a request button.

## Volume / timer

- Timer tab gains `Vol − | Vol + | Mute`; these call `volume_step` / `volume_mute` and emit the same volume HUD as the scroll wheel.
- Focus timer completion emits a HUD banner through `hud_emit`.
- Caps Lock and volume HUDs respect their settings toggles in `config_fal.json`.

## Persistence

`config_fal.json` gains: `windows_notifications_enabled`, `shrink_on_app_focus`, `notification_duration`, `adzan_volume`, `adzan_file`.

## Failure modes

- `winsdk` missing → notifications report `unavailable`, adzan falls back to a short system chime.
- Audio device unavailable → volume reports `-1` and no volume HUD is emitted.
- Foreground detection failure → treated as "no app focused" (notch stays normal).

## Verification

- `python -m py_compile` on backend modules.
- Read `/api/state`, toggle Caps Lock, change volume, play music, open a normal app, send a notification, and trigger the adzan test.
