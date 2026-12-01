import asyncio
import threading
import time
from typing import Optional, Callable

class MediaInfo:
    def __init__(self, title: str = "", artist: str = "", album_artist: str = "", is_playing: bool = False):
        self.title = title
        self.artist = artist
        self.album_artist = album_artist
        self.is_playing = is_playing

    def has_media(self) -> bool:
        return bool(self.title.strip())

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
        # Inisialisasi event loop terisolasi untuk Windows WinRT
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        while self.running:
            try:
                loop.run_until_complete(self._poll_media())
            except Exception:
                pass
            time.sleep(1.2)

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
                is_playing = playback.playback_status == 4 # 4 = Playing

            title = info.title if info and info.title else ""
            artist = info.artist if info and info.artist else ""

            if title != self.current_media.title or is_playing != self.current_media.is_playing:
                self.current_media = MediaInfo(title=title, artist=artist, is_playing=is_playing)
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
