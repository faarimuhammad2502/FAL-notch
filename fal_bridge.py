import json
import socket
import threading

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 19826  # FAL listens here
JARVIS_PORT = 19827   # JARVIS listens here

def send_to_jarvis(command_or_dict, data: dict = None) -> bool:
    """Mengirim perintah dari FAL GUI ke JARVIS (asisstant.py)."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if isinstance(command_or_dict, dict):
            payload = dict(command_or_dict)
            if data:
                payload.update(data)
        else:
            payload = {"command": str(command_or_dict)}
            if data:
                payload.update(data)
        raw = json.dumps(payload).encode("utf-8")
        sock.sendto(raw, (DEFAULT_HOST, JARVIS_PORT))
        sock.close()
        return True
    except Exception:
        return False

class FALBridgeServer:
    """Server penerima sinyal di dalam aplikasi FAL GUI (PyQt6)."""
    def __init__(self, callback, port=DEFAULT_PORT):
        self.callback = callback
        self.port = port
        self.running = False
        self.sock = None
        self.thread = None

    def start(self):
        self.running = True
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.sock.bind((DEFAULT_HOST, self.port))
        except Exception as e:
            print(f"[FAL Server] Bind error: {e}")
            return
        
        self.thread = threading.Thread(target=self._listen_loop, daemon=True)
        self.thread.start()

    def _listen_loop(self):
        while self.running:
            try:
                data, _ = self.sock.recvfrom(65535)
                if not data:
                    continue
                payload = json.loads(data.decode("utf-8"))
                if self.callback:
                    self.callback(payload)
            except Exception:
                if not self.running:
                    break

    def stop(self):
        self.running = False
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass


class FALClient:
    """Client ringan untuk dikirimkan dari JARVIS (asisstant.py) ke FAL."""
    def __init__(self, port=DEFAULT_PORT):
        self.port = port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def _send(self, payload: dict):
        try:
            data = json.dumps(payload).encode("utf-8")
            self.sock.sendto(data, (DEFAULT_HOST, self.port))
            return True
        except Exception:
            return False

    def notify(self, title: str, message: str, duration_sec: float = 3.5, icon: str = "sparkles"):
        """Mengirim notifikasi meluncur ke notch FAL."""
        return self._send({
            "action": "notify",
            "title": title,
            "message": message,
            "duration": duration_sec,
            "icon": icon
        })

    def set_jarvis_state(self, state: str, subtext: str = ""):
        """
        Mengubah status JARVIS di FAL:
        - 'IDLE' / 'STANDBY': Notch kembali normal
        - 'LISTENING': Notch menampilkan arc reactor / glow cyan mendengarkan
        - 'SPEAKING': Notch berdenyut sesuai TTS
        - 'THINKING': Notch berputar memproses
        """
        return self._send({
            "action": "jarvis_state",
            "state": state.upper(),
            "subtext": subtext
        })

    def show_volume(self, level: int):
        """Menampilkan volume slider ala macOS di FAL."""
        return self._send({
            "action": "volume",
            "level": max(0, min(100, int(level)))
        })

    def show_drop_shelf(self):
        """Membuka Drop Shelf FAL untuk menaruh file."""
        return self._send({
            "action": "show_shelf"
        })

    def show_prayer_schedule(self):
        """Membuka tab Jadwal Sholat di notch FAL."""
        return self._send({
            "action": "show_prayer"
        })

    def awaken_eyes(self, duration_sec: int = 30):
        """Membangunkan animasi mata Naruto (Sharingan & Rinnegan) di notch FAL."""
        return self._send({
            "action": "awaken_eyes",
            "duration": duration_sec
        })
