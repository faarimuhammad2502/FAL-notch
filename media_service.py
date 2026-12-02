import asyncio
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from typing import Optional, Callable, List, Tuple


class MediaInfo:
    def __init__(
        self,
        title: str = "",
        artist: str = "",
        album_artist: str = "",
        is_playing: bool = False,
        position_sec: float = 0.0,
        duration_sec: float = 0.0,
        source_app: str = "",
    ):
        self.title = title
        self.artist = artist
        self.album_artist = album_artist
        self.is_playing = is_playing
        self.position_sec = position_sec
        self.duration_sec = duration_sec
        self.source_app = source_app

    def has_media(self) -> bool:
        return bool(self.title.strip())


def _map_source_app(aumid: str) -> str:
    low = (aumid or "").lower()
    if "spotify" in low:
        return "Spotify"
    if "chrome" in low or "msedge" in low or "firefox" in low or "zen" in low or "brave" in low:
        return "YouTube / Browser"
    if "applemusic" in low or "itunes" in low:
        return "Apple Music"
    if "vlc" in low:
        return "VLC"
    return "Windows Media"


class WindowsMediaWatcher:
    """Memantau pemutar musik Windows (Spotify, Chrome/YouTube, Apple Music, dll) di background."""

    def __init__(self, on_update: Optional[Callable[[MediaInfo], None]] = None):
        self.on_update = on_update
        self.current_media = MediaInfo()
        self.running = False
        self.thread = None

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()

    def _run_loop(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        while self.running:
            try:
                loop.run_until_complete(self._poll_media())
            except Exception:
                pass
            time.sleep(0.8)

    async def _poll_media(self):
        try:
            from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as SMTCManager
            manager = await SMTCManager.request_async()
            session = manager.get_current_session()
            if not session:
                if self.current_media.has_media():
                    self.current_media = MediaInfo()
                    if self.on_update:
                        self.on_update(self.current_media)
                return

            info = await session.try_get_media_properties_async()
            playback = session.get_playback_info()
            is_playing = False
            if playback:
                is_playing = playback.playback_status == 4

            title = info.title if info and info.title else ""
            artist = info.artist if info and info.artist else ""
            source_app = _map_source_app(getattr(session, "source_app_user_model_id", ""))

            pos_sec = self.current_media.position_sec
            dur_sec = self.current_media.duration_sec
            try:
                timeline = session.get_timeline_properties()
                if timeline:
                    if hasattr(timeline, "position") and timeline.position is not None:
                        pos_sec = max(0.0, float(timeline.position.total_seconds()))
                    if hasattr(timeline, "end_time") and timeline.end_time is not None:
                        dur_sec = max(0.0, float(timeline.end_time.total_seconds()))
            except Exception:
                if title != self.current_media.title:
                    pos_sec = 0.0
                    dur_sec = 0.0

            changed = (
                title != self.current_media.title
                or artist != self.current_media.artist
                or is_playing != self.current_media.is_playing
                or abs(pos_sec - self.current_media.position_sec) >= 0.8
            )
            if changed:
                self.current_media = MediaInfo(
                    title=title,
                    artist=artist,
                    is_playing=is_playing,
                    position_sec=pos_sec,
                    duration_sec=dur_sec,
                    source_app=source_app,
                )
                if self.on_update:
                    self.on_update(self.current_media)
        except Exception:
            pass

    async def _control_playback_async(self, action: str):
        try:
            from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as SMTCManager
            manager = await SMTCManager.request_async()
            session = manager.get_current_session()
            if not session:
                return
            if action == "play_pause":
                await session.try_toggle_play_pause_async()
            elif action == "next":
                await session.try_skip_next_async()
            elif action == "prev":
                await session.try_skip_previous_async()
        except Exception:
            pass

    def toggle_play_pause(self):
        threading.Thread(target=lambda: asyncio.run(self._control_playback_async("play_pause")), daemon=True).start()

    def next_track(self):
        threading.Thread(target=lambda: asyncio.run(self._control_playback_async("next")), daemon=True).start()

    def prev_track(self):
        threading.Thread(target=lambda: asyncio.run(self._control_playback_async("prev")), daemon=True).start()

    def stop(self):
        self.running = False


class LyricsService:
    """Layanan pencarian dan sinkronisasi lirik LRC via LRCLIB."""

    _LRC_LINE_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")

    @classmethod
    def parse_lrc(cls, lrc_text: str) -> List[Tuple[float, str]]:
        if not lrc_text:
            return []
        entries: List[Tuple[float, str]] = []
        for raw_line in lrc_text.splitlines():
            line = raw_line.strip()
            matches = list(cls._LRC_LINE_RE.finditer(line))
            if not matches:
                continue
            lyric_text = cls._LRC_LINE_RE.sub("", line).strip()
            if not lyric_text:
                lyric_text = "..."
            for m in matches:
                mins = int(m.group(1))
                secs = int(m.group(2))
                frac_str = m.group(3) or "0"
                frac = int(frac_str) / (1000.0 if len(frac_str) == 3 else 100.0 if len(frac_str) == 2 else 10.0)
                entries.append((mins * 60.0 + secs + frac, lyric_text))
        entries.sort(key=lambda x: x[0])
        return entries

    @staticmethod
    def get_active_lyric_window(
        lines: List[Tuple[float, str]],
        pos_sec: float,
        offset_sec: float = 0.0,
    ) -> Tuple[str, str, str]:
        if not lines:
            return ("", "Menunggu lirik tersinkron...", "")
        t = pos_sec + offset_sec
        active_idx = -1
        for i, (ts, _) in enumerate(lines):
            if ts <= t:
                active_idx = i
            else:
                break
        if active_idx < 0:
            return ("...", lines[0][1], lines[1][1] if len(lines) > 1 else "")
        prev_txt = lines[active_idx - 1][1] if active_idx > 0 else ""
        curr_txt = lines[active_idx][1]
        next_txt = lines[active_idx + 1][1] if active_idx + 1 < len(lines) else ""
        return (prev_txt, curr_txt, next_txt)

    @staticmethod
    def _http_get_json(url: str):
        req = urllib.request.Request(url, headers={"User-Agent": "FAL-Notch/2.1"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            return json.loads(resp.read().decode("utf-8", errors="ignore"))

    @classmethod
    def fetch_synced_lyrics_async(cls, title: str, artist: str, callback: Callable[[List[Tuple[float, str]], list], None]):
        def worker():
            parsed: List[Tuple[float, str]] = []
            matches: list = []
            try:
                clean_title = re.sub(r"\s*[\(\[].*?[\)\]]", "", title or "").strip() or title
                q_params = urllib.parse.urlencode({"track_name": clean_title, "artist_name": artist or ""})
                try:
                    data = cls._http_get_json(f"https://lrclib.net/api/get?{q_params}")
                    if isinstance(data, dict) and data.get("syncedLyrics"):
                        parsed = cls.parse_lrc(data["syncedLyrics"])
                        matches = [data]
                except Exception:
                    pass

                if not parsed:
                    sq = urllib.parse.urlencode({"q": f"{clean_title} {artist}".strip()})
                    res = cls._http_get_json(f"https://lrclib.net/api/search?{sq}")
                    if isinstance(res, list):
                        matches = res[:6]
                        for item in res:
                            if item.get("syncedLyrics"):
                                parsed = cls.parse_lrc(item["syncedLyrics"])
                                break
                        if not parsed and matches and matches[0].get("plainLyrics"):
                            plain_lines = [ln.strip() for ln in matches[0]["plainLyrics"].splitlines() if ln.strip()]
                            parsed = [(float(i * 4), ln) for i, ln in enumerate(plain_lines[:40])]
            except Exception:
                pass
            try:
                callback(parsed, matches)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    @classmethod
    def search_lyrics_async(cls, query: str, callback: Callable[[list], None]):
        def worker():
            results = []
            try:
                sq = urllib.parse.urlencode({"q": query.strip()})
                res = cls._http_get_json(f"https://lrclib.net/api/search?{sq}")
                if isinstance(res, list):
                    results = res[:6]
            except Exception:
                pass
            try:
                callback(results)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()
