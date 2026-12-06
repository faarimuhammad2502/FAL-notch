"""Adhan audio playback through the Windows MediaPlayer WinRT API.

Keeping the player on its own asyncio loop means playback can start from an HTTP
request thread or the prayer worker without blocking either one. If winsdk is
unavailable the backend falls back to a short system chime.
"""

import asyncio
import os
import threading

try:
    from winsdk.windows.media.core import MediaSource
    from winsdk.windows.media.playback import MediaPlayer
    from winsdk.windows.storage import StorageFile

    MEDIA_AVAILABLE = True
except Exception:  # pragma: no cover - depends on the machine
    MediaSource = None
    MediaPlayer = None
    StorageFile = None
    MEDIA_AVAILABLE = False


def find_adhan_file(fal_dir, config=None):
    config = config or {}
    candidates = [
        str(config.get("adzan_file") or ""),
        os.path.join(fal_dir, "assets", "adhan.ogg"),
        os.path.join(fal_dir, "assets", "adzan.mp3"),
        os.path.join(fal_dir, "adzan.mp3"),
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
    return ""


class AdhanPlayer:
    def __init__(self, on_finished=None):
        self.on_finished = on_finished
        self._loop = None
        self._thread = None
        self._player = None
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._playing = False
        self._volume = 0.8
        self._path = ""

    def start(self):
        if not MEDIA_AVAILABLE or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="fal-adhan", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=4.0)

    def _run(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._player = MediaPlayer()
            self._player.auto_play = False
            self._player.volume = self._volume
            try:
                self._player.add_media_ended(self._on_media_ended)
            except Exception:
                pass
        except Exception:
            self._player = None
        self._ready.set()
        self._loop.run_forever()

    def _on_media_ended(self, _sender, _args):
        self._mark_stopped(notify=True)

    def _mark_stopped(self, notify):
        with self._lock:
            was_playing = self._playing
            self._playing = False
        if was_playing and notify and self.on_finished:
            try:
                self.on_finished()
            except Exception:
                pass

    def set_volume(self, percent):
        try:
            value = max(0.0, min(1.0, float(percent) / 100.0))
        except Exception:
            value = 0.8
        self._volume = value
        if self._player and self._loop:
            try:
                self._loop.call_soon_threadsafe(self._apply_volume)
            except Exception:
                pass

    def _apply_volume(self):
        if self._player:
            try:
                self._player.volume = self._volume
            except Exception:
                pass

    def play(self, path, auto_stop_after=None):
        if not self._player or not self._loop or not path or not os.path.isfile(path):
            return False
        self._path = path
        try:
            asyncio.run_coroutine_threadsafe(self._play(path, auto_stop_after), self._loop)
        except Exception:
            return False
        return True

    async def _play(self, path, auto_stop_after):
        try:
            storage_file = await StorageFile.get_file_from_path_async(path)
            self._player.source = MediaSource.create_from_storage_file(storage_file)
            self._player.volume = self._volume
            self._player.play()
            with self._lock:
                self._playing = True

            delay = auto_stop_after
            if not delay:
                duration = None
                try:
                    duration = float(self._player.natural_duration.total_seconds())
                except Exception:
                    duration = None
                delay = (duration + 2.0) if duration and duration > 1 else 300.0
            self._loop.call_later(max(1.0, float(delay)), self._stop_in_loop)
        except Exception:
            self._mark_stopped(notify=True)

    def stop(self):
        if self._loop:
            try:
                self._loop.call_soon_threadsafe(self._stop_in_loop)
                return
            except Exception:
                pass
        self._mark_stopped(notify=False)

    def _stop_in_loop(self):
        if self._player:
            try:
                self._player.pause()
            except Exception:
                pass
        self._mark_stopped(notify=True)

    def is_playing(self):
        with self._lock:
            return self._playing

    def current_file(self):
        return self._path
