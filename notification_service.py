"""Windows toast notification listener for FAL.

Uses the official UserNotificationListener API through winsdk. Access is granted
per Windows account; the first request shows a Windows prompt. When the API or
permission is unavailable the service degrades quietly and reports a status the
Settings page can show.
"""

import asyncio
import subprocess
import threading
import time
from datetime import datetime

try:
    from winsdk.windows.ui.notifications import NotificationKinds
    from winsdk.windows.ui.notifications.management import (
        UserNotificationListener,
        UserNotificationListenerAccessStatus,
    )

    WINSDK_AVAILABLE = True
except Exception:  # pragma: no cover - depends on the machine
    NotificationKinds = None
    UserNotificationListener = None
    UserNotificationListenerAccessStatus = None
    WINSDK_AVAILABLE = False


ACCESS_LABELS = {
    0: "unspecified",
    1: "allowed",
    2: "denied",
}


def _safe(call, default=""):
    try:
        return call()
    except Exception:
        return default


def _binding_texts(binding):
    texts = []
    if binding is None:
        return texts
    try:
        elements = binding.get_text_elements()
    except Exception:
        return texts
    for element in elements:
        try:
            text = (element.text or "").strip()
        except Exception:
            text = ""
        if text:
            texts.append(text)
    return texts


def parse_notification(notification):
    app = ""
    aumid = ""
    try:
        info = notification.app_info
        aumid = str(_safe(lambda: info.app_user_model_id, "") or "")
        app = str(_safe(lambda: info.display_info.display_name, "") or "")
    except Exception:
        pass
    if not app:
        app = aumid or "Windows"

    texts = []
    try:
        visual = notification.notification.visual
        for binding_name in ("ToastGeneric", "ToastText01", "ToastText02", "ToastText03", "ToastText04"):
            texts = _binding_texts(visual.get_binding(binding_name))
            if texts:
                break
    except Exception:
        pass

    if len(texts) >= 2:
        title = texts[0]
        body = " ".join(texts[1:])
    elif texts:
        title = app
        body = texts[0]
    else:
        title = app
        body = ""

    created_ts = time.time()
    time_label = datetime.now().strftime("%H:%M")
    try:
        created = notification.creation_time
        created_ts = float(created.timestamp())
        time_label = created.strftime("%H:%M")
    except Exception:
        pass

    return {
        "id": str(_safe(lambda: notification.id, "") or ""),
        "app": app[:60],
        "aumid": aumid[:220],
        "title": title[:160],
        "body": body[:900],
        "time": time_label,
        "ts": created_ts,
    }


class NotificationService:
    def __init__(self, on_notification=None):
        self.on_notification = on_notification
        self.running = False
        self.thread = None
        self.loop = None
        self.listener = None
        self.access = "unavailable" if not WINSDK_AVAILABLE else "unspecified"
        if WINSDK_AVAILABLE:
            try:
                self.listener = UserNotificationListener.current
                self.access = ACCESS_LABELS.get(int(self.listener.get_access_status()), "unspecified")
            except Exception:
                pass
        self._seen = set()
        self._seeded = False
        self._history = []
        self._lock = threading.Lock()

    def start(self):
        if not WINSDK_AVAILABLE or self.thread is not None:
            return
        self.running = True
        self.thread = threading.Thread(target=self._run, name="fal-notifications", daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False

    def _run(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.listener = UserNotificationListener.current
            self.access = ACCESS_LABELS.get(int(self.listener.get_access_status()), "unspecified")
            if self.access == "unspecified":
                self.loop.run_until_complete(self._request_access())
            self.loop.run_until_complete(self._poll_loop())
        except Exception as exc:  # noqa: BLE001 - keep the backend alive
            print(f"[FAL Notifications] stopped: {exc}")
            self.access = "error"
        finally:
            try:
                self.loop.close()
            except Exception:
                pass

    async def _request_access(self):
        try:
            status = await self.listener.request_access_async()
            self.access = ACCESS_LABELS.get(int(status), "unspecified")
            self._seeded = False
        except Exception:
            self.access = "error"

    def request_access(self):
        """Ask Windows again for notification access and open Windows Privacy Settings if needed."""
        if not WINSDK_AVAILABLE:
            self.access = "unavailable"
            return self.access
        if self.loop is not None and self.listener is not None:
            try:
                fut = asyncio.run_coroutine_threadsafe(self._request_access(), self.loop)
                fut.result(timeout=1.5)
            except Exception:
                try:
                    self.access = ACCESS_LABELS.get(int(self.listener.get_access_status()), self.access)
                except Exception:
                    pass
        if self.access != "allowed":
            try:
                subprocess.Popen(["explorer.exe", "ms-settings:privacy-notifications"])
            except Exception:
                pass
        return self.access

    async def _poll_loop(self):
        while self.running:
            try:
                await self._poll_once()
            except Exception:
                pass
            await asyncio.sleep(1.0)

    async def _poll_once(self):
        if self.access != "allowed":
            return
        notifications = await self.listener.get_notifications_async(NotificationKinds.TOAST)
        current = [parse_notification(n) for n in notifications]
        current = [item for item in current if item["id"]]
        current.sort(key=lambda item: item["ts"])

        with self._lock:
            if not self._seeded:
                self._seeded = True
                for item in current[-10:]:
                    self._seen.add(item["id"])
                self._history = list(reversed(current[-10:]))
                return

            fresh = []
            for item in current:
                if item["id"] not in self._seen:
                    self._seen.add(item["id"])
                    fresh.append(item)

            if fresh:
                self._history = list(reversed(fresh)) + self._history
                self._history = self._history[:30]

        for item in fresh:
            if self.on_notification:
                try:
                    self.on_notification(item)
                except Exception:
                    pass

    def get_history(self):
        with self._lock:
            return [dict(item) for item in self._history]

    def get_access(self):
        return self.access
