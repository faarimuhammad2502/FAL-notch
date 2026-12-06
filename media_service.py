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
        # Local interpolation anchor: some players (browsers) report a frozen
        # timeline position while playing. We only re-anchor when the OS value
        # actually changes, otherwise we advance it ourselves.
        self._anchor_pos = 0.0
        self._anchor_at = time.monotonic()
        self._last_raw_pos = None
        self._anchor_title = ""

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
            raw_pos = None
            try:
                timeline = session.get_timeline_properties()
                if timeline:
                    if hasattr(timeline, "position") and timeline.position is not None:
                        raw_pos = max(0.0, float(timeline.position.total_seconds()))
                    if hasattr(timeline, "end_time") and timeline.end_time is not None:
                        end_sec = float(timeline.end_time.total_seconds())
                        if end_sec > 0:
                            dur_sec = end_sec
            except Exception:
                if title != self.current_media.title:
                    raw_pos = 0.0
                    dur_sec = 0.0

            now = time.monotonic()
            if title != self._anchor_title:
                self._anchor_title = title
                self._anchor_pos = raw_pos if raw_pos is not None else 0.0
                self._anchor_at = now
                self._last_raw_pos = raw_pos
            elif raw_pos is not None and raw_pos != self._last_raw_pos:
                # Timeline genuinely advanced (or the user seeked): trust it.
                self._last_raw_pos = raw_pos
                self._anchor_pos = raw_pos
                self._anchor_at = now
            elif not is_playing and raw_pos is not None:
                self._anchor_pos = raw_pos
                self._anchor_at = now

            if is_playing:
                pos_sec = self._anchor_pos + (now - self._anchor_at)
            else:
                pos_sec = self._anchor_pos
            if dur_sec > 0:
                pos_sec = min(pos_sec, dur_sec)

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
    _CACHE: dict = {}
    _CACHE_LIMIT = 60
    _BRACKET_RE = re.compile(r"\s*[\(\[].*?[\)\]]")
    _NOISE_RE = re.compile(
        r"\b(official|lyric|lyrics|music|video|audio|visualizer|visualiser|performance|"
        r"remaster(ed)?|hd|hq|4k|mv|m/v)\b",
        re.IGNORECASE,
    )
    _FEAT_RE = re.compile(r"\s+(?:ft\.?|feat\.?|featuring)\s+.*$", re.IGNORECASE)
    _ARTIST_NOISE_RE = re.compile(r"\s*[-–]\s*topic$|\bvevo\b|official", re.IGNORECASE)

    @classmethod
    def clean_title(cls, title: str) -> str:
        text = cls._BRACKET_RE.sub("", title or "")
        text = cls._FEAT_RE.sub("", text)
        text = re.sub(r"\s*[-–]\s*", " - ", text)
        text = cls._NOISE_RE.sub("", text)
        text = re.sub(r"\s{2,}", " ", text).strip(" -–")
        return text or (title or "").strip()

    @classmethod
    def clean_artist(cls, artist: str) -> str:
        text = re.sub(r"(?i)vevo", "", artist or "")
        text = cls._ARTIST_NOISE_RE.sub("", text)
        text = cls._BRACKET_RE.sub("", text)
        text = re.sub(r"\s{2,}", " ", text).strip(" -–,")
        return text or (artist or "").strip()

    @classmethod
    def _score_match(cls, item: dict, title: str, artist: str, duration_sec: float) -> int:
        score = 0
        if item.get("syncedLyrics"):
            score += 100
        item_title = (item.get("trackName") or "").strip().lower()
        want_title = (title or "").strip().lower()
        if item_title and want_title:
            if item_title == want_title:
                score += 30
            elif want_title in item_title or item_title in want_title:
                score += 15
            clean_item = cls.clean_title(item.get("trackName") or "").lower()
            clean_want = cls.clean_title(title or "").lower()
            if clean_item and clean_want and clean_item == clean_want:
                score += 20
        item_artist = (item.get("artistName") or "").strip().lower()
        want_artist = (artist or "").strip().lower()
        if item_artist and want_artist and (
            item_artist == want_artist or item_artist in want_artist or want_artist in item_artist
        ):
            score += 20
        item_duration = item.get("duration")
        if duration_sec and isinstance(item_duration, (int, float)) and item_duration > 0:
            diff = abs(float(item_duration) - float(duration_sec))
            if diff <= 2.5:
                score += 30
            elif diff <= 8:
                score += 12
        return score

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
    def fetch_synced_lyrics_async(
        cls,
        title: str,
        artist: str,
        callback: Callable[[List[Tuple[float, str]], list], None],
        duration_sec: float = 0.0,
    ):
        cache_key = f"{(title or '').strip().lower()}|{(artist or '').strip().lower()}"
        if cache_key in cls._CACHE:
            parsed_cached, matches_cached = cls._CACHE[cache_key]
            try:
                callback(parsed_cached, matches_cached)
            except Exception:
                pass
            return

        def worker():
            parsed: List[Tuple[float, str]] = []
            matches: list = []
            candidates: list = []
            seen = set()
            try:
                clean_title = cls.clean_title(title)
                clean_artist = cls.clean_artist(artist)

                def add_candidate(item):
                    if not isinstance(item, dict) or not item.get("trackName"):
                        return
                    key = (item.get("id"), item.get("trackName"), item.get("artistName"))
                    if key in seen:
                        return
                    seen.add(key)
                    candidates.append(item)

                # 1. Exact lookups (cleaned first, then raw)
                title_variants = [clean_title]
                if " - " in clean_title:
                    title_variants.append(clean_title.split(" - ", 1)[1].strip())
                lookups = [(tv, clean_artist) for tv in title_variants if tv]
                lookups += [(tv, "") for tv in title_variants if tv]
                lookups.append((title or "", artist or ""))
                for t, a in lookups:
                    if not t:
                        continue
                    q_params = urllib.parse.urlencode({"track_name": t, "artist_name": a})
                    try:
                        add_candidate(cls._http_get_json(f"https://lrclib.net/api/get?{q_params}"))
                    except Exception:
                        pass
                    if any(c.get("syncedLyrics") for c in candidates):
                        break

                # 2. Free-text search when exact lookup missed
                if not any(c.get("syncedLyrics") for c in candidates):
                    for q_text in (f"{clean_title} {clean_artist}".strip(), clean_title):
                        if not q_text:
                            continue
                        sq = urllib.parse.urlencode({"q": q_text})
                        try:
                            res = cls._http_get_json(f"https://lrclib.net/api/search?{sq}")
                        except Exception:
                            res = None
                        if isinstance(res, list):
                            for item in res[:8]:
                                add_candidate(item)
                        if any(c.get("syncedLyrics") for c in candidates):
                            break

                if candidates:
                    scored = sorted(
                        candidates,
                        key=lambda item: cls._score_match(item, title, artist, duration_sec),
                        reverse=True,
                    )
                    matches = scored[:6]
                    best = scored[0]
                    if best.get("syncedLyrics"):
                        parsed = cls.parse_lrc(best["syncedLyrics"])
                    if not parsed:
                        plain_source = next(
                            (m for m in scored if m.get("plainLyrics")),
                            None,
                        )
                        if plain_source:
                            plain_lines = [
                                ln.strip() for ln in plain_source["plainLyrics"].splitlines() if ln.strip()
                            ]
                            parsed = [(float(i * 4), ln) for i, ln in enumerate(plain_lines[:60])]
            except Exception:
                pass

            if cache_key:
                if len(cls._CACHE) >= cls._CACHE_LIMIT:
                    try:
                        cls._CACHE.pop(next(iter(cls._CACHE)))
                    except Exception:
                        pass
                cls._CACHE[cache_key] = (parsed, matches)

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
