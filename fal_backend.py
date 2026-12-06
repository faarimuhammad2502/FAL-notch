import os
import sys
import json
import time
import ctypes
import winreg
import psutil
import subprocess
import threading
import winsound
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FAL_DIR = os.path.dirname(os.path.abspath(__file__))
if FAL_DIR not in sys.path:
    sys.path.insert(0, FAL_DIR)

from media_service import WindowsMediaWatcher, MediaInfo, LyricsService
from fal_bridge import FALBridgeServer, send_to_jarvis
from prayer_service import PrayerScheduleManager


def _load_json(path: str, default):
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(default, dict) and isinstance(data, dict):
                merged = dict(default)
                merged.update(data)
                return merged
            return data
    except Exception:
        pass
    return dict(default) if isinstance(default, dict) else list(default)


def _save_json(path: str, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass


CONFIG_PATH = os.path.join(FAL_DIR, "config_fal.json")
TASKS_PATH = os.path.join(FAL_DIR, "tasks_fal.json")

DEFAULT_CONFIG = {
    "sfx_enabled": True,
    "eye_cycle_minutes": 45,
    "idle_anim_mode": "dojutsu",
    "battery_moods": True,
    "caps_hud_enabled": True,
    "volume_hud_enabled": True,
    "fullscreen_autohide": True,
    "prayer_alert_enabled": True,
    "lyrics_offset": 0.0,
    "music_auto_show": True,
    "scroll_action": "Volume",
    "language": "Indonesia",
    "adzan_enabled": True,
    "pause_music_adzan": True,
    "water_target_ml": 2000,
    "water_ml": 0,
    "water_date": datetime.now().strftime("%Y-%m-%d"),
    "eye_break_minutes": 20,
    "display_mode": "flush",
    "ui_scale": 85,
    "notch_top_offset": "auto",
    "blacklist": ["valorant.exe"],
}

DEFAULT_TASKS = [
    {"text": "kunjungan edukasi", "done": False},
    {"text": "mukhayam icb", "done": False},
]


def is_foreground_fullscreen() -> bool:
    if sys.platform != "win32":
        return False
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if not hwnd:
            return False
        class_buf = ctypes.create_unicode_buffer(256)
        ctypes.windll.user32.GetClassNameW(hwnd, class_buf, 256)
        if class_buf.value in ("WorkerW", "Progman", "Shell_TrayWnd", "Chrome_WidgetWin_1"):
            pass
        if class_buf.value in ("WorkerW", "Progman", "Shell_TrayWnd"):
            return False
        from ctypes import wintypes
        rect = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
        sw = ctypes.windll.user32.GetSystemMetrics(0)
        sh = ctypes.windll.user32.GetSystemMetrics(1)
        return (rect.left <= 0 and rect.top <= 0 and rect.right >= sw and rect.bottom >= sh)
    except Exception:
        return False


def get_system_volume_percent() -> int:
    try:
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        vol = cast(interface, POINTER(IAudioEndpointVolume))
        return int(round(vol.GetMasterVolumeLevelScalar() * 100))
    except Exception:
        return -1


def get_clipboard_text() -> str:
    if sys.platform != "win32":
        return ""
    try:
        if ctypes.windll.user32.OpenClipboard(0):
            try:
                handle = ctypes.windll.user32.GetClipboardData(13)  # CF_UNICODETEXT
                if handle:
                    ptr = ctypes.windll.kernel32.GlobalLock(handle)
                    if ptr:
                        try:
                            return ctypes.wstring_at(ptr)
                        finally:
                            ctypes.windll.kernel32.GlobalUnlock(handle)
            finally:
                ctypes.windll.user32.CloseClipboard()
    except Exception:
        pass
    return ""


def set_clipboard_text(text: str):
    if sys.platform != "win32":
        return
    try:
        if ctypes.windll.user32.OpenClipboard(0):
            try:
                ctypes.windll.user32.EmptyClipboard()
                data = (text + "\0").encode("utf-16-le")
                h_mem = ctypes.windll.kernel32.GlobalAlloc(0x0042, len(data))
                if h_mem:
                    ptr = ctypes.windll.kernel32.GlobalLock(h_mem)
                    if ptr:
                        ctypes.memmove(ptr, data, len(data))
                        ctypes.windll.kernel32.GlobalUnlock(h_mem)
                        ctypes.windll.user32.SetClipboardData(13, h_mem)
            finally:
                ctypes.windll.user32.CloseClipboard()
    except Exception:
        pass


def is_startup_enabled() -> bool:
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ)
        winreg.QueryValueEx(key, "FAL_Dynamic_Island")
        winreg.CloseKey(key)
        return True
    except Exception:
        return False


def set_startup_enabled(enable: bool):
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
        if enable:
            vbs_path = os.path.join(FAL_DIR, "Mulai_FAL.vbs")
            if not os.path.exists(vbs_path):
                vbs_path = os.path.join(FAL_DIR, "run_silent.vbs")
            winreg.SetValueEx(key, "FAL_Dynamic_Island", 0, winreg.REG_SZ, f'wscript.exe "{vbs_path}"')
        else:
            try:
                winreg.DeleteValue(key, "FAL_Dynamic_Island")
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
    except Exception:
        pass


class FALBackendState:
    def __init__(self):
        self.lock = threading.Lock()
        self.config = _load_json(CONFIG_PATH, DEFAULT_CONFIG)
        self.tasks = _load_json(TASKS_PATH, DEFAULT_TASKS)
        self._reset_daily_water()

        self.media = MediaInfo()
        self.current_lyrics = []
        self.lyric_matches = []
        self._last_track_key = ""
        self._last_lyric_poll = time.time()

        self.clipboard_history = []
        self._last_clip = ""
        self.shelf_files = []

        self.hud_event = None
        self.hud_seq = 0
        self.awaken_event = None
        self.awaken_seq = 0
        self.jarvis_state = {"state": "STANDBY", "subtext": "Asisten lokal siap menerima instruksi dari FAL."}

        self._last_caps = (ctypes.windll.user32.GetKeyState(0x14) & 1) != 0
        self._last_vol = get_system_volume_percent()

        self.prayer_manager = PrayerScheduleManager(on_prayer_alert=self._on_prayer_alert)
        self.prayer_manager.start()
        self.media_watcher = WindowsMediaWatcher(on_update=self._on_media_update)
        self.bridge_server = FALBridgeServer(callback=self._on_bridge_payload)

        self.running = True
        self.media_watcher.start()
        self.bridge_server.start()
        threading.Thread(target=self._monitor_loop, daemon=True).start()

    def _reset_daily_water(self):
        today = datetime.now().strftime("%Y-%m-%d")
        if self.config.get("water_date") != today:
            self.config["water_date"] = today
            self.config["water_ml"] = 0
            _save_json(CONFIG_PATH, self.config)

    def _emit_hud(self, hud_type: str, message: str, is_on: bool = True, duration: float = 2.5):
        with self.lock:
            self.hud_seq += 1
            self.hud_event = {
                "seq": self.hud_seq,
                "type": hud_type,
                "message": message,
                "is_on": is_on,
                "duration": duration,
            }

    def _emit_awaken(self, mode: str, duration: int = 25):
        with self.lock:
            self.awaken_seq += 1
            self.awaken_event = {
                "seq": self.awaken_seq,
                "mode": mode,
                "duration": duration,
            }

    def _on_prayer_alert(self, prayer_name: str, city: str):
        if self.config.get("prayer_alert_enabled", True):
            self._emit_hud("prayer", f"Waktu {prayer_name} ({city})", duration=6.0)
            if self.config.get("pause_music_adzan", True) and self.media.has_media() and self.media.is_playing:
                self.media_watcher.toggle_play_pause()

    def _on_media_update(self, media: MediaInfo):
        track_key = f"{media.title}|{media.artist}"
        if media.has_media() and track_key != self._last_track_key:
            self._last_track_key = track_key
            with self.lock:
                self.current_lyrics = []
                self.lyric_matches = []
            LyricsService.fetch_synced_lyrics_async(
                media.title, media.artist, self._on_lyrics_loaded, media.duration_sec
            )
        with self.lock:
            self.media = media
            self._last_lyric_poll = time.time()

    def _on_lyrics_loaded(self, parsed: list, matches: list):
        with self.lock:
            self.current_lyrics = parsed or []
            self.lyric_matches = matches or []

    def _on_bridge_payload(self, payload: dict):
        action = payload.get("action")
        if action == "notify":
            title = payload.get("title", "FAL")
            msg = payload.get("message", "")
            self._emit_hud("info", f"{title}: {msg}" if title else msg, duration=payload.get("duration", 3.5))
        elif action == "awaken_eyes":
            self._emit_awaken(self.config.get("idle_anim_mode", "dojutsu"), int(payload.get("duration", 25)))
        elif action == "jarvis_state":
            with self.lock:
                self.jarvis_state = {
                    "state": str(payload.get("state", "STANDBY"))[:32].upper(),
                    "subtext": str(payload.get("subtext", ""))[:240],
                }

    def _monitor_loop(self):
        while self.running:
            try:
                # 1. Caps Lock
                cur_caps = (ctypes.windll.user32.GetKeyState(0x14) & 1) != 0
                if cur_caps != self._last_caps:
                    self._last_caps = cur_caps
                    if self.config.get("caps_hud_enabled", True):
                        self._emit_hud("caps", f"Caps Lock {'ON' if cur_caps else 'OFF'}", is_on=cur_caps, duration=2.0)

                # 2. Clipboard monitor
                clip = get_clipboard_text()
                if clip and clip.strip() and clip != self._last_clip:
                    self._last_clip = clip
                    clean = clip.strip()
                    with self.lock:
                        if clean in self.clipboard_history:
                            self.clipboard_history.remove(clean)
                        self.clipboard_history.insert(0, clean)
                        self.clipboard_history = self.clipboard_history[:5]

                # 3. Advance lyric position smoothly while playing
                with self.lock:
                    now_t = time.time()
                    if self.media.has_media() and self.media.is_playing:
                        self.media.position_sec += (now_t - self._last_lyric_poll)
                    self._last_lyric_poll = now_t
            except Exception:
                pass
            time.sleep(0.15)

    def get_snapshot(self) -> dict:
        with self.lock:
            bat = psutil.sensors_battery()
            bat_pct = int(bat.percent) if bat else 100
            bat_plug = bool(bat.power_plugged) if bat else True

            next_name, next_time_str = self.prayer_manager.get_next_prayer()
            try:
                nh, nm = [int(x) for x in next_time_str.split(":")]
                now_dt = datetime.now()
                cur_m = now_dt.hour * 60 + now_dt.minute
                next_m = nh * 60 + nm
                diff_m = (next_m - cur_m) if next_m >= cur_m else (1440 - cur_m + next_m)
                hrs, rem = divmod(diff_m, 60)
                countdown_str = f"Menuju {next_name}: {hrs}j {rem}m ({next_time_str})" if hrs > 0 else f"Menuju {next_name}: {rem}m lagi ({next_time_str})"
            except Exception:
                countdown_str = f"Menuju {next_name} ({next_time_str})"

            off = float(self.config.get("lyrics_offset", 0.0))
            if self.current_lyrics:
                lp, lc, ln = LyricsService.get_active_lyric_window(self.current_lyrics, self.media.position_sec, off)
            elif self.media.has_media():
                lp, lc, ln = "", "Lirik belum tersedia — klik Cari Lirik", ""
            else:
                lp, lc, ln = "", "Putar Spotify / YouTube untuk lirik live", ""

            return {
                "time": datetime.now().strftime("%H:%M"),
                "battery": {"percent": bat_pct, "plugged": bat_plug},
                "telemetry": {"cpu": int(psutil.cpu_percent()), "ram": int(psutil.virtual_memory().percent)},
                "media": {
                    "title": self.media.title,
                    "artist": self.media.artist,
                    "source_app": self.media.source_app or "Spotify • YouTube",
                    "is_playing": self.media.is_playing,
                    "has_media": self.media.has_media(),
                    "position_sec": round(self.media.position_sec, 1),
                    "duration_sec": round(self.media.duration_sec, 1),
                },
                "lyrics": {
                    "prev": lp,
                    "curr": lc,
                    "next": ln,
                    "offset": off,
                    "matches": [
                        {"trackName": m.get("trackName", ""), "artistName": m.get("artistName", ""), "synced": bool(m.get("syncedLyrics"))}
                        for m in self.lyric_matches
                    ],
                },
                "prayer": {
                    "city": self.prayer_manager.city,
                    "lat": round(self.prayer_manager.latitude, 4),
                    "lon": round(self.prayer_manager.longitude, 4),
                    "tz": self.prayer_manager.timezone,
                    "manual_mode": self.prayer_manager.manual_mode,
                    "next_name": next_name,
                    "countdown": countdown_str,
                    "schedule": self.prayer_manager.schedule,
                },
                "tasks": self.tasks,
                "clipboard": self.clipboard_history,
                "shelf": self.shelf_files,
                "config": self.config,
                "startup_enabled": is_startup_enabled(),
                "hud_event": self.hud_event,
                "awaken_event": self.awaken_event,
                "jarvis": dict(self.jarvis_state),
                "fullscreen": bool(self.config.get("fullscreen_autohide", True) and is_foreground_fullscreen()),
            }

    def handle_action(self, body: dict) -> dict:
        act = body.get("action")
        if act == "play_pause":
            self.media_watcher.toggle_play_pause()
        elif act == "next_track":
            self.media_watcher.next_track()
        elif act == "prev_track":
            self.media_watcher.prev_track()
        elif act == "lyrics_offset":
            delta = float(body.get("delta", 0.0))
            val = 0.0 if body.get("reset") else round(float(self.config.get("lyrics_offset", 0.0)) + delta, 1)
            self.config["lyrics_offset"] = val
            _save_json(CONFIG_PATH, self.config)
        elif act == "lyrics_search":
            q = (body.get("query") or "").strip()
            if q:
                done_ev = threading.Event()
                holder = []
                def cb(res):
                    holder.extend(res or [])
                    done_ev.set()
                LyricsService.search_lyrics_async(q, cb)
                done_ev.wait(timeout=5)
                with self.lock:
                    self.lyric_matches = holder
                    if holder:
                        item = holder[0]
                        if item.get("syncedLyrics"):
                            self.current_lyrics = LyricsService.parse_lrc(item["syncedLyrics"])
                        elif item.get("plainLyrics"):
                            lines = [x.strip() for x in item["plainLyrics"].splitlines() if x.strip()]
                            self.current_lyrics = [(float(i * 4), x) for i, x in enumerate(lines[:40])]
        elif act == "lyrics_select":
            idx = int(body.get("index", 0))
            with self.lock:
                if 0 <= idx < len(self.lyric_matches):
                    item = self.lyric_matches[idx]
                    if item.get("syncedLyrics"):
                        self.current_lyrics = LyricsService.parse_lrc(item["syncedLyrics"])
                    elif item.get("plainLyrics"):
                        lines = [x.strip() for x in item["plainLyrics"].splitlines() if x.strip()]
                        self.current_lyrics = [(float(i * 4), x) for i, x in enumerate(lines[:40])]
        elif act == "task_add":
            txt = (body.get("text") or "").strip()
            if txt:
                self.tasks.append({"text": txt, "done": False})
                _save_json(TASKS_PATH, self.tasks)
        elif act == "task_toggle":
            idx = int(body.get("index", -1))
            if 0 <= idx < len(self.tasks):
                self.tasks[idx]["done"] = not self.tasks[idx].get("done", False)
                _save_json(TASKS_PATH, self.tasks)
        elif act == "task_delete":
            idx = int(body.get("index", -1))
            if 0 <= idx < len(self.tasks):
                self.tasks.pop(idx)
                _save_json(TASKS_PATH, self.tasks)
        elif act == "clip_copy":
            txt = body.get("text", "")
            if txt:
                set_clipboard_text(txt)
                self._emit_hud("clip", "Disalin ke Clipboard!", duration=1.8)
        elif act == "water_add":
            amt = int(body.get("amount", 0))
            cur = 0 if amt == 0 else min(4000, int(self.config.get("water_ml", 0)) + amt)
            self.config["water_ml"] = cur
            self.config["water_date"] = datetime.now().strftime("%Y-%m-%d")
            _save_json(CONFIG_PATH, self.config)
        elif act == "shelf_add":
            paths = body.get("paths") or []
            for p in paths:
                if p and p not in self.shelf_files:
                    self.shelf_files.append(p)
        elif act == "shelf_remove":
            p = body.get("path", "")
            if p in self.shelf_files:
                self.shelf_files.remove(p)
        elif act == "shelf_clear":
            self.shelf_files.clear()
        elif act == "prayer_refresh":
            self.prayer_manager.update_location_network(force=True)
        elif act == "prayer_set_city":
            self.prayer_manager.set_manual_location(body.get("city", ""))
        elif act == "quick_snip":
            try:
                subprocess.Popen(["explorer.exe", "ms-screenclip:"])
            except Exception:
                pass
        elif act == "quick_mute":
            try:
                ctypes.windll.user32.keybd_event(0xAD, 0, 0, 0)
                ctypes.windll.user32.keybd_event(0xAD, 0, 2, 0)
            except Exception:
                pass
        elif act == "quick_lock":
            try:
                ctypes.windll.user32.LockWorkStation()
            except Exception:
                pass
        elif act == "jarvis_cmd":
            prompt = str(body.get("prompt", "")).strip()[:500]
            if prompt:
                sent = send_to_jarvis({"command": "text_command", "prompt": prompt})
                with self.lock:
                    self.jarvis_state = {
                        "state": "SENT" if sent else "OFFLINE",
                        "subtext": "Instruksi diteruskan ke JARVIS." if sent else "JARVIS tidak dapat dijangkau saat ini.",
                    }
        elif act == "volume_wheel":
            if self.config.get("scroll_action", "Volume") == "Volume":
                vk = 0xAF if body.get("delta", 0) > 0 else 0xAE
                ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
                ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
        elif act == "awaken_anim":
            mode = body.get("mode") or self.config.get("idle_anim_mode", "dojutsu")
            dur = int(body.get("duration", 25))
            if mode != "off":
                self._emit_awaken(mode, dur)
        elif act == "config_update":
            updates = body.get("updates") or {}
            self.config.update(updates)
            _save_json(CONFIG_PATH, self.config)
        elif act == "startup_toggle":
            set_startup_enabled(bool(body.get("enable", False)))
        return {"ok": True, "state": self.get_snapshot()}


def make_handler(state: FALBackendState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send_json(self, code: int, obj: dict):
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            if self.headers.get("Origin") == "null":
                self.send_header("Access-Control-Allow-Origin", "null")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _origin_allowed(self):
            return self.headers.get("Origin") in (None, "null")

        def do_OPTIONS(self):
            if not self._origin_allowed():
                self.send_response(403)
                self.end_headers()
                return
            self.send_response(204)
            if self.headers.get("Origin") == "null":
                self.send_header("Access-Control-Allow-Origin", "null")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self):
            if not self._origin_allowed():
                self._send_json(403, {"error": "origin not allowed"})
                return
            if self.path == "/api/state":
                self._send_json(200, state.get_snapshot())
            elif self.path == "/api/health":
                self._send_json(200, {"ok": True, "app": "FAL"})
            else:
                self._send_json(404, {"error": "not found"})

        def do_POST(self):
            if not self._origin_allowed():
                self._send_json(403, {"error": "origin not allowed"})
                return
            if self.path == "/api/action":
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                try:
                    body = json.loads(raw.decode("utf-8"))
                except Exception:
                    body = {}
                res = state.handle_action(body)
                self._send_json(200, res)
            else:
                self._send_json(404, {"error": "not found"})

    return Handler


def start_backend(port: int = 5056):
    state = FALBackendState()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))
    print(f"[FAL Backend] Running on http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        state.running = False
        server.server_close()


if __name__ == "__main__":
    start_backend(5056)
