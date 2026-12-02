import os
import json
import winreg
import io
import struct
import wave
import winsound
import sys
import math
import calendar
import psutil
import ctypes
from ctypes import wintypes
import threading
from datetime import datetime, timedelta
from PyQt6.QtCore import Qt, QTimer, QPropertyAnimation, QVariantAnimation, QRect, QRectF, QEasingCurve, pyqtSignal, QPoint, QPointF, QUrl, QMimeData
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QBrush, QFont, QRadialGradient, QLinearGradient, QDrag, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QWidget, QLabel, QHBoxLayout, QVBoxLayout, QGraphicsOpacityEffect,
    QPushButton, QFrame, QStackedWidget, QProgressBar, QScrollArea, QLineEdit, QGridLayout, QComboBox, QSizePolicy
)

from media_service import WindowsMediaWatcher, MediaInfo, LyricsService
from fal_bridge import FALBridgeServer, send_to_jarvis
from prayer_service import PrayerScheduleManager

def is_foreground_fullscreen(my_hwnd=0) -> bool:
    """Deteksi jika ada aplikasi aktif lain dalam mode Fullscreen (game, YouTube Fullscreen, presentasi)."""
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd or hwnd == my_hwnd:
            return False
        class_buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_buf, 256)
        if class_buf.value in ["Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"]:
            return False
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        sw = user32.GetSystemMetrics(0) # SM_CXSCREEN
        sh = user32.GetSystemMetrics(1) # SM_CYSCREEN
        return (rect.left <= 0 and rect.top <= 0 and rect.right >= sw and rect.bottom >= sh)
    except Exception:
        return False

def enforce_win32_topmost(win_id):
    """Memastikan notch FAL selalu berada di layer z-order tertinggi di atas semua aplikasi Windows."""
    if sys.platform == "win32" and win_id:
        try:
            hwnd = int(win_id)
            HWND_TOPMOST = -1
            SWP_NOMOVE = 0x0002
            SWP_NOSIZE = 0x0001
            SWP_NOACTIVATE = 0x0010
            SWP_SHOWWINDOW = 0x0040
            ctypes.windll.user32.SetWindowPos(
                hwnd,
                HWND_TOPMOST,
                0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW
            )
        except Exception:
            pass


class HapticSoundService:
    """Layanan audio haptic mandiri (synthesized in-memory WAV, 0 file eksternal, 0 CPU)."""
    _instance = None
    enabled = True

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = HapticSoundService()
        return cls._instance

    def __init__(self):
        self.sounds = {
            'pop': self._generate_pop(),
            'shutter': self._generate_shutter(),
            'drop': self._generate_drop()
        }

    def _generate_pop(self):
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(44100)
            samples = []
            for i in range(int(44100 * 0.022)):
                t = i / 44100.0
                env = math.exp(-t * 260)
                val = int(32767 * 0.32 * math.sin(2 * math.pi * 750 * t) * env)
                samples.append(struct.pack('<h', val))
            w.writeframes(b''.join(samples))
        return buf.getvalue()

    def _generate_shutter(self):
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(44100)
            samples = []
            for i in range(int(44100 * 0.040)):
                t = i / 44100.0
                env = math.exp(-t * 140)
                val = int(32767 * 0.35 * (math.sin(2 * math.pi * 1800 * t) * 0.6 + math.sin(2 * math.pi * 900 * t) * 0.4) * env)
                samples.append(struct.pack('<h', val))
            w.writeframes(b''.join(samples))
        return buf.getvalue()

    def _generate_drop(self):
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(44100)
            samples = []
            for i in range(int(44100 * 0.050)):
                t = i / 44100.0
                env = math.exp(-t * 80)
                val = int(32767 * 0.25 * (math.sin(2 * math.pi * 523 * t) * 0.5 + math.sin(2 * math.pi * 659 * t) * 0.5) * env)
                samples.append(struct.pack('<h', val))
            w.writeframes(b''.join(samples))
        return buf.getvalue()

    def play(self, name: str):
        if not self.enabled:
            return
        data = self.sounds.get(name)
        if data:
            try:
                winsound.PlaySound(data, winsound.SND_MEMORY | winsound.SND_ASYNC)
            except Exception:
                pass

    def toggle(self) -> bool:
        self.enabled = not self.enabled
        if self.enabled:
            self.play('pop')
        return self.enabled


class WindowsAudioService:
    """Layanan query master volume & peak amplitude audio Windows secara real-time via Core Audio / pycaw."""
    _instance = None
    _meter = None
    _speakers = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = WindowsAudioService()
        return cls._instance

    def __init__(self):
        self._init_pycaw()

    def _init_pycaw(self):
        try:
            import pycaw.pycaw as p
            from ctypes import cast, POINTER
            from comtypes import CLSCTX_ALL
            self._speakers = p.AudioUtilities.GetSpeakers()
            from pycaw.pycaw import IAudioMeterInformation
            meter = self._speakers._dev.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None)
            self._meter = cast(meter, POINTER(IAudioMeterInformation))
        except Exception:
            self._meter = None
            self._speakers = None

    def get_peak(self) -> float:
        if self._meter:
            try:
                return float(self._meter.GetPeakValue())
            except Exception:
                pass
        return 0.0

    def get_volume_info(self):
        """Mengembalikan (vol_percent: int, is_muted: bool)"""
        if self._speakers:
            try:
                vol = round(self._speakers.volume_percent)
                muted = bool(self._speakers.EndpointVolume.GetMute())
                return vol, muted
            except Exception:
                pass
        return None, None


class ClipboardSnippetItem(QFrame):
    """Item ringkas riwayat salin teks yang bisa disalin ulang dengan 1 klik."""
    def __init__(self, text: str, on_copy=None, on_delete=None, parent=None):
        super().__init__(parent)
        self.snippet_text = text
        self.on_copy = on_copy
        self.on_delete = on_delete
        
        self.setFixedHeight(28)
        self.setStyleSheet("""
            QFrame {
                background: #0E1729;
                border: 1px solid #1C2D4D;
                border-radius: 6px;
            }
            QFrame:hover {
                background: #15223D;
                border: 1px solid #38BDF8;
            }
        """)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(6)

        # Badge teks
        lbl_badge = QLabel("[TXT]", self)
        lbl_badge.setStyleSheet("color: #38BDF8; font-size: 10.5px; font-weight: 800; background: transparent; border: none;")

        # Teks preview
        clean_preview = text.replace('\n', ' ').replace('\r', '')
        if len(clean_preview) > 30:
            clean_preview = clean_preview[:27] + "..."
        lbl_text = QLabel(clean_preview, self)
        lbl_text.setStyleSheet("color: #e2e8f0; font-size: 11.5px; font-weight: 500; background: transparent; border: none;")

        # Tombol Salin Ulang
        btn_copy = QPushButton("Salin", self)
        btn_copy.setFixedSize(38, 18)
        btn_copy.setStyleSheet("""
            QPushButton {
                background: rgba(0, 229, 255, 0.15);
                color: #38BDF8;
                border-radius: 4px;
                font-size: 10.5px;
                font-weight: 700;
                border: 1px solid rgba(0, 229, 255, 0.3);
            }
            QPushButton:hover {
                background: rgba(0, 229, 255, 0.35);
            }
        """)
        if on_copy:
            btn_copy.clicked.connect(lambda: on_copy(self.snippet_text))

        # Tombol Hapus
        btn_del = QPushButton("✕", self)
        btn_del.setFixedSize(18, 18)
        btn_del.setStyleSheet("""
            QPushButton {
                background: rgba(222, 55, 48, 0.12);
                color: #DE3730;
                border-radius: 4px;
                font-size: 10.5px;
                font-weight: 700;
                border: 1px solid rgba(222, 55, 48, 0.25);
            }
            QPushButton:hover {
                background: rgba(239, 68, 68, 0.35);
            }
        """)
        if on_delete:
            btn_del.clicked.connect(lambda: on_delete(self.snippet_text))

        lay.addWidget(lbl_badge)
        lay.addWidget(lbl_text, 1)
        lay.addWidget(btn_copy)
        lay.addWidget(btn_del)


class CircularBatteryWidget(QWidget):
    """Indikator baterai NUSA/ReyLand: persentase + kapsul baterai horizontal bersih."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(68, 22)
        self.percent = 100
        self.is_plugged = True
        self.spin_angle = 0

        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._animate_spin)

    def update_status(self, percent: int, is_plugged: bool):
        self.percent = max(0, min(100, percent))
        self.is_plugged = is_plugged
        self.update()

    def _animate_spin(self):
        pass

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Left text: e.g., "79%"
        painter.setPen(QColor("#F8FAFC"))
        font = QFont("Segoe UI Variable Display", 10, QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.drawText(QRectF(0, 0, 32, self.height()), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{self.percent}%")

        # Right horizontal capsule battery icon (22 x 11 px)
        bx, by, bw, bh = 40.0, 5.0, 22.0, 12.0
        painter.setPen(QPen(QColor("#525866"), 1.1))
        painter.setBrush(QColor("#0E1729"))
        painter.drawRoundedRect(QRectF(bx, by, bw, bh), 3.0, 3.0)

        # Battery positive terminal nub
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#525866"))
        painter.drawRoundedRect(QRectF(bx + bw + 1.0, by + 3.2, 2.0, 4.6), 1.0, 1.0)

        # Fill bar
        fill_w = max(2.0, (bw - 3.0) * (self.percent / 100.0))
        if self.percent <= 20 and not self.is_plugged:
            fill_color = QColor("#DE3730")
        elif self.is_plugged:
            fill_color = QColor("#38BDF8")
        else:
            fill_color = QColor("#38BDF8")
        painter.setBrush(fill_color)
        painter.drawRoundedRect(QRectF(bx + 1.5, by + 1.5, fill_w, bh - 3.0), 1.8, 1.8)


class ModernEqualizer(QWidget):
    """Animasi batang gelombang suara saat musik aktif (efisien: timer hanya aktif saat terlihat)."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(18, 14)
        self.bars = [3, 8, 12, 5]
        self.directions = [1, -1, 1, -1]
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._animate_bars)

    def showEvent(self, event):
        super().showEvent(event)
        if not self.timer.isActive():
            self.timer.start(75)

    def hideEvent(self, event):
        super().hideEvent(event)
        if self.timer.isActive():
            self.timer.stop()

    def _animate_bars(self):
        peak = WindowsAudioService.get_instance().get_peak()
        max_h = 13
        min_h = 2
        if peak > 0.005:
            factors = [1.0, 0.75, 1.2, 0.65]
            for i in range(4):
                target = int(min_h + (max_h - min_h) * min(1.0, peak * 2.6 * factors[i]))
                diff = target - self.bars[i]
                step = int(diff * 0.45) if abs(diff) > 1 else (1 if diff > 0 else (-1 if diff < 0 else 0))
                self.bars[i] = max(min_h, min(max_h, self.bars[i] + step))
        else:
            for i in range(4):
                self.bars[i] += self.directions[i] * 2
                if self.bars[i] >= max_h:
                    self.bars[i] = max_h
                    self.directions[i] = -1
                elif self.bars[i] <= min_h:
                    self.bars[i] = min_h
                    self.directions[i] = 1
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bar_w = 2.5
        spacing = 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 229, 255))
        
        for i, h in enumerate(self.bars):
            x = i * (bar_w + spacing)
            y = (self.height() - h) // 2
            painter.drawRoundedRect(int(x), int(y), int(bar_w), int(h), 1, 1)


class CapsLockIconWidget(QWidget):
    """Ikon Caps Lock persis Figma: Kapsul Vertikal + Garis Horizontal."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(34, 16)
        self.is_on = True

    def set_state(self, is_on: bool):
        self.is_on = is_on
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        
        # Putih bersih saat ON, abu-abu redup saat OFF
        color = QColor(255, 255, 255, 255) if self.is_on else QColor(148, 163, 184, 140)
        painter.setBrush(color)
        
        # Kapsul Vertikal (Lebar 7, Tinggi 12, Radius 3.5)
        painter.drawRoundedRect(QRectF(3, 2, 7, 12), 3.5, 3.5)
        
        # Garis Horizontal (Lebar 9, Tinggi 3, Radius 1.5)
        painter.drawRoundedRect(QRectF(18, 6.5, 9, 3), 1.5, 1.5)


class CyanStatusDot(QWidget):
    """Titik status cyan glowing (#00E5FF) persis di sisi kanan desain Figma."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(14, 14)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        
        # Glow cyan lembut
        glow = QColor(0, 229, 255, 45)
        painter.setBrush(glow)
        painter.drawEllipse(QRectF(1, 1, 12, 12))
        
        # Titik inti cyan (#00E5FF)
        core = QColor(0, 229, 255, 255)
        painter.setBrush(core)
        painter.drawEllipse(QRectF(4, 4, 6, 6))


class DraggableFileItem(QFrame):
    """Item file di Drop Shelf yang bisa di-drag langsung keluar ke WhatsApp/Gmail/Explorer."""
    def __init__(self, file_path: str, on_delete=None, parent=None):
        super().__init__(parent)
        self.file_path = file_path
        self.on_delete = on_delete
        self.drag_start_pos = QPoint()
        
        self.setFixedHeight(28)
        self.setStyleSheet("""
            QFrame {
                background: #0E1729;
                border: 1px solid #1C2D4D;
                border-radius: 6px;
            }
            QFrame:hover {
                background: #15223D;
                border: 1px solid #38BDF8;
            }
        """)
        
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(6)
        
        # Badge ekstensi
        ext = os.path.splitext(file_path)[1].upper().replace('.', '') or 'FILE'
        lbl_ext = QLabel(f"[{ext[:4]}]", self)
        lbl_ext.setStyleSheet("color: #F8FAFC; font-size: 10.5px; font-weight: 800; background: transparent; border: none;")
        
        # Nama file + size
        name = os.path.basename(file_path)
        if len(name) > 20:
            name = name[:17] + "..."
        try:
            sz_kb = os.path.getsize(file_path) // 1024
            sz_txt = f"{sz_kb} KB" if sz_kb < 1024 else f"{sz_kb / 1024:.1f} MB"
        except Exception:
            sz_txt = ""
        
        display_text = f"{name} ({sz_txt})" if sz_txt else name
        lbl_name = QLabel(display_text, self)
        lbl_name.setStyleSheet("color: #ffffff; font-size: 11.5px; font-weight: 600; background: transparent; border: none;")
        lbl_name.setToolTip(file_path)
        
        # Tombol Reveal di Explorer
        btn_open = QPushButton("📂", self)
        btn_open.setFixedSize(20, 20)
        btn_open.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: none;
                font-size: 11.5px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.15);
                border-radius: 4px;
            }
        """)
        btn_open.setToolTip("Buka lokasi file di Explorer")
        btn_open.clicked.connect(self._reveal_in_explorer)
        
        # Tombol Salin Path
        btn_copy = QPushButton("📋", self)
        btn_copy.setFixedSize(20, 20)
        btn_copy.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: none;
                font-size: 11.5px;
            }
            QPushButton:hover {
                background: rgba(255, 255, 255, 0.15);
                border-radius: 4px;
            }
        """)
        btn_copy.setToolTip("Salin full path ke clipboard")
        btn_copy.clicked.connect(self._copy_path)
        
        # Tombol Hapus
        btn_del = QPushButton("✕", self)
        btn_del.setFixedSize(18, 18)
        btn_del.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: #DE3730;
                border: none;
                font-size: 11.5px;
                font-weight: bold;
            }
            QPushButton:hover {
                background: rgba(239, 68, 68, 0.2);
                border-radius: 4px;
            }
        """)
        btn_del.setToolTip("Hapus dari Shelf")
        if self.on_delete:
            btn_del.clicked.connect(lambda: self.on_delete(self.file_path))
            
        lay.addWidget(lbl_ext)
        lay.addWidget(lbl_name)
        lay.addStretch()
        lay.addWidget(btn_open)
        lay.addWidget(btn_copy)
        lay.addWidget(btn_del)
        
    def _reveal_in_explorer(self):
        try:
            import subprocess
            if os.path.exists(self.file_path):
                subprocess.Popen(f'explorer /select,"{os.path.abspath(self.file_path)}"')
        except Exception:
            pass

    def _copy_path(self):
        try:
            QApplication.clipboard().setText(self.file_path)
        except Exception:
            pass

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_start_pos = event.pos()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not (event.buttons() & Qt.MouseButton.LeftButton):
            return
        if (event.pos() - self.drag_start_pos).manhattanLength() < 5:
            return
        if not os.path.exists(self.file_path):
            return

        # Memulai Drag-Out nyata ke aplikasi luar (WhatsApp Web, Gmail, File Explorer)
        drag = QDrag(self)
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(os.path.abspath(self.file_path))])
        drag.setMimeData(mime)

        pix = QPixmap(100, 26)
        pix.fill(QColor(8, 15, 38))
        drag.setPixmap(pix)
        drag.exec(Qt.DropAction.CopyAction)


class JarvisTextInput(QFrame):
    """Bar input teks mini untuk mengetik instruksi ke JARVIS tanpa mikrofon."""
    def __init__(self, on_submit, parent=None):
        super().__init__(parent)
        self.on_submit = on_submit
        
        self.setFixedHeight(30)
        self.setStyleSheet("""
            QFrame {
                background: #050A14;
                border: 1.2px solid #1C2D4D;
                border-radius: 8px;
            }
            QFrame:focus-within {
                border: 1.2px solid #38BDF8;
            }
        """)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 2, 6, 2)
        lay.setSpacing(6)
        
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("Ketik instruksi ke JARVIS lalu Enter...")
        self.edit.setStyleSheet("""
            QLineEdit {
                background: transparent;
                border: none;
                color: #ffffff;
                font-size: 11px;
                font-family: 'Segoe UI Variable Display', 'Segoe UI', sans-serif;
            }
        """)
        self.edit.returnPressed.connect(self._handle_submit)
        
        btn_send = QPushButton("➤", self)
        btn_send.setFixedSize(22, 22)
        btn_send.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_send.setStyleSheet("""
            QPushButton {
                background: #0E1729;
                color: #38BDF8;
                border-radius: 5px;
                border: 1px solid #38BDF8;
                font-size: 11px;
                font-weight: bold;
                padding-bottom: 2px;
            }
            QPushButton:hover {
                background: #38BDF8;
                color: #050A14;
            }
        """)
        btn_send.setToolTip("Kirim perintah ke JARVIS")
        btn_send.clicked.connect(self._handle_submit)
        
        lay.addWidget(self.edit)
        lay.addWidget(btn_send)
        
    def _handle_submit(self):
        text = self.edit.text().strip()
        if text:
            self.edit.clear()
            self.on_submit(text)


class NarutoDojutsuWidget(QWidget):
    """Animasi Mata Dōjutsu Sasuke V6 (Sleek Piercing Eyes, Terpusat Vertikal, EMS & Glossy Rinnegan)."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(100, 30)
        self.eyelid_factor = 0.0
        self.target_eyelid = 0.0
        self.tomoe_angle = 0.0
        self.look_offset_x = 0.0
        self.is_active = False

        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._animate_frame)

        self.seq_step = 0
        self.seq_timer = QTimer(self)
        self.seq_timer.timeout.connect(self._step_sequence)

    def awaken(self, duration_sec: int = 35):
        self.is_active = True
        self.eyelid_factor = 0.0
        self.target_eyelid = 1.0
        self.look_offset_x = 0.0
        self.seq_step = 0
        self.seq_timer.start(2200)
        if not self.anim_timer.isActive():
            self.anim_timer.start(33)

    def sleep(self):
        self.is_active = False
        self.target_eyelid = 0.0
        self.seq_timer.stop()
        if not self.anim_timer.isActive():
            self.anim_timer.start(33)

    def _step_sequence(self):
        if not self.is_active:
            return
        self.seq_step = (self.seq_step + 1) % 6
        if self.seq_step == 1:
            self.look_offset_x = -2.0
        elif self.seq_step == 2:
            self.look_offset_x = 2.0
        elif self.seq_step == 3:
            self.look_offset_x = 0.0
        elif self.seq_step == 4:
            self.eyelid_factor = 0.12
        elif self.seq_step == 5:
            self.look_offset_x = 0.0

    def _animate_frame(self):
        diff = self.target_eyelid - self.eyelid_factor
        if abs(diff) > 0.02:
            self.eyelid_factor += diff * 0.16
        else:
            self.eyelid_factor = self.target_eyelid
            if not self.is_active and self.eyelid_factor == 0.0:
                self.anim_timer.stop()
                self.update()
                return
        self.tomoe_angle = (self.tomoe_angle + 1.5) % 360
        self.update()

    def _sleek_eye_path(self, cx: float, cy: float, is_left: bool, ef: float):
        w_half = 17.5
        h_up = 6.2 * ef
        h_dn = 6.5 * ef
        if is_left:
            p_out = QPointF(cx - w_half, cy - 2.8)
            p_in = QPointF(cx + w_half - 1.5, cy + 2.2)
            c_up1 = QPointF(cx - 8.0, cy - h_up)
            c_up2 = QPointF(cx + 6.0, cy - h_up * 0.45)
            c_dn = QPointF(cx - 1.0, cy + h_dn)
            path = QPainterPath()
            path.moveTo(p_out)
            path.cubicTo(c_up1, c_up2, p_in)
            path.quadTo(c_dn, p_out)
            return path, p_out, p_in, c_up1, c_up2, c_dn
        else:
            p_in = QPointF(cx - w_half + 1.5, cy + 2.2)
            p_out = QPointF(cx + w_half, cy - 2.8)
            c_up1 = QPointF(cx - 6.0, cy - h_up * 0.45)
            c_up2 = QPointF(cx + 8.0, cy - h_up)
            c_dn = QPointF(cx + 1.0, cy + h_dn)
            path = QPainterPath()
            path.moveTo(p_in)
            path.cubicTo(c_up1, c_up2, p_out)
            path.quadTo(c_dn, p_in)
            return path, p_in, p_out, c_up1, c_up2, c_dn

    def _draw_socket_mist(self, painter: QPainter, cx: float, cy: float):
        mist = QRadialGradient(cx, cy, 21.0)
        mist.setColorAt(0.0, QColor(255, 255, 255, 30))
        mist.setColorAt(0.65, QColor(180, 190, 210, 10))
        mist.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(mist)
        painter.drawEllipse(QPointF(cx, cy), 21.0, 12.0)

    def _draw_crease_and_lashes(self, painter: QPainter, cx: float, cy: float, is_left: bool, ef: float, p1, p2, cu1, cu2):
        crease = QPainterPath()
        if is_left:
            crease.moveTo(p1.x() + 1.0, p1.y() - 2.8)
            crease.cubicTo(cu1.x(), cu1.y() - 2.2, cu2.x(), cu2.y() - 2.2, p2.x() - 2.0, p2.y() - 3.2)
        else:
            crease.moveTo(p1.x() + 2.0, p1.y() - 3.2)
            crease.cubicTo(cu1.x(), cu1.y() - 2.2, cu2.x(), cu2.y() - 2.2, p2.x() - 1.0, p2.y() - 2.8)
        painter.setPen(QPen(QColor(150, 155, 168, 110), 0.7))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(crease)

        painter.setPen(QPen(QColor(15, 15, 20, 210), 0.85))
        if is_left:
            bx, by = cx - 9.0, cy + 4.0 * ef
            painter.drawLine(QPointF(bx, by), QPointF(bx - 1.5, by + 2.0))
            painter.drawLine(QPointF(bx + 3.0, by + 0.5), QPointF(bx + 2.0, by + 2.2))
        else:
            bx, by = cx + 9.0, cy + 4.0 * ef
            painter.drawLine(QPointF(bx, by), QPointF(bx + 1.5, by + 2.0))
            painter.drawLine(QPointF(bx - 3.0, by + 0.5), QPointF(bx - 2.0, by + 2.2))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cy = self.height() / 2.0 - 0.5
        ef = max(0.05, min(1.0, self.eyelid_factor))

        # 1. MATA KIRI: SASUKE ETERNAL MANGEKYŌ SHARINGAN
        cx_l = 26.0
        self._draw_socket_mist(painter, cx_l, cy)
        ep_l, p1_l, p2_l, cu1_l, cu2_l, cdn_l = self._sleek_eye_path(cx_l, cy, True, ef)
        painter.save()
        painter.setClipPath(ep_l)

        sclera_grad = QLinearGradient(cx_l, cy - 8, cx_l, cy + 8)
        sclera_grad.setColorAt(0.0, QColor(195, 205, 220))
        sclera_grad.setColorAt(0.35, QColor(248, 250, 255))
        sclera_grad.setColorAt(1.0, QColor(232, 238, 246))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(sclera_grad)
        painter.drawPath(ep_l)

        ix_l = cx_l + self.look_offset_x
        iy_l = cy + 0.2
        r_iris = 6.6

        painter.setBrush(QColor(10, 6, 10))
        painter.setPen(QPen(QColor(25, 5, 10), 0.6))
        painter.drawEllipse(QPointF(ix_l, iy_l), r_iris, r_iris)

        for i in range(3):
            painter.save()
            painter.translate(ix_l, iy_l)
            painter.rotate(self.tomoe_angle + i * 60.0)
            petal = QPainterPath()
            pr = r_iris * 0.88
            pw = r_iris * 0.34
            petal.moveTo(0, -pr)
            petal.quadTo(pw, 0, 0, pr)
            petal.quadTo(-pw, 0, 0, -pr)
            painter.setPen(QPen(QColor(255, 42, 52), 1.15))
            painter.setBrush(QColor(220, 18, 28, 220))
            painter.drawPath(petal)
            painter.restore()

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(10, 6, 10))
        painter.drawEllipse(QPointF(ix_l, iy_l), 2.0, 2.0)
        painter.setBrush(QColor(255, 38, 48))
        painter.drawEllipse(QPointF(ix_l, iy_l), 1.1, 1.1)

        painter.setPen(QPen(QColor(0, 0, 0, 95), 1.8))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(ep_l)
        painter.restore()

        up_l = QPainterPath()
        up_l.moveTo(p1_l)
        up_l.cubicTo(cu1_l, cu2_l, p2_l)
        pen_up = QPen(QColor(6, 6, 10), 2.2)
        pen_up.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen_up)
        painter.drawPath(up_l)

        dn_l = QPainterPath()
        dn_l.moveTo(p1_l)
        dn_l.quadTo(cdn_l, p2_l)
        painter.setPen(QPen(QColor(15, 18, 25, 220), 1.0))
        painter.drawPath(dn_l)
        self._draw_crease_and_lashes(painter, cx_l, cy, True, ef, p1_l, p2_l, cu1_l, cu2_l)

        # 2. MATA KANAN: GLOSSY PURPLE RINNEGAN WITH SPECULAR GLINT
        cx_r = 74.0
        self._draw_socket_mist(painter, cx_r, cy)
        ep_r, p1_r, p2_r, cu1_r, cu2_r, cdn_r = self._sleek_eye_path(cx_r, cy, False, ef)
        painter.save()
        painter.setClipPath(ep_r)

        ix_r = cx_r + self.look_offset_x
        iy_r = cy + 0.2

        rin_bg = QRadialGradient(ix_r, iy_r, 17.5)
        rin_bg.setColorAt(0.0, QColor(185, 85, 255))
        rin_bg.setColorAt(0.5, QColor(145, 42, 230))
        rin_bg.setColorAt(0.85, QColor(102, 22, 178))
        rin_bg.setColorAt(1.0, QColor(72, 14, 130))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(rin_bg)
        painter.drawPath(ep_r)

        lid_shadow = QLinearGradient(cx_r, cy - 8, cx_r, cy + 2)
        lid_shadow.setColorAt(0.0, QColor(15, 4, 30, 125))
        lid_shadow.setColorAt(1.0, QColor(15, 4, 30, 0))
        painter.setBrush(lid_shadow)
        painter.drawPath(ep_r)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(22, 6, 40, 190), 0.75))
        for rr in [3.5, 6.2, 9.2, 12.4, 15.6]:
            painter.drawEllipse(QPointF(ix_r, iy_r), rr, rr)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(8, 2, 14))
        painter.drawEllipse(QPointF(ix_r, iy_r), 1.9, 1.9)

        for r_ring, offset in [(6.2, 0.0), (12.4, 60.0)]:
            for i in range(3):
                deg = self.tomoe_angle + offset + i * 120.0
                rad = math.radians(deg)
                tx, ty = ix_r + r_ring * math.cos(rad), iy_r + r_ring * math.sin(rad)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(8, 2, 14))
                painter.drawEllipse(QPointF(tx, ty), 1.1, 1.1)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 240))
        painter.drawEllipse(QPointF(ix_r + 3.0, iy_r - 2.6), 1.3, 1.0)
        painter.restore()

        up_r = QPainterPath()
        up_r.moveTo(p1_r)
        up_r.cubicTo(cu1_r, cu2_r, p2_r)
        painter.setPen(pen_up)
        painter.drawPath(up_r)

        dn_r = QPainterPath()
        dn_r.moveTo(p1_r)
        dn_r.quadTo(cdn_r, p2_r)
        painter.setPen(QPen(QColor(15, 10, 25, 220), 1.0))
        painter.drawPath(dn_r)
        self._draw_crease_and_lashes(painter, cx_r, cy, False, ef, p1_r, p2_r, cu1_r, cu2_r)




class CyberKitsuneWidget(QWidget):
    """Maskot Orisinal 3D Cyber-Kitsune (Deep Navy Shell + 3D Bevel + Moods Normal/Charging/Low Battery)."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(104, 32)
        self.blink_factor = 1.0
        self.target_blink = 1.0
        self.look_offset_x = 0.0
        self.is_active = False
        self.mood = "normal"  # "normal" | "charging" | "low_battery"
        self.seq_step = 0

        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._animate_frame)

        self.seq_timer = QTimer(self)
        self.seq_timer.timeout.connect(self._step_sequence)

    def set_mood(self, mood: str):
        if mood in ("normal", "charging", "low_battery") and self.mood != mood:
            self.mood = mood
            self.update()

    def awaken(self, duration_sec: int = 35):
        self.is_active = True
        self.blink_factor = 0.1
        self.target_blink = 1.0
        self.look_offset_x = 0.0
        self.seq_step = 0
        self.seq_timer.start(2100)
        if not self.anim_timer.isActive():
            self.anim_timer.start(33)

    def sleep(self):
        self.is_active = False
        self.target_blink = 0.0
        self.seq_timer.stop()
        if not self.anim_timer.isActive():
            self.anim_timer.start(33)

    def _step_sequence(self):
        if not self.is_active:
            return
        self.seq_step = (self.seq_step + 1) % 6
        if self.seq_step == 1:
            self.look_offset_x = -2.2
        elif self.seq_step == 2:
            self.look_offset_x = 2.2
        elif self.seq_step == 3:
            self.look_offset_x = 0.0
        elif self.seq_step == 4:
            self.blink_factor = 0.08
        elif self.seq_step == 5:
            self.look_offset_x = 0.0

    def _animate_frame(self):
        diff = self.target_blink - self.blink_factor
        if abs(diff) > 0.03:
            self.blink_factor += diff * 0.22
        else:
            self.blink_factor = self.target_blink
            if not self.is_active and self.blink_factor == 0.0:
                self.anim_timer.stop()
                self.update()
                return
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx = self.width() / 2.0
        cy = self.height() / 2.0 + 1.0
        bf = max(0.08, min(1.0, self.blink_factor))

        # 3D Sculpted Fox Ears (Deep Navy Shell + 3D Edge Highlight)
        ear_l = QPainterPath()
        ear_l.moveTo(cx - 25, cy - 12)
        ear_l.lineTo(cx - 11, cy - 4)
        ear_l.lineTo(cx - 21, cy + 3)
        ear_l.closeSubpath()

        ear_r = QPainterPath()
        ear_r.moveTo(cx + 25, cy - 12)
        ear_r.lineTo(cx + 11, cy - 4)
        ear_r.lineTo(cx + 21, cy + 3)
        ear_r.closeSubpath()

        ear_grad = QLinearGradient(0, cy - 12, 0, cy + 3)
        ear_grad.setColorAt(0.0, QColor("#243963"))
        ear_grad.setColorAt(1.0, QColor("#0E1729"))
        p.setPen(QPen(QColor("#2C4675"), 1.0))
        p.setBrush(ear_grad)
        p.drawPath(ear_l)
        p.drawPath(ear_r)

        # Inner Ear Accent Slit
        accent_color = QColor("#F59E0B") if self.mood == "low_battery" else QColor("#38BDF8")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(accent_color.red(), accent_color.green(), accent_color.blue(), 80))
        in_l = QPainterPath()
        in_l.moveTo(cx - 22, cy - 9)
        in_l.lineTo(cx - 14, cy - 4)
        in_l.lineTo(cx - 19, cy + 0)
        in_l.closeSubpath()
        in_r = QPainterPath()
        in_r.moveTo(cx + 22, cy - 9)
        in_r.lineTo(cx + 14, cy - 4)
        in_r.lineTo(cx + 19, cy + 0)
        in_r.closeSubpath()
        p.drawPath(in_l)
        p.drawPath(in_r)

        # 3D Machined Fox Head Silhouette
        head = QPainterPath()
        head.moveTo(cx - 18, cy - 4.5)
        head.quadTo(QPointF(cx, cy - 10), QPointF(cx + 18, cy - 4.5))
        head.lineTo(cx + 14.5, cy + 6.5)
        head.lineTo(cx, cy + 11.5)
        head.lineTo(cx - 14.5, cy + 6.5)
        head.closeSubpath()

        head_grad = QLinearGradient(0, cy - 10, 0, cy + 12)
        head_grad.setColorAt(0.0, QColor("#162442"))
        head_grad.setColorAt(0.6, QColor("#0E1729"))
        head_grad.setColorAt(1.0, QColor("#050A14"))
        p.setPen(QPen(QColor("#243963"), 1.0))
        p.setBrush(head_grad)
        p.drawPath(head)

        # Recessed Visor Faceplate (#03060C)
        visor = QPainterPath()
        visor.addRoundedRect(QRectF(cx - 13.5, cy - 4.5, 27.0, 9.5), 4.0, 4.0)
        p.setPen(QPen(QColor("#1C2D4D"), 0.7))
        p.setBrush(QColor("#03060C"))
        p.drawPath(visor)

        # Expressive Mood Eyes inside Dark Visor
        lx = cx - 7.0 + self.look_offset_x
        rx = cx + 7.0 + self.look_offset_x
        ey = cy + 0.3

        if self.mood == "charging":
            # Cheerful ^ ^ crescent eyes
            p.setPen(QPen(QColor("#38BDF8"), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            arc_l = QPainterPath()
            arc_l.moveTo(lx - 3.5, ey + 1.2)
            arc_l.quadTo(QPointF(lx, ey - 3.2), QPointF(lx + 3.5, ey + 1.2))
            arc_r = QPainterPath()
            arc_r.moveTo(rx - 3.5, ey + 1.2)
            arc_r.quadTo(QPointF(rx, ey - 3.2), QPointF(rx + 3.5, ey + 1.2))
            p.drawPath(arc_l)
            p.drawPath(arc_r)
        else:
            eh = (1.6 if self.mood == "low_battery" else 3.2) * bf
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent_color)
            eye_l = QPainterPath()
            eye_l.moveTo(lx - 3.6, ey - eh * 0.5)
            eye_l.lineTo(lx + 3.0, ey + eh * 0.15)
            eye_l.lineTo(lx - 1.2, ey + eh)
            eye_l.closeSubpath()
            eye_r = QPainterPath()
            eye_r.moveTo(rx + 3.6, ey - eh * 0.5)
            eye_r.lineTo(rx - 3.0, ey + eh * 0.15)
            eye_r.lineTo(rx + 1.2, ey + eh)
            eye_r.closeSubpath()
            p.drawPath(eye_l)
            p.drawPath(eye_r)

        # Tiny Slate Silver Nose
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#94A3B8"))
        nose = QPainterPath()
        nose.moveTo(cx - 2.0, cy + 6.5)
        nose.lineTo(cx + 2.0, cy + 6.5)
        nose.lineTo(cx, cy + 8.5)
        nose.closeSubpath()
        p.drawPath(nose)


class SolarArcWidget(QWidget):
    """Animated Real-Time Solar & Lunar Arc Widget untuk Tab Prayer."""
    def __init__(self, prayer_manager, parent=None):
        super().__init__(parent)
        self.prayer_manager = prayer_manager
        self.setFixedHeight(62)

    def _to_mins(self, hhmm: str, default_mins: int) -> int:
        try:
            parts = hhmm.strip().split(":")
            return int(parts[0]) * 60 + int(parts[1])
        except Exception:
            return default_mins

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = float(self.width())
        h = float(self.height())
        margin_x = 58.0
        horizon_y = h - 14.0
        arc_w = max(80.0, w - 2 * margin_x)
        arc_h = horizon_y - 12.0

        # Horizon hairline
        p.setPen(QPen(QColor("#1C2D4D"), 1.2))
        p.drawLine(QPointF(margin_x - 10, horizon_y), QPointF(w - margin_x + 10, horizon_y))

        subuh_str = self.prayer_manager.schedule.get("Subuh", "04:12")
        maghrib_str = self.prayer_manager.schedule.get("Maghrib", "17:52")

        p.setPen(QColor("#94A3B8"))
        p.setFont(QFont("Segoe UI Variable Display", 8, QFont.Weight.Medium))
        p.drawText(QRectF(4, horizon_y - 8, margin_x - 16, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, subuh_str)
        p.drawText(QRectF(w - margin_x + 12, horizon_y - 8, margin_x - 16, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, maghrib_str)

        now = datetime.now()
        cur_m = now.hour * 60 + now.minute
        subuh_m = self._to_mins(subuh_str, 252)
        maghrib_m = self._to_mins(maghrib_str, 1072)

        is_day = subuh_m <= cur_m <= maghrib_m
        if is_day:
            progress = max(0.0, min(1.0, (cur_m - subuh_m) / max(1, maghrib_m - subuh_m)))
        else:
            night_len = (1440 - maghrib_m) + subuh_m
            elapsed = (cur_m - maghrib_m) if cur_m > maghrib_m else (1440 - maghrib_m + cur_m)
            progress = max(0.0, min(1.0, elapsed / max(1, night_len)))

        arc_rect = QRectF(margin_x, horizon_y - arc_h, arc_w, arc_h * 2.0)
        dash_pen = QPen(QColor("#243963"), 1.3, Qt.PenStyle.DashLine)
        p.setPen(dash_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(arc_rect, 0 * 16, 180 * 16)

        trail_color = QColor("#F59E0B") if is_day else QColor("#CBD5E1")
        p.setPen(QPen(trail_color, 2.0))
        span_deg = -int(180 * progress)
        p.drawArc(arc_rect, 180 * 16, span_deg * 16)

        angle_rad = math.pi * (1.0 - progress)
        ox = margin_x + (arc_w / 2.0) + (arc_w / 2.0) * math.cos(angle_rad)
        oy = horizon_y - arc_h * math.sin(angle_rad)

        halo = QRadialGradient(ox, oy, 12.0)
        if is_day:
            halo.setColorAt(0.0, QColor(245, 158, 11, 110))
            halo.setColorAt(1.0, QColor(245, 158, 11, 0))
        else:
            halo.setColorAt(0.0, QColor(203, 213, 225, 80))
            halo.setColorAt(1.0, QColor(203, 213, 225, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(ox, oy), 12.0, 12.0)

        p.setBrush(QColor("#F59E0B") if is_day else QColor("#CBD5E1"))
        p.drawEllipse(QPointF(ox, oy), 5.0, 5.0)


class FALConfigManager:
    """Manajer konfigurasi lokal & persistensi pengaturan FAL."""
    _config_path = os.path.join(os.path.dirname(__file__), "config_fal.json")
    _defaults = {
        "sfx_enabled": True,
        "eye_cycle_minutes": 0,
        "caps_hud_enabled": True,
        "volume_hud_enabled": True,
        "fullscreen_autohide": True,
        "prayer_alert_enabled": True
    }

    @classmethod
    def load(cls) -> dict:
        try:
            if os.path.exists(cls._config_path):
                with open(cls._config_path, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                    merged = dict(cls._defaults)
                    merged.update(cfg)
                    return merged
        except Exception:
            pass
        return dict(cls._defaults)

    @classmethod
    def save(cls, config: dict):
        try:
            with open(cls._config_path, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=2)
        except Exception:
            pass


class FALTasksManager:
    """Penyimpan daftar tugas / catatan to-do FAL lokal persis referensi gambar."""
    _file = os.path.join(os.path.dirname(__file__), "tasks_fal.json")
    _defaults = [
        {"text": "kunjungan edukasi", "done": False},
        {"text": "mukhayam icb", "done": False}
    ]

    @classmethod
    def load(cls) -> list:
        try:
            if os.path.exists(cls._file):
                with open(cls._file, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return list(cls._defaults)

    @classmethod
    def save(cls, tasks: list):
        try:
            with open(cls._file, "w", encoding="utf-8") as f:
                json.dump(tasks, f, indent=2)
        except Exception:
            pass


class TaskItemWidget(QFrame):
    """Satu baris item checklist tugas persis desain referensi."""
    def __init__(self, task_data: dict, on_toggle=None, on_delete=None, parent=None):
        super().__init__(parent)
        self.task_data = task_data
        self.on_toggle = on_toggle
        self.on_delete = on_delete
        
        self.setFixedHeight(22)
        self.setStyleSheet("background: transparent; border: none;")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)

        is_done = task_data.get("done", False)
        self.btn_check = QPushButton("●" if is_done else "○", self)
        self.btn_check.setFixedSize(14, 14)
        self.btn_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                color: {'#34d399' if is_done else '#94a3b8'};
                border: none;
                font-size: 11px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                color: #38BDF8;
            }}
        """)
        if on_toggle:
            self.btn_check.clicked.connect(lambda: on_toggle(self.task_data))

        text = task_data.get("text", "")
        self.lbl_text = QLabel(text, self)
        if is_done:
            self.lbl_text.setStyleSheet("color: #64748b; font-size: 11px; text-decoration: line-through;")
        else:
            self.lbl_text.setStyleSheet("color: #e2e8f0; font-size: 11px;")

        btn_del = QPushButton("✕", self)
        btn_del.setFixedSize(12, 12)
        btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_del.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: #64748b;
                border: none;
                font-size: 8px;
                font-weight: bold;
            }
            QPushButton:hover {
                color: #DE3730;
            }
        """)
        if on_delete:
            btn_del.clicked.connect(lambda: on_delete(self.task_data))

        lay.addWidget(self.btn_check)
        lay.addWidget(self.lbl_text, 1)
        lay.addWidget(btn_del)


class FALIslandWindow(QWidget):
    media_updated_signal = pyqtSignal(object)
    bridge_signal = pyqtSignal(dict)
    prayer_alert_signal = pyqtSignal(str, str)
    prayer_update_signal = pyqtSignal()
    lyrics_updated_signal = pyqtSignal(list, list)
    lyrics_search_signal = pyqtSignal(list)

    def __init__(self):
        super().__init__()

        # Setup Window Properties (macOS Top Notch - Nempel Bezel Atas)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAcceptDrops(True)

        # Enforce Topmost Pinning Timer (agar tidak pernah tertutup jendela lain)
        self.topmost_timer = QTimer(self)
        self.topmost_timer.timeout.connect(self._assert_topmost)
        self.topmost_timer.start(500)

        # Island Dimensions (Ukuran diperpendek persis NUSA & macOS Dynamic Island: 148 x 32 px, Banner 320 x 32 px)
        self.w_idle = 224
        self.h_idle = 38

        self.w_media = 400
        self.h_media = 38

        self.w_expanded = 660
        self.h_expanded = 280

        # Memuat Pengaturan Lokal FAL
        self.config = FALConfigManager.load()
        self.last_active_tab = 0
        HapticSoundService.get_instance().enabled = self.config.get("sfx_enabled", True)

        self.w_banner = 400
        self.h_banner = 38

        self.current_state = "IDLE"
        self.is_hovered = False
        self.is_fullscreen_hidden = False
        self.current_media = MediaInfo()
        self.dropped_files = []

        # JARVIS State
        self.jarvis_state = "STANDBY"
        self.jarvis_glow_pulse = 0
        self.pulse_timer = QTimer(self)
        self.pulse_timer.timeout.connect(self._update_pulse)
        self.pulse_timer.start(50)

        # Productivity Timer State
        self.focus_seconds = 25 * 60
        self.focus_running = False
        self.focus_timer = QTimer(self)
        self.focus_timer.timeout.connect(self._tick_focus)

        self.corner_radius = 20

        # Animation Setup (Smooth Centered Downward Expansion — Zero Sideways Glitch)
        self._pad_x = 18  # Transparent padding for concave top ears & 3D drop shadow
        self._pad_b = 14  # Bottom shadow padding
        self._anim_w = float(self.w_idle)
        self._anim_h = float(self.h_idle)
        self._anim_start_w = self.w_idle
        self._anim_start_h = self.h_idle
        self._anim_end_w = self.w_idle
        self._anim_end_h = self.h_idle
        self.anim = QVariantAnimation(self)
        self.anim.setEasingCurve(QEasingCurve.Type.OutQuart)
        self.anim.setDuration(240)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.valueChanged.connect(self._on_morph_tick)
        self.anim.finished.connect(self._on_morph_finished)

        # Hover Leave Grace Timer (100ms anti-flicker ala ReyLand/NUSA)
        self._hover_leave_timer = QTimer(self)
        self._hover_leave_timer.setSingleShot(True)
        self._hover_leave_timer.timeout.connect(self._perform_leave_collapse)

        # Auto-Collapse Timer
        self.auto_collapse_timer = QTimer(self)
        self.auto_collapse_timer.setSingleShot(True)
        self.auto_collapse_timer.timeout.connect(self._on_auto_collapse)

        # Clock & Battery Refresher
        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self._refresh_status_glance)
        self.clock_timer.start(1000)

        # Caps Lock & Keyboard Real-time Monitor (macOS Style HUD & PrtSc Hook)
        self.last_caps_state = (ctypes.windll.user32.GetKeyState(0x14) & 1) != 0
        self.last_prtsc_state = False
        self.caps_timer = QTimer(self)
        self.caps_timer.timeout.connect(self._check_system_keys)
        self.caps_timer.start(80)

        # Volume & Mute Real-time Monitor (macOS Style HUD Persis Desain Figma)
        self.last_vol = None
        self.last_mute = None

        # Clipboard History Monitor (Menampung teks transit terakhir)
        self.clipboard_history = []
        self.shelf_mode = "FILES"
        try:
            QApplication.clipboard().dataChanged.connect(self._on_clipboard_changed)
        except Exception:
            pass

        # Siklus Bergantian Jam Digital & Mata FAL Naruto (Default Mati, dapat diaktifkan di Pengaturan)
        self.eye_cycle_seconds = 0
        self.eye_cycle_interval = self.config.get("eye_cycle_minutes", 0) * 60
        self.eye_awakening_timer = QTimer(self)
        self.eye_awakening_timer.timeout.connect(self._check_eye_cycle)
        self.eye_awakening_timer.start(1000)

        self.eye_collapse_timer = QTimer(self)
        self.eye_collapse_timer.setSingleShot(True)
        self.eye_collapse_timer.timeout.connect(self._sleep_eyes)

        # Screen Geometry: Bezel y = 0
        screen = QApplication.primaryScreen().geometry()
        self.screen_width = screen.width()
        init_x = (self.screen_width - self.w_idle) // 2
        self.setGeometry(init_x, 0, self.w_idle, self.h_idle)

        # Banner Message State
        self.banner_title = ""
        self.banner_message = ""

        # Connect Signals
        self.media_updated_signal.connect(self.on_media_update)
        self.bridge_signal.connect(self.handle_bridge_payload)
        self.prayer_alert_signal.connect(self._on_prayer_alert)
        self.prayer_update_signal.connect(self._on_prayer_schedule_updated)
        self.lyrics_updated_signal.connect(self._on_lyrics_loaded)
        self.lyrics_search_signal.connect(self._on_lyrics_search_results)
        self.current_lyrics = []
        self._last_lyric_track = ""
        self.lyric_tick_timer = QTimer(self)
        self.lyric_tick_timer.timeout.connect(self._tick_lyrics_ui)
        self.lyric_tick_timer.start(500)

        # Inisialisasi Prayer Schedule Manager sebelum UI dibangun
        self.prayer_manager = PrayerScheduleManager(
            on_prayer_alert=lambda p, c: self.prayer_alert_signal.emit(p, c)
        )
        self.prayer_manager.start()

        # Build UI Structure
        self._init_ui()

        # Start Background Services
        self.media_watcher = WindowsMediaWatcher(on_update=lambda m: self.media_updated_signal.emit(m))
        self.media_watcher.start()

        self.bridge_server = FALBridgeServer(callback=lambda p: self.bridge_signal.emit(p))
        self.bridge_server.start()

        # MUNCUL DIAWAL SAAT FAL ON (Startup Awakening Greeting 25 Detik)
        QTimer.singleShot(400, lambda: self.trigger_eye_awakening(duration_sec=25))

    def _on_prayer_alert(self, prayer_name: str, city: str):
        """Memunculkan notifikasi waktu sholat tiba di notch."""
        self.show_banner(
            banner_type="icon",
            icon="•",
            message=f"Waktu {prayer_name} ({city})",
            duration_sec=8.0
        )

    def _on_prayer_schedule_updated(self):
        if hasattr(self, 'lbl_prayer_loc'):
            self.lbl_prayer_loc.setText(self.prayer_manager.city)
        if hasattr(self, 'prayer_labels') and hasattr(self, 'prayer_cards'):
            next_name, _ = self.prayer_manager.get_next_prayer()
            for p_name, (lbl_name, lbl_time) in self.prayer_labels.items():
                lbl_time.setText(self.prayer_manager.schedule.get(p_name, "--:--"))
                card = self.prayer_cards.get(p_name)
                is_next = (p_name == next_name)
                lbl_name.setText(p_name)
                if is_next:
                    if card:
                        card.setStyleSheet("""
                            QFrame {
                                background: #0E1729;
                                border-radius: 6px;
                                border: 1.2px solid #38BDF8;
                                padding: 2px 4px;
                            }
                        """)
                    lbl_name.setStyleSheet("color: #F8FAFC; font-size: 10.5px; font-weight: 700;")
                    lbl_time.setStyleSheet("color: #ffffff; font-size: 11.5px; font-weight: 800;")
                else:
                    if card:
                        card.setStyleSheet("""
                            QFrame {
                                background: #050A14;
                                border-radius: 6px;
                                border: 1px solid #0E1729;
                                padding: 2px 4px;
                            }
                        """)
                    lbl_name.setStyleSheet("color: #64748b; font-size: 10.5px; font-weight: 600;")
                    lbl_time.setStyleSheet("color: #94a3b8; font-size: 11.5px; font-weight: 700;")

    def _manual_refresh_location(self):
        def _bg():
            if self.prayer_manager.update_location_network():
                self.prayer_update_signal.emit()
        threading.Thread(target=_bg, daemon=True).start()

    def _assert_topmost(self):
        # 1. Smart Autohide saat Game / Video YouTube Fullscreen
        is_fs = is_foreground_fullscreen(int(self.winId()))
        if is_fs and not self.is_hovered:
            if not self.is_fullscreen_hidden:
                self.is_fullscreen_hidden = True
                target_rect = QRect(self.x(), -self.height(), self.width(), self.height())
                self.anim.stop()
                self.anim.setStartValue(self.geometry())
                self.anim.setEndValue(target_rect)
                self.anim.start()
            return
        elif not is_fs and self.is_fullscreen_hidden:
            self.is_fullscreen_hidden = False
            target_rect = QRect(self.x(), 0, self.width(), self.height())
            self.anim.stop()
            self.anim.setStartValue(self.geometry())
            self.anim.setEndValue(target_rect)
            self.anim.start()

        if self.isVisible() and not self.is_fullscreen_hidden:
            enforce_win32_topmost(self.winId())
            self.raise_()

    def showEvent(self, event):
        super().showEvent(event)
        enforce_win32_topmost(self.winId())
        self.raise_()

    def _tick_focus(self):
        if self.focus_seconds > 0:
            self.focus_seconds -= 1
            mins = self.focus_seconds // 60
            secs = self.focus_seconds % 60
            self.btn_focus.setText(f"⏱ {mins:02d}:{secs:02d}")
        else:
            self.focus_running = False
            self.focus_timer.stop()
            self.btn_focus.setText("⏱ Selesai!")

    def _get_prayer_countdown(self) -> str:
        """Menghitung hitung mundur waktu sholat berikutnya secara real-time."""
        next_name, next_time = self.prayer_manager.get_next_prayer()
        if not next_time or next_time == "--:--":
            return ""
        now = datetime.now()
        try:
            th, tm = map(int, next_time.split(":"))
            target = now.replace(hour=th, minute=tm, second=0, microsecond=0)
            if target < now:
                target += timedelta(days=1)
            diff_secs = int((target - now).total_seconds())
            diff_mins = diff_secs // 60
            if diff_mins >= 60:
                hrs = diff_mins // 60
                rem_mins = diff_mins % 60
                return f"Menuju {next_name}: {hrs}j {rem_mins}m ({next_time})"
            else:
                return f"Menuju {next_name}: {diff_mins} menit lagi ({next_time})"
        except Exception:
            return f"Menuju {next_name} ({next_time})"

    def _refresh_status_glance(self):
        # Update jam di tengah
        self.center_clock.setText(datetime.now().strftime("%H:%M"))
        
        # Update buletan charging di sebelah kiri
        battery = psutil.sensors_battery()
        if battery:
            pct = int(battery.percent)
            plugged = bool(battery.power_plugged)
            self.charging_ring.update_status(pct, plugged)
            if hasattr(self, 'kitsune_mascot') and self.config.get("battery_moods", True):
                if plugged:
                    self.kitsune_mascot.set_mood("charging")
                elif pct <= 25:
                    self.kitsune_mascot.set_mood("low_battery")
                else:
                    self.kitsune_mascot.set_mood("normal")
        
        # Live Laptop Telemetry (CPU & RAM) untuk Tab Utilities
        if hasattr(self, 'lbl_cpu_ram'):
            cpu = psutil.cpu_percent()
            ram = psutil.virtual_memory().percent
            self.lbl_cpu_ram.setText(f"CPU: {int(cpu)}%  •  RAM: {int(ram)}%")

        # Live Countdown Sholat Berikutnya
        if hasattr(self, 'lbl_prayer_countdown'):
            self.lbl_prayer_countdown.setText(self._get_prayer_countdown())

    def _check_system_keys(self):
        try:
            # 1. Caps Lock HUD Monitor (Persis Desain Figma)
            current_caps = (ctypes.windll.user32.GetKeyState(0x14) & 1) != 0
            if current_caps != self.last_caps_state:
                self.last_caps_state = current_caps
                HapticSoundService.get_instance().play('pop')
                if self.config.get("caps_hud_enabled", True):
                    self.show_banner(
                        banner_type="caps",
                    message="Caps Lock ON" if current_caps else "Caps Lock OFF",
                    is_on=current_caps,
                    duration_sec=2.0
                )

            # 2. PrtSc Key Monitor (VK_SNAPSHOT = 0x2C)
            current_prtsc = (ctypes.windll.user32.GetAsyncKeyState(0x2C) & 0x8000) != 0
            if current_prtsc and not self.last_prtsc_state:
                HapticSoundService.get_instance().play('shutter')
                self._quick_screenshot()
            self.last_prtsc_state = current_prtsc

            # 3. Windows Master Volume & Mute HUD Monitor (Persis Desain Figma: 320 x 32 px)
            vol, is_muted = WindowsAudioService.get_instance().get_volume_info()
            if vol is not None:
                if self.last_vol is None:
                    self.last_vol = vol
                    self.last_mute = is_muted
                elif vol != self.last_vol or is_muted != self.last_mute:
                    self.last_vol = vol
                    self.last_mute = is_muted
                    HapticSoundService.get_instance().play('pop')
                    if is_muted:
                        if self.config.get("volume_hud_enabled", True):
                            self.show_banner(
                                banner_type="icon",
                                icon="🔇",
                            message="Audio Muted",
                            duration_sec=1.8
                        )
                    else:
                        icon = "🔊" if vol >= 66 else ("🔉" if vol >= 33 else "🔈")
                        if self.config.get("volume_hud_enabled", True):
                            self.show_banner(
                                banner_type="icon",
                                icon=icon,
                            message=f"Volume {vol}%",
                            duration_sec=1.8
                        )
        except Exception:
            pass

    def _check_eye_cycle(self):
        mins = self.config.get("eye_cycle_minutes", 0)
        if mins <= 0:
            return
        self.eye_cycle_seconds += 1
        if self.eye_cycle_seconds >= (mins * 60):
            self.eye_cycle_seconds = 0
            self.trigger_eye_awakening(duration_sec=35)

    def trigger_eye_awakening(self, duration_sec: int = 35, force_mode: str = None):
        """Membangunkan animasi notch (Sharingan & Rinnegan atau Maskot Cyber-Kitsune) tanpa indikator lain."""
        mode = force_mode or self.config.get("idle_anim_mode", "dojutsu")
        if mode == "off":
            return
        if self.current_state != "IDLE":
            self._morph_to("IDLE")
        if hasattr(self, 'bar_layout'):
            self.bar_layout.setStretch(0, 1)
        if hasattr(self, 'charging_ring'):
            self.charging_ring.setVisible(False)
        if hasattr(self, 'right_container'):
            self.right_container.setVisible(False)
        if mode == "kitsune" and hasattr(self, 'kitsune_mascot'):
            self.center_stack.setCurrentIndex(2)
            self.kitsune_mascot.awaken(duration_sec)
        else:
            self.center_stack.setCurrentIndex(1)
            self.naruto_eyes.awaken(duration_sec)
        self.eye_collapse_timer.start(duration_sec * 1000)
        self.update()

    def _sleep_eyes(self):
        if hasattr(self, 'naruto_eyes'):
            self.naruto_eyes.sleep()
        if hasattr(self, 'kitsune_mascot'):
            self.kitsune_mascot.sleep()
        QTimer.singleShot(600, self._finish_sleep_eyes)

    def _finish_sleep_eyes(self):
        if self.current_state == "IDLE":
            self.center_stack.setCurrentIndex(0)
            if hasattr(self, 'bar_layout'):
                self.bar_layout.setStretch(0, 0)
            if hasattr(self, 'charging_ring'):
                self.charging_ring.setVisible(True)
            if hasattr(self, 'right_container'):
                self.right_container.setVisible(True)
            self.update()

    def _toggle_eyes_manually(self):
        """Klik pada jam/mata untuk memicu atau menutup animasi mata secara manual."""
        if self.center_stack.currentIndex() == 0:
            self.trigger_eye_awakening(duration_sec=25)
        else:
            self._sleep_eyes()

    def show_banner(self, banner_type: str = "icon", message: str = "", icon: str = "", is_on: bool = True, duration_sec: float = 2.0):
        """Memunculkan notifikasi banner ala Figma Dynamic Island."""
        self.banner_message = message
        if hasattr(self, 'banner_icon_stack'):
            if banner_type == "caps":
                self.banner_icon_stack.setCurrentIndex(0)
                self.caps_icon_widget.set_state(is_on)
                self.lbl_banner_text.setText(message)
            else:
                self.banner_icon_stack.setCurrentIndex(1)
                self.lbl_banner_icon.setText(icon)
                self.lbl_banner_text.setText(message)

            self.banner_right_stack.setCurrentIndex(0) # CyanStatusDot
        self._morph_to("BANNER")
        self.auto_collapse_timer.start(int(duration_sec * 1000))

    def _init_ui(self):
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(18, 0, 18, 14)
        self.main_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        # -------------------------------------------------------------
        # 1. IDLE GLANCE BAR (Jam / Mata Naruto & Buletan Charging)
        # -------------------------------------------------------------
        self.bar_widget = QWidget(self)
        self.bar_layout = QHBoxLayout(self.bar_widget)
        self.bar_layout.setContentsMargins(12, 0, 12, 0)
        self.bar_layout.setSpacing(6)

        # KIRI: Buletan Charging Animasi (NUSA Style)
        self.charging_ring = CircularBatteryWidget(self)

        # TENGAH: Stack Switcher (Jam Digital atau Mata Sharingan & Rinnegan)
        self.center_stack = QStackedWidget(self)
        self.center_stack.setMaximumWidth(115)

        # Halaman 0: Jam Digital Bersih & Ramping (NUSA / macOS Island Style)
        self.center_clock = QLabel(self)
        self.center_clock.setStyleSheet("""
            color: #ffffff; 
            font-size: 15px; 
            font-weight: 800; 
            font-family: 'Segoe UI Variable Display', 'Segoe UI', -apple-system, sans-serif;
            letter-spacing: 0.4px;
        """)
        self.center_clock.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.center_clock.setText(datetime.now().strftime("%H:%M"))
        self.center_clock.setCursor(Qt.CursorShape.PointingHandCursor)
        self.center_clock.setToolTip("Jam Digital FAL • Klik untuk membuka panel notch")
        self.center_clock.mousePressEvent = lambda e: self._morph_to("EXPANDED")

        # Halaman 1: Animasi Mata Naruto (Sharingan & Rinnegan)
        self.naruto_eyes = NarutoDojutsuWidget(self)
        self.naruto_eyes.setCursor(Qt.CursorShape.PointingHandCursor)
        self.naruto_eyes.setToolTip("Mata FAL Dōjutsu • Klik untuk kembali ke jam")
        self.naruto_eyes.mousePressEvent = lambda e: self._sleep_eyes()

        self.kitsune_mascot = CyberKitsuneWidget(self)
        self.kitsune_mascot.setCursor(Qt.CursorShape.PointingHandCursor)
        self.kitsune_mascot.setToolTip("Maskot Cyber-Kitsune FAL • Klik untuk kembali ke jam")
        self.kitsune_mascot.mousePressEvent = lambda e: self._sleep_eyes()

        self.center_stack.addWidget(self.center_clock)   # Index 0
        self.center_stack.addWidget(self.naruto_eyes)    # Index 1
        self.center_stack.addWidget(self.kitsune_mascot) # Index 2

        # KANAN: Spacer / Equalizer Saat Memutar Musik
        self.right_container = QWidget(self)
        self.right_layout = QHBoxLayout(self.right_container)
        self.right_layout.setContentsMargins(0, 0, 0, 0)
        self.right_layout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        
        self.eq_widget = ModernEqualizer(self)
        self.eq_widget.setVisible(False)
        self.right_spacer = QWidget(self)
        self.right_spacer.setFixedSize(2, 20) # Seimbang dengan buletan charging di kiri

        self.right_layout.addWidget(self.eq_widget)
        self.right_layout.addWidget(self.right_spacer)

        self.bar_left_stretch = self.bar_layout.addStretch(0)
        self.bar_layout.addWidget(self.center_stack, alignment=Qt.AlignmentFlag.AlignCenter)
        self.bar_layout.addStretch(1)
        self.bar_layout.addWidget(self.charging_ring, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.bar_layout.addWidget(self.right_container, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        # -------------------------------------------------------------
        # 2. BANNER NOTIFICATION BAR (Persis Desain Figma: 320 x 32 px)
        # -------------------------------------------------------------
        self.banner_widget = QWidget(self)
        self.banner_widget.setVisible(False)
        self.banner_layout = QHBoxLayout(self.banner_widget)
        self.banner_layout.setContentsMargins(14, 0, 14, 0)
        self.banner_layout.setSpacing(10)

        # Kiri: Stack Ikon (CapsLockIconWidget atau Emoji/Icon)
        self.banner_icon_stack = QStackedWidget(self.banner_widget)
        self.banner_icon_stack.setFixedSize(34, 20)

        self.caps_icon_widget = CapsLockIconWidget(self.banner_widget)
        self.lbl_banner_icon = QLabel("•", self.banner_widget)
        self.lbl_banner_icon.setStyleSheet("color: #ffffff; font-size: 14px; background: transparent;")
        self.lbl_banner_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.banner_icon_stack.addWidget(self.caps_icon_widget) # Index 0
        self.banner_icon_stack.addWidget(self.lbl_banner_icon)  # Index 1

        # Tengah: Inner Pill Frame persis Figma (background #171f33, border #333a4c, radius 11px)
        self.banner_pill_frame = QFrame(self.banner_widget)
        self.banner_pill_frame.setFixedHeight(22)
        self.banner_pill_frame.setStyleSheet("""
            QFrame {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #111D33, stop:1 #091120);
                border-top: 1px solid #243963;
                border-bottom: 1px solid #03060C;
                border-radius: 11px;
            }
        """)
        pill_layout = QHBoxLayout(self.banner_pill_frame)
        pill_layout.setContentsMargins(12, 0, 12, 0)
        pill_layout.setSpacing(0)

        self.lbl_banner_text = QLabel("Caps Lock ON", self.banner_pill_frame)
        self.lbl_banner_text.setStyleSheet("""
            QLabel {
                color: #ffffff;
                font-size: 15px;
                font-weight: 800;
                font-family: 'Segoe UI Variable Display', 'Segoe UI', -apple-system, sans-serif;
                background: transparent;
                border: none;
                letter-spacing: 0.3px;
            }
        """)
        self.lbl_banner_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pill_layout.addWidget(self.lbl_banner_text)

        # Kanan: Stack Status (CyanStatusDot atau ModernEqualizer)
        self.banner_right_stack = QStackedWidget(self.banner_widget)
        self.banner_right_stack.setFixedSize(18, 16)

        self.cyan_dot = CyanStatusDot(self.banner_widget)
        self.media_eq_widget = ModernEqualizer(self.banner_widget)

        self.banner_right_stack.addWidget(self.cyan_dot)        # Index 0
        self.banner_right_stack.addWidget(self.media_eq_widget) # Index 1

        self.banner_layout.addWidget(self.banner_icon_stack, alignment=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.banner_layout.addWidget(self.banner_pill_frame, 1, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.banner_layout.addWidget(self.banner_right_stack, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        # -------------------------------------------------------------
        # 3. EXPANDED DASHBOARD CONTAINER (Navigasi Dock di Bawah)
        # -------------------------------------------------------------
        self.expanded_container = QWidget(self)
        self._exp_opacity = QGraphicsOpacityEffect(self.expanded_container)
        self._exp_opacity.setOpacity(0.0)
        self.expanded_container.setGraphicsEffect(self._exp_opacity)
        self.expanded_container.setVisible(False)
        self.exp_layout = QVBoxLayout(self.expanded_container)
        self.exp_layout.setContentsMargins(4, 3, 4, 3)
        self.exp_layout.setSpacing(4)

        # Multi-Page Stacked Widget
        self.pages_stack = QStackedWidget(self)
        self.pages_stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.pages_stack.setMinimumWidth(0)

        # --- HALAMAN 1: MEDIA PLAYER + LIVE SYNCED LYRICS (NUSA/REYLAND STYLE) ---
        page_media = QWidget()
        page_media.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout_m = QVBoxLayout(page_media)
        layout_m.setContentsMargins(6, 4, 18, 4)
        layout_m.setSpacing(6)

        # Top Strip: Track Info + Transport + Equalizer
        media_top = QHBoxLayout()
        media_top.setSpacing(10)

        self.media_art_badge = QLabel("MUS", page_media)
        self.media_art_badge.setFixedSize(42, 42)
        self.media_art_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.media_art_badge.setStyleSheet("""
            background: #091120;
            color: #38BDF8;
            border: 1px solid #243963;
            border-radius: 8px;
            font-size: 11px;
            font-weight: 800;
        """)

        track_col = QVBoxLayout()
        track_col.setSpacing(1)
        self.media_title = QLabel("Belum ada media yang diputar", page_media)
        self.media_title.setStyleSheet("color: #F8FAFC; font-weight: 700; font-size: 13px;")
        self.media_sub = QLabel("Spotify • YouTube • Browser", page_media)
        self.media_sub.setStyleSheet("color: #94A3B8; font-size: 11px;")
        track_col.addWidget(self.media_title)
        track_col.addWidget(self.media_sub)

        m_btn_row = QHBoxLayout()
        m_btn_row.setSpacing(6)
        self.btn_prev = QPushButton("⏮", page_media)
        self.btn_play = QPushButton("▶", page_media)
        self.btn_next = QPushButton("⏭", page_media)
        for btn in [self.btn_prev, self.btn_play, self.btn_next]:
            btn.setFixedSize(30, 28)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #15223D, stop:1 #0E1729);
                    color: #F8FAFC;
                    border-radius: 14px;
                    border-top: 1px solid #243963;
                    border-bottom: 2px solid #03060C;
                    font-size: 11px;
                    font-weight: 700;
                }
                QPushButton:hover {
                    color: #38BDF8;
                    border-top: 1px solid #38BDF8;
                }
            """)
        self.btn_prev.clicked.connect(lambda: self.media_watcher.prev_track())
        self.btn_play.clicked.connect(lambda: self.media_watcher.toggle_play_pause())
        self.btn_next.clicked.connect(lambda: self.media_watcher.next_track())
        m_btn_row.addWidget(self.btn_prev)
        m_btn_row.addWidget(self.btn_play)
        m_btn_row.addWidget(self.btn_next)

        media_top.addWidget(self.media_art_badge)
        media_top.addLayout(track_col, 1)
        media_top.addLayout(m_btn_row)
        layout_m.addLayout(media_top)

        # Center Recessed Live Synced Lyrics Card
        self.lyrics_card = QFrame(page_media)
        self.lyrics_card.setStyleSheet("""
            QFrame {
                background: #091120;
                border: 1px solid #1C2D4D;
                border-radius: 8px;
            }
        """)
        lyr_lay = QVBoxLayout(self.lyrics_card)
        lyr_lay.setContentsMargins(10, 6, 10, 6)
        lyr_lay.setSpacing(2)

        self.lbl_lyric_prev = QLabel("", self.lyrics_card)
        self.lbl_lyric_prev.setStyleSheet("color: #64748B; font-size: 10.5px; border: none;")
        self.lbl_lyric_prev.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_lyric_curr = QLabel("Putar Spotify / YouTube untuk lirik", self.lyrics_card)
        self.lbl_lyric_curr.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_lyric_curr.setStyleSheet("color: #38BDF8; font-size: 12.5px; font-weight: 700; border: none;")
        self.lbl_lyric_curr.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_lyric_next = QLabel("", self.lyrics_card)
        self.lbl_lyric_next.setStyleSheet("color: #64748B; font-size: 10.5px; border: none;")
        self.lbl_lyric_next.setAlignment(Qt.AlignmentFlag.AlignCenter)

        lyr_lay.addWidget(self.lbl_lyric_prev)
        lyr_lay.addWidget(self.lbl_lyric_curr)
        lyr_lay.addWidget(self.lbl_lyric_next)
        layout_m.addWidget(self.lyrics_card, 1)

        # Inline Lyric Search Row (hidden until "Cari Lirik" clicked)
        self.lyric_search_bar = QWidget(page_media)
        self.lyric_search_bar.setVisible(False)
        ls_lay = QHBoxLayout(self.lyric_search_bar)
        ls_lay.setContentsMargins(0, 0, 0, 0)
        ls_lay.setSpacing(6)
        self.inp_lyric_query = QLineEdit(self.lyric_search_bar)
        self.inp_lyric_query.setPlaceholderText("Cari judul / artis lagu...")
        self.inp_lyric_query.setFixedHeight(24)
        self.inp_lyric_query.setStyleSheet("background: #091120; color: #F8FAFC; border: 1px solid #243963; border-radius: 5px; padding: 0 8px; font-size: 11px;")
        self.inp_lyric_query.returnPressed.connect(self._do_lyric_search)
        btn_go_search = QPushButton("Cari", self.lyric_search_bar)
        btn_go_search.setFixedHeight(24)
        btn_go_search.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_go_search.setStyleSheet("background: #15223D; color: #38BDF8; border: 1px solid #243963; border-radius: 5px; padding: 0 10px; font-size: 11px; font-weight: 700;")
        btn_go_search.clicked.connect(self._do_lyric_search)
        self.combo_lyric_results = QComboBox(self.lyric_search_bar)
        self.combo_lyric_results.setFixedHeight(24)
        self.combo_lyric_results.setStyleSheet("background: #091120; color: #F8FAFC; border: 1px solid #1C2D4D; border-radius: 5px; font-size: 10.5px;")
        self.combo_lyric_results.currentIndexChanged.connect(self._select_lyric_match)
        ls_lay.addWidget(self.inp_lyric_query, 1)
        ls_lay.addWidget(btn_go_search)
        ls_lay.addWidget(self.combo_lyric_results, 1)
        layout_m.addWidget(self.lyric_search_bar)

        # Bottom Controls Bar: [ Cari Lirik ]  ....  [ -0.5s ] [ Sync: +0.0s ] [ +0.5s ]
        lyr_ctrl_row = QHBoxLayout()
        lyr_ctrl_row.setSpacing(6)

        self.btn_toggle_lyric_search = QPushButton("Cari Lirik", page_media)
        self.btn_toggle_lyric_search.setFixedHeight(24)
        self.btn_toggle_lyric_search.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_lyric_search.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #15223D, stop:1 #0E1729);
                color: #F8FAFC;
                border-radius: 6px;
                border-top: 1px solid #243963;
                border-bottom: 2px solid #03060C;
                padding: 2px 10px;
                font-size: 10.5px;
                font-weight: 600;
            }
            QPushButton:hover { color: #38BDF8; }
        """)
        self.btn_toggle_lyric_search.clicked.connect(self._toggle_lyric_search_bar)

        btn_sync_minus = QPushButton("-0.5s", page_media)
        btn_sync_plus = QPushButton("+0.5s", page_media)
        cur_off = float(self.config.get("lyrics_offset", 0.0))
        self.lbl_lyric_sync = QLabel(f"Sync: {cur_off:+.1f}s", page_media)
        self.lbl_lyric_sync.setStyleSheet("color: #94A3B8; font-size: 10.5px; font-weight: 600; padding: 0 4px;")

        for sb in [btn_sync_minus, btn_sync_plus]:
            sb.setFixedHeight(24)
            sb.setCursor(Qt.CursorShape.PointingHandCursor)
            sb.setStyleSheet("""
                QPushButton {
                    background: #091120;
                    color: #F8FAFC;
                    border: 1px solid #1C2D4D;
                    border-radius: 5px;
                    padding: 2px 8px;
                    font-size: 10.5px;
                    font-weight: 600;
                }
                QPushButton:hover { border: 1px solid #38BDF8; color: #38BDF8; }
            """)
        btn_sync_minus.clicked.connect(lambda: self._adjust_lyrics_offset(-0.5))
        btn_sync_plus.clicked.connect(lambda: self._adjust_lyrics_offset(0.5))

        lyr_ctrl_row.addWidget(self.btn_toggle_lyric_search)
        lyr_ctrl_row.addStretch()
        lyr_ctrl_row.addWidget(btn_sync_minus)
        lyr_ctrl_row.addWidget(self.lbl_lyric_sync)
        lyr_ctrl_row.addWidget(btn_sync_plus)
        layout_m.addLayout(lyr_ctrl_row)

        # --- HALAMAN 2: FAL UTILITIES & QUICK TOOLS ---
        page_utils = QWidget()
        layout_u = QVBoxLayout(page_utils)
        layout_u.setContentsMargins(4, 2, 4, 2)
        layout_u.setSpacing(6)

        # Row 1: Telemetry Laptop (CPU & RAM)
        self.lbl_cpu_ram = QLabel("CPU: 12%  •  RAM: 45%", self)
        self.lbl_cpu_ram.setStyleSheet("color: #38BDF8; font-size: 11px; font-weight: 600;")
        self.lbl_cpu_ram.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Row 2: Timer Focus & Break Controls
        timer_row = QHBoxLayout()
        timer_row.setSpacing(6)
        timer_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.btn_focus = QPushButton("⏱ 25:00", self)
        self.btn_focus.setStyleSheet("""
            QPushButton {
                background: rgba(251, 191, 36, 0.18);
                color: #F8FAFC;
                border-radius: 9px;
                padding: 4px 10px;
                font-size: 11px;
                font-weight: 700;
                border: 1px solid #15223D;
            }
            QPushButton:hover {
                background: #15223D;
            }
        """)
        self.btn_focus.setToolTip("Mulai / Pause Timer")
        self.btn_focus.clicked.connect(self._toggle_focus)

        self.btn_timer_25 = QPushButton("25m", self)
        self.btn_timer_5 = QPushButton("5m", self)
        self.btn_timer_reset = QPushButton("Reset", self)

        for btn in [self.btn_timer_25, self.btn_timer_5, self.btn_timer_reset]:
            btn.setFixedHeight(26)
            btn.setStyleSheet("""
                QPushButton {
                    background: rgba(255, 255, 255, 0.08);
                    color: #cbd5e1;
                    border-radius: 8px;
                    padding: 2px 8px;
                    font-size: 11.5px;
                    font-weight: 600;
                    border: 1px solid rgba(255, 255, 255, 0.12);
                }
                QPushButton:hover {
                    background: rgba(0, 229, 255, 0.25);
                    color: #38BDF8;
                    border: 1px solid #38BDF8;
                }
            """)

        self.btn_timer_25.clicked.connect(lambda: self._set_timer_preset(25 * 60, "25m Focus"))
        self.btn_timer_5.clicked.connect(lambda: self._set_timer_preset(5 * 60, "5m Break"))
        self.btn_timer_reset.clicked.connect(self._reset_focus)

        timer_row.addWidget(self.btn_focus)
        timer_row.addWidget(self.btn_timer_25)
        timer_row.addWidget(self.btn_timer_5)
        timer_row.addWidget(self.btn_timer_reset)

        # Row 3: Quick Laptop Shortcut Tools (Screenshot, Mute, Lock)
        tools_row = QHBoxLayout()
        tools_row.setSpacing(6)
        tools_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.btn_snip = QPushButton("Snip", self)
        self.btn_mute = QPushButton("🔇 Mute", self)
        self.btn_lock = QPushButton("🔒 Kunci PC", self)
        self.btn_eyes = QPushButton("Mata FAL", self)

        for btn in [self.btn_snip, self.btn_mute, self.btn_lock, self.btn_eyes]:
            btn.setFixedHeight(23)
            btn.setStyleSheet("""
                QPushButton {
                    background: rgba(255, 255, 255, 0.06);
                    color: #94a3b8;
                    border-radius: 7px;
                    padding: 2px 8px;
                    font-size: 11.5px;
                    font-weight: 600;
                    border: 1px solid rgba(255, 255, 255, 0.1);
                }
                QPushButton:hover {
                    background: #1A241E;
                    color: #38BDF8;
                    border: 1px solid #38BDF8;
                }
            """)

        self.btn_snip.clicked.connect(self._quick_screenshot)
        self.btn_mute.clicked.connect(self._quick_mute)
        self.btn_lock.clicked.connect(self._quick_lock)
        self.btn_eyes.clicked.connect(lambda: (self.trigger_eye_awakening(35), self._morph_to('IDLE')))

        tools_row.addWidget(self.btn_snip)
        tools_row.addWidget(self.btn_mute)
        tools_row.addWidget(self.btn_lock)
        tools_row.addWidget(self.btn_eyes)

        layout_u.addWidget(self.lbl_cpu_ram)
        layout_u.addLayout(timer_row)
        layout_u.addLayout(tools_row)

        # --- HALAMAN 3: DROP SHELF (PARKIR FILE & TRANSIT DRAG-OUT) ---
        page_shelf = QWidget()
        layout_s = QVBoxLayout(page_shelf)
        layout_s.setContentsMargins(6, 2, 6, 2)
        layout_s.setSpacing(4)

        # Header Shelf Row: Status info + Tombol Bersihkan
        shelf_header = QHBoxLayout()
        shelf_header.setSpacing(6)
        
        self.lbl_shelf_status = QLabel("Transit File (Drop & Drag ke WhatsApp / Email)", page_shelf)
        self.lbl_shelf_status.setStyleSheet("color: #38BDF8; font-size: 11.5px; font-weight: 700;")
        
        self.lbl_shelf_detail = QLabel("0 File tersimpan di Shelf", page_shelf)
        self.lbl_shelf_detail.setStyleSheet("color: #94a3b8; font-size: 10.5px;")
        
        btn_clear_shelf = QPushButton("Bersihkan", page_shelf)
        btn_clear_shelf.setFixedHeight(20)
        btn_clear_shelf.setStyleSheet("""
            QPushButton {
                background: rgba(222, 55, 48, 0.12);
                color: #DE3730;
                border-radius: 5px;
                padding: 1px 6px;
                font-size: 10.5px;
                font-weight: 600;
                border: 1px solid rgba(222, 55, 48, 0.25);
            }
            QPushButton:hover {
                background: rgba(222, 55, 48, 0.25);
            }
        """)
        btn_clear_shelf.clicked.connect(self._clear_shelf)
        
        shelf_header.addWidget(self.lbl_shelf_status)
        shelf_header.addStretch()
        shelf_header.addWidget(btn_clear_shelf)
        layout_s.addLayout(shelf_header)
        layout_s.addWidget(self.lbl_shelf_detail)

        # Scroll Area untuk Item File
        self.shelf_scroll = QScrollArea(self)
        self.shelf_scroll.setWidgetResizable(True)
        self.shelf_scroll.setFixedHeight(68)
        self.shelf_scroll.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: 1px dashed #1C2D4D;
                border-radius: 6px;
            }
            QScrollBar:vertical {
                width: 4px;
                background: transparent;
            }
            QScrollBar::handle:vertical {
                background: #38BDF8;
                border-radius: 2px;
            }
        """)
        
        self.shelf_list_widget = QWidget()
        self.shelf_list_layout = QVBoxLayout(self.shelf_list_widget)
        self.shelf_list_layout.setContentsMargins(2, 2, 2, 2)
        self.shelf_list_layout.setSpacing(3)
        self.shelf_list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.shelf_scroll.setWidget(self.shelf_list_widget)
        layout_s.addWidget(self.shelf_scroll)
        
        self._refresh_shelf_ui()

        # --- HALAMAN 4: JARVIS HUB ---
        page_jarvis = QWidget()
        layout_j = QVBoxLayout(page_jarvis)
        layout_j.setContentsMargins(6, 2, 6, 2)
        layout_j.setSpacing(4)

        self.lbl_jarvis_state = QLabel(f"JARVIS AI: {self.jarvis_state}", self)
        self.lbl_jarvis_state.setStyleSheet("color: #38BDF8; font-weight: 700; font-size: 11px;")
        self.lbl_jarvis_state.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Mini Text Command Input untuk JARVIS (Bypass mic)
        self.jarvis_text_input = JarvisTextInput(on_submit=self._send_jarvis_text_command, parent=page_jarvis)

        btn_j_eyes = QPushButton("Bangunkan Mata Dōjutsu (Sharingan & Rinnegan)", self)
        btn_j_eyes.setFixedHeight(22)
        btn_j_eyes.setStyleSheet("""
            QPushButton {
                background: #0E1729;
                color: #38BDF8;
                border-radius: 6px;
                padding: 2px 10px;
                font-size: 11.5px;
                font-weight: 700;
                border: 1px solid #1C2D4D;
            }
            QPushButton:hover {
                background: #1e1145;
                color: #e9d5ff;
                border: 1px solid #38BDF8;
            }
        """)
        btn_j_eyes.clicked.connect(lambda: (self.trigger_eye_awakening(35), self._morph_to('IDLE')))

        layout_j.addWidget(self.lbl_jarvis_state)
        layout_j.addWidget(self.jarvis_text_input)
        layout_j.addWidget(btn_j_eyes)

        # --- HALAMAN: JADWAL SHOLAT (OTOMATIS & REAL-TIME) ---
        page_prayer = QWidget()
        layout_p = QVBoxLayout(page_prayer)
        layout_p.setContentsMargins(4, 2, 4, 2)
        layout_p.setSpacing(4)

        self.lbl_prayer_loc = QLabel(self.prayer_manager.city, self)
        self.lbl_prayer_loc.setStyleSheet("color: #F8FAFC; font-weight: 700; font-size: 11px;")
        self.lbl_prayer_loc.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_prayer_countdown = QLabel("Menghitung waktu sholat...", self)
        self.lbl_prayer_countdown.setStyleSheet("color: #94A3B8; font-size: 11px; font-weight: 700;")
        self.lbl_prayer_countdown.setAlignment(Qt.AlignmentFlag.AlignCenter)

        prayer_row = QHBoxLayout()
        prayer_row.setSpacing(4)
        prayer_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.prayer_labels = {}
        self.prayer_cards = {}
        next_name, _ = self.prayer_manager.get_next_prayer()

        for p_name in ["Subuh", "Dzuhur", "Ashar", "Maghrib", "Isya"]:
            card = QFrame(self)
            is_next = (p_name == next_name)
            if is_next:
                card.setStyleSheet("""
                    QFrame {
                        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #162442, stop:1 #0B1426);
                        border-radius: 8px;
                        border-top: 1px solid #243963;
                        border-left: 1px solid #38BDF8;
                        border-right: 1px solid #1C2D4D;
                        border-bottom: 2px solid #03060C;
                        padding: 2px 4px;
                    }
                """)
            else:
                card.setStyleSheet("""
                    QFrame {
                        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #091120, stop:1 #050A14);
                        border-radius: 8px;
                        border-top: 1px solid #1C2D4D;
                        border-left: 1px solid #111D33;
                        border-right: 1px solid #111D33;
                        border-bottom: 2px solid #03060C;
                        padding: 2px 4px;
                    }
                """)
            c_lay = QVBoxLayout(card)
            c_lay.setContentsMargins(2, 2, 2, 2)
            c_lay.setSpacing(1)
            
            lbl_name = QLabel(p_name, card)
            lbl_name.setStyleSheet("color: #F8FAFC; font-size: 10.5px; font-weight: 700;" if is_next else "color: #64748b; font-size: 10.5px; font-weight: 600;")
            lbl_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            
            p_val = self.prayer_manager.schedule.get(p_name, "--:--")
            lbl_time = QLabel(p_val, card)
            lbl_time.setStyleSheet("color: #ffffff; font-size: 11.5px; font-weight: 800;" if is_next else "color: #94a3b8; font-size: 11.5px; font-weight: 700;")
            lbl_time.setAlignment(Qt.AlignmentFlag.AlignCenter)
            
            c_lay.addWidget(lbl_name)
            c_lay.addWidget(lbl_time)
            prayer_row.addWidget(card)
            self.prayer_labels[p_name] = (lbl_name, lbl_time)
            self.prayer_cards[p_name] = card

        loc_row = QHBoxLayout()
        loc_row.setSpacing(8)
        loc_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        btn_refresh_loc = QPushButton("Refresh", self)
        btn_refresh_loc.setStyleSheet("""
            QPushButton {
                background: #0E1729;
                color: #F8FAFC;
                border-radius: 7px;
                padding: 3px 10px;
                font-size: 11.5px;
                font-weight: 600;
                border: 1px solid #1C2D4D;
            }
            QPushButton:hover {
                background: #15223D;
                color: #38BDF8;
            }
        """)
        btn_refresh_loc.clicked.connect(self._manual_refresh_location)
        loc_row.addWidget(btn_refresh_loc)

        self.solar_arc = SolarArcWidget(self.prayer_manager, self)
        layout_p.addWidget(self.lbl_prayer_loc)
        layout_p.addWidget(self.lbl_prayer_countdown)
        layout_p.addWidget(self.solar_arc)
        layout_p.addLayout(prayer_row)
        layout_p.addLayout(loc_row)

        # Masukkan ke pages stack sesuai urutan:
        # Index 0: 🕌 Jadwal Sholat
        # Index 1: ⚡ FAL Tools / Utilities
        # Index 2: 🎵 Media Player
        # Index 3: 📁 Drop Shelf
        # Index 4: 🤖 J.A.R.V.I.S. Hub
        # --- HALAMAN 0: 📅 KALENDER & AGENDA / TASKS (Persis Referensi Gambar) ---
        page_calendar = self._build_calendar_agenda_page()

        # --- HALAMAN 6: PENGATURAN FAL ---
        page_settings = self._build_settings_page()


        # --- HALAMAN BARU: WATER & WELLNESS TRACKER (ReyLand Style) ---
        page_water = QWidget()
        layout_w = QVBoxLayout(page_water)
        layout_w.setContentsMargins(10, 6, 10, 6)
        layout_w.setSpacing(8)

        today_str = datetime.now().strftime("%Y-%m-%d")
        if self.config.get("water_date") != today_str:
            self.config["water_date"] = today_str
            self.config["water_ml"] = 0
            FALConfigManager.save(self.config)

        w_header = QHBoxLayout()
        lbl_w_title = QLabel("Hydration & Wellness", page_water)
        lbl_w_title.setStyleSheet("color: #F8FAFC; font-size: 11px; font-weight: 700;")
        self.lbl_water_val = QLabel(f"{self.config.get('water_ml', 0)} / 2000 ml", page_water)
        self.lbl_water_val.setStyleSheet("color: #38BDF8; font-size: 11px; font-weight: 700;")
        w_header.addWidget(lbl_w_title)
        w_header.addStretch()
        w_header.addWidget(self.lbl_water_val)
        layout_w.addLayout(w_header)

        self.water_bar = QProgressBar(page_water)
        self.water_bar.setRange(0, 2000)
        self.water_bar.setValue(min(2000, int(self.config.get("water_ml", 0))))
        self.water_bar.setTextVisible(False)
        self.water_bar.setFixedHeight(8)
        self.water_bar.setStyleSheet("""
            QProgressBar {
                background: #0E1729;
                border: 1px solid #1C2D4D;
                border-radius: 4px;
            }
            QProgressBar::chunk {
                background: #38BDF8;
                border-radius: 3px;
            }
        """)
        layout_w.addWidget(self.water_bar)

        w_btn_row = QHBoxLayout()
        w_btn_row.setSpacing(8)
        w_btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        def add_water(ml: int):
            cur = 0 if ml == 0 else min(4000, int(self.config.get("water_ml", 0)) + ml)
            self.config["water_ml"] = cur
            self.config["water_date"] = datetime.now().strftime("%Y-%m-%d")
            FALConfigManager.save(self.config)
            self.lbl_water_val.setText(f"{cur} / 2000 ml")
            self.water_bar.setValue(min(2000, cur))
            HapticSoundService.get_instance().play('pop')

        for lbl_b, amt in [("+ 250 ml", 250), ("+ 500 ml", 500), ("Reset", 0)]:
            bw = QPushButton(lbl_b, page_water)
            bw.setFixedHeight(26)
            bw.setCursor(Qt.CursorShape.PointingHandCursor)
            bw.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #15223D, stop:1 #0B1426);
                    color: #F8FAFC;
                    border-radius: 6px;
                    border-top: 1px solid #243963;
                    border-left: 1px solid #1C2D4D;
                    border-right: 1px solid #1C2D4D;
                    border-bottom: 2px solid #03060C;
                    padding: 2px 14px;
                    font-size: 11.5px;
                    font-weight: 600;
                }
                QPushButton:hover {
                    color: #38BDF8;
                }
            """)
            bw.clicked.connect(lambda checked=False, a=amt: add_water(a))
            w_btn_row.addWidget(bw)

        layout_w.addLayout(w_btn_row)
        lbl_eye_tip = QLabel("20-20-20 Eye Care: Istirahatkan mata 20 detik setiap 20 menit.", page_water)
        lbl_eye_tip.setWordWrap(True)
        lbl_eye_tip.setStyleSheet("color: #94A3B8; font-size: 11px;")
        lbl_eye_tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout_w.addWidget(lbl_eye_tip)
        layout_w.addStretch()
        self.pages_stack.addWidget(page_calendar)  # Index 0
        self.pages_stack.addWidget(page_prayer)    # Index 1
        self.pages_stack.addWidget(page_media)     # Index 2
        self.pages_stack.addWidget(page_utils)     # Index 3
        self.pages_stack.addWidget(page_water)     # Index 4
        self.pages_stack.addWidget(page_shelf)     # Index 5
        self.pages_stack.addWidget(page_jarvis)    # Index 6
        self.pages_stack.addWidget(page_settings)  # Index 7

        # Footer Row Persis Gambar Referensi: Dock di Bagian Bawah dengan Gear ⚙ Kecil
        nav_footer_row = QHBoxLayout()
        nav_footer_row.setContentsMargins(2, 0, 2, 0)
        nav_footer_row.setSpacing(3)
        nav_footer_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.btn_nav_prev = QPushButton("‹", self)
        self.btn_nav_prev.setFixedSize(26, 26)
        self.btn_nav_prev.setStyleSheet("""
            QPushButton {
                background: #0E1729;
                color: #94a3b8;
                border-radius: 5px;
                border: 1px solid #1C2D4D;
                font-size: 13px;
                font-weight: bold;
                padding-bottom: 2px;
            }
            QPushButton:hover {
                background: #15223D;
                color: #F8FAFC;
            }
        """)
        self.btn_nav_prev.clicked.connect(self._prev_page)
        nav_footer_row.addWidget(self.btn_nav_prev)

        self.tab_buttons = []
        tabs_info = [
            ("Today", 0),
            ("Prayer", 1),
            ("Music", 2),
            ("Timer", 3),
            ("Water", 4),
            ("Shelf", 5),
            ("JARVIS", 6),
        ]

        for title, idx in tabs_info:
            btn = QPushButton(title, self)
            btn.setFixedHeight(26)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, i=idx: self.switch_tab(i))
            nav_footer_row.addWidget(btn)
            self.tab_buttons.append(btn)

        # Separator Tipis
        sep_gear = QFrame()
        sep_gear.setFrameShape(QFrame.Shape.VLine)
        sep_gear.setStyleSheet("color: rgba(255, 255, 255, 0.15);")
        sep_gear.setFixedHeight(14)
        nav_footer_row.addWidget(sep_gear)

        # Tombol Pengaturan (Gear ⚙ Kecil di Bawah Persis Referensi Gambar)
        self.btn_settings = QPushButton("⚙", self)
        self.btn_settings.setFixedSize(26, 26)
        self.btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_settings.setToolTip("Pengaturan FAL")
        self.btn_settings.setStyleSheet("""
            QPushButton {
                background: #0E1729;
                color: #94a3b8;
                border-radius: 5px;
                border: 1px solid #1C2D4D;
                font-size: 11px;
                padding-bottom: 1px;
            }
            QPushButton:hover {
                background: #15223D;
                color: #38BDF8;
                border: 1px solid #38BDF8;
            }
        """)
        self.btn_settings.clicked.connect(self._toggle_settings_view)
        nav_footer_row.addWidget(self.btn_settings)

        self.btn_nav_next = QPushButton("›", self)
        self.btn_nav_next.setFixedSize(26, 26)
        self.btn_nav_next.setStyleSheet("""
            QPushButton {
                background: #0E1729;
                color: #94a3b8;
                border-radius: 5px;
                border: 1px solid #1C2D4D;
                font-size: 13px;
                font-weight: bold;
                padding-bottom: 2px;
            }
            QPushButton:hover {
                background: #15223D;
                color: #F8FAFC;
            }
        """)
        self.btn_nav_next.clicked.connect(self._next_page)
        nav_footer_row.addWidget(self.btn_nav_next)

        self.exp_layout.addWidget(self.pages_stack, 1)
        self.exp_layout.addLayout(nav_footer_row)

        self.main_layout.addWidget(self.bar_widget)
        self.main_layout.addWidget(self.banner_widget)
        self.main_layout.addWidget(self.expanded_container)

        # Inisialisasi tab aktif ke Jadwal Sholat
        self.switch_tab(0)

    def switch_tab(self, index: int):
        HapticSoundService.get_instance().play('pop')
        if not (0 <= index < self.pages_stack.count()):
            return
        if index < 7:
            self.last_active_tab = index
        self.pages_stack.setCurrentIndex(index)
        try:
            w_cur = self.pages_stack.currentWidget()
            if w_cur is not None:
                eff = QGraphicsOpacityEffect(w_cur)
                w_cur.setGraphicsEffect(eff)
                fade = QPropertyAnimation(eff, b"opacity", w_cur)
                fade.setDuration(140)
                fade.setStartValue(0.25)
                fade.setEndValue(1.0)
                fade.setEasingCurve(QEasingCurve.Type.OutCubic)
                fade.finished.connect(lambda: w_cur.setGraphicsEffect(None))
                fade.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        except Exception:
            pass

        # Highlight tombol tab utama (0..5) - Palette Anti-Slop (Obsidian #0C0F17, Accent #38BDF8)
        for i, btn in enumerate(self.tab_buttons):
            if i == index:
                btn.setStyleSheet("""
                    QPushButton {
                        background: #141A29;
                        color: #38BDF8;
                        border-radius: 5px;
                        border: 1.2px solid #38BDF8;
                        font-size: 10.5px;
                        font-weight: 700;
                        padding: 1px 5px;
                    }
                """)
            else:
                btn.setStyleSheet("""
                    QPushButton {
                        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #091120, stop:1 #070E1C);
                        color: #94A3B8;
                        border-radius: 6px;
                        border-top: 1px solid #1C2D4D;
                        border-left: 1px solid #111D33;
                        border-right: 1px solid #111D33;
                        border-bottom: 2px solid #03060C;
                        font-size: 10.5px;
                        font-weight: 500;
                        padding: 1px 5px;
                    }
                    QPushButton:hover {
                        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #162B4D, stop:1 #0E1729);
                        color: #F8FAFC;
                        border-top: 1px solid #243963;
                    }
                """)

        # Highlight tombol settings ⚙ jika sedang di index 6
        if hasattr(self, 'btn_settings'):
            if index == 7:
                self.btn_settings.setStyleSheet("""
                    QPushButton {
                        background: #141A29;
                        color: #38BDF8;
                        border-radius: 5px;
                        border: 1.4px solid #38BDF8;
                        font-size: 11px;
                        padding-bottom: 1px;
                    }
                """)
            else:
                self.btn_settings.setStyleSheet("""
                    QPushButton {
                        background: #07090E;
                        color: #8392A7;
                        border-radius: 5px;
                        border: 1px solid #131926;
                        font-size: 11px;
                        padding-bottom: 1px;
                    }
                    QPushButton:hover {
                        background: #0F1420;
                        color: #38BDF8;
                        border: 1px solid #38BDF8;
                    }
                """)

    def _toggle_settings_view(self):
        """Buka jendela Settings bergaya macOS dari tombol gear kecil di bawah."""
        try:
            from settings_window import FALSettingsWindow
            if not hasattr(self, 'settings_win') or self.settings_win is None:
                self.settings_win = FALSettingsWindow(island_window=self)
            self.settings_win.show()
            self.settings_win.raise_()
            self.settings_win.activateWindow()
        except Exception:
            curr = self.pages_stack.currentIndex()
            if curr == 7:
                self.switch_tab(getattr(self, 'last_active_tab', 0))
            else:
                self.last_active_tab = curr
                self.switch_tab(7)

    def _prev_page(self):
        curr = self.pages_stack.currentIndex()
        if curr == 7:
            nxt = getattr(self, 'last_active_tab', 0)
        else:
            nxt = (curr - 1) % 7
        self.switch_tab(nxt)

    def _next_page(self):
        curr = self.pages_stack.currentIndex()
        if curr == 7:
            nxt = getattr(self, 'last_active_tab', 0)
        else:
            nxt = (curr + 1) % 7
        self.switch_tab(nxt)

    def _toggle_focus(self):
        if not self.focus_running:
            self.focus_running = True
            self.focus_timer.start(1000)
        else:
            self.focus_running = False
            self.focus_timer.stop()

    def _set_timer_preset(self, seconds: int, label: str):
        self.focus_seconds = seconds
        self.focus_running = True
        mins = seconds // 60
        secs = seconds % 60
        self.btn_focus.setText(f"⏱ {mins:02d}:{secs:02d}")
        self.focus_timer.start(1000)

    def _reset_focus(self):
        self.focus_running = False
        self.focus_timer.stop()
        self.focus_seconds = 25 * 60
        self.btn_focus.setText("⏱ 25:00")

    def _quick_screenshot(self):
        try:
            self.show_banner(banner_type="icon", icon="•", message="Snipping Tool Aktif", duration_sec=2.2)
            import subprocess
            subprocess.Popen(["explorer.exe", "ms-screenclip:"])
        except Exception:
            try:
                os.system("start ms-screenclip:")
            except Exception:
                pass

    def _quick_mute(self):
        try:
            import pyautogui
            pyautogui.press("volumemute")
        except Exception:
            pass

    def _quick_lock(self):
        try:
            ctypes.windll.user32.LockWorkStation()
        except Exception:
            pass

    def _refresh_shelf_ui(self):
        """Memperbarui daftar item file interaktif di Drop Shelf."""
        if not hasattr(self, 'shelf_list_layout'):
            return
        while self.shelf_list_layout.count():
            item = self.shelf_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
                
        if not self.dropped_files:
            empty_lbl = QLabel("Tarik & Lepas file ke Notch untuk Transit (bisa di-drag ke WA/Gmail)", self.shelf_list_widget)
            empty_lbl.setStyleSheet("color: #64748b; font-size: 11px; font-style: italic; padding: 12px;")
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.shelf_list_layout.addWidget(empty_lbl)
        else:
            for f_path in self.dropped_files:
                f_item = DraggableFileItem(f_path, on_delete=self._remove_shelf_file, parent=self.shelf_list_widget)
                self.shelf_list_layout.addWidget(f_item)
                
    def _remove_shelf_file(self, file_path: str):
        if file_path in self.dropped_files:
            self.dropped_files.remove(file_path)
            self._refresh_shelf_ui()

    def _clear_shelf(self):
        self.dropped_files.clear()
        self._refresh_shelf_ui()

    def _send_jarvis_text_command(self, text: str):
        try:
            send_to_jarvis({"command": "text_command", "prompt": text})
            self.show_banner(banner_type="icon", icon="•", message=f"JARVIS: {text[:22]}", duration_sec=3.0)
        except Exception:
            pass

    def _update_pulse(self):
        if self.jarvis_state in ["LISTENING", "SPEAKING"]:
            self.jarvis_glow_pulse = (self.jarvis_glow_pulse + 10) % 255
            self.update()

    def _notch_path(self, cx: float, nw: float, nh: float) -> QPainterPath:
        """Builds an organic MacBook/ReyLand/NUSA notch with concave top ears & rounded bottom."""
        ear = 8.0
        r = min(18.0 if nh < 90 else 22.0, nh * 0.46)
        x0 = cx - nw / 2.0
        x1 = cx + nw / 2.0

        path = QPainterPath()
        path.moveTo(x0 - ear, 0.0)
        # Left concave ear sweeping down into left wall
        path.cubicTo(QPointF(x0 - 1.0, 0.0), QPointF(x0, 2.0), QPointF(x0, ear))
        path.lineTo(x0, nh - r)
        # Bottom-left curve
        path.quadTo(QPointF(x0, nh), QPointF(x0 + r, nh))
        path.lineTo(x1 - r, nh)
        # Bottom-right curve
        path.quadTo(QPointF(x1, nh), QPointF(x1, nh - r))
        path.lineTo(x1, ear)
        # Right concave ear sweeping out to top bezel
        path.cubicTo(QPointF(x1, 2.0), QPointF(x1 + 1.0, 0.0), QPointF(x1 + ear, 0.0))
        path.closeSubpath()
        return path

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx = float(self.width()) / 2.0
        nw = float(self._anim_w)
        nh = float(self._anim_h)

        # 1. Multi-layer 3D Ambient + Key Drop Shadow (gives physical floating 3D depth)
        for offset_y, spread, alpha in [(4.0, 4.0, 32), (2.5, 2.5, 48), (1.0, 1.0, 65)]:
            sh_path = self._notch_path(cx, nw + spread * 2, nh + offset_y)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawPath(sh_path)

        # 2. Deep Abyssal Navy Core (#050A14 -> #081020 -> #0D1628) with 3D Depth
        notch_path = self._notch_path(cx, nw, nh)
        body_grad = QLinearGradient(0.0, 0.0, 0.0, nh)
        body_grad.setColorAt(0.0, QColor("#050A14"))
        body_grad.setColorAt(0.70, QColor("#081020"))
        body_grad.setColorAt(1.0, QColor("#0D1628"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(body_grad)
        painter.drawPath(notch_path)

        # 3. Ultra-subtle 3D Machined Rim Highlight (bottom edge specular sheen, zero colored border)
        rim_grad = QLinearGradient(0.0, 0.0, 0.0, nh)
        rim_grad.setColorAt(0.0, QColor(255, 255, 255, 0))
        rim_grad.setColorAt(0.65, QColor(255, 255, 255, 14))
        rim_grad.setColorAt(1.0, QColor(255, 255, 255, 34))
        painter.setPen(QPen(QBrush(rim_grad), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(notch_path)

    def _on_morph_tick(self, progress):
        t = float(progress)
        self._anim_w = self._anim_start_w + (self._anim_end_w - self._anim_start_w) * t
        self._anim_h = self._anim_start_h + (self._anim_end_h - self._anim_start_h) * t
        if self.current_state == "EXPANDED" and hasattr(self, '_exp_opacity'):
            op = max(0.0, min(1.0, (t - 0.18) / 0.82))
            self._exp_opacity.setOpacity(op)
        self.update()

    def _on_morph_finished(self):
        # Shrink transparent HWND cleanly after collapse so clicks outside pass through
        if self.current_state != "EXPANDED":
            win_w = int(self._anim_end_w) + self._pad_x * 2
            win_h = int(self._anim_end_h) + self._pad_b
            win_x = (self.screen_width - win_w) // 2
            self.setFixedSize(win_w, win_h)
            self.move(win_x, 0)
            self.update()

    def enterEvent(self, event):
        if hasattr(self, '_hover_leave_timer'):
            self._hover_leave_timer.stop()
        if not self.is_hovered or self.current_state != "EXPANDED":
            self.is_hovered = True
            enforce_win32_topmost(self.winId())
            self.raise_()
            self._morph_to("EXPANDED")

    def leaveEvent(self, event):
        if hasattr(self, '_hover_leave_timer'):
            self._hover_leave_timer.start(100)
        else:
            self._perform_leave_collapse()

    def _perform_leave_collapse(self):
        from PyQt6.QtGui import QCursor
        if self.geometry().contains(QCursor.pos()):
            return
        self.is_hovered = False
        if self.current_media.has_media() and self.current_media.is_playing:
            self._morph_to("MEDIA")
        else:
            self._morph_to("IDLE")

    def _morph_to(self, target_state: str):
        self.current_state = target_state

        if target_state == "EXPANDED":
            w, h = self.w_expanded, self.h_expanded
            self.bar_widget.setVisible(False)
            self.expanded_container.setVisible(True)

            if self.current_media.has_media():
                self.media_title.setText(self.current_media.title[:38])
                self.media_sub.setText(self.current_media.artist or "Media Player")
                self.btn_play.setText("⏸" if self.current_media.is_playing else "▶")
            else:
                self.media_title.setText("Tidak Ada Musik Aktif")
                self.media_sub.setText("Spotify • YouTube • Browser")

            if hasattr(self, 'lbl_shelf_detail'):
                self.lbl_shelf_detail.setText(f"{len(self.dropped_files)} File tersimpan di Shelf")
            if hasattr(self, 'lbl_shelf_status'):
                self.lbl_shelf_status.setText(f"Transit File ({len(self.dropped_files)} tersimpan)")
            if hasattr(self, 'lbl_jarvis_state'):
                self.lbl_jarvis_state.setText(f"JARVIS AI: {self.jarvis_state}")

            # Prioritas tab: jika ada media diputar, buka Media (index 3)
            # Jika tidak ada musik aktif, langsung tampilkan Agenda Kalender (index 0)
            if self.current_media.has_media() and self.current_media.is_playing:
                self.switch_tab(2)
            else:
                self.switch_tab(0)

        elif target_state == "MEDIA":
            w, h = self.w_media, self.h_media
            self.expanded_container.setVisible(False)
            self.bar_widget.setVisible(False)
            self.banner_widget.setVisible(True)

            self.banner_icon_stack.setCurrentIndex(1)
            self.lbl_banner_icon.setText("♪")

            fm = self.lbl_banner_text.fontMetrics()
            song_title = self.current_media.title or "Playing Music..."
            if self.current_media.artist:
                song_title = f"{song_title} • {self.current_media.artist}"
            elided = fm.elidedText(song_title, Qt.TextElideMode.ElideRight, 210)
            self.lbl_banner_text.setText(elided)

            self.banner_right_stack.setCurrentIndex(1) # ModernEqualizer

        elif target_state == "BANNER":
            w, h = self.w_banner, self.h_banner
            self.expanded_container.setVisible(False)
            self.bar_widget.setVisible(False)
            self.banner_widget.setVisible(True)

        else: # IDLE
            w, h = self.w_idle, self.h_idle
            self.expanded_container.setVisible(False)
            self.banner_widget.setVisible(False)
            self.bar_widget.setVisible(True)
            self.center_clock.setText(datetime.now().strftime("%H:%M"))
            self._refresh_status_glance()

        # Posisi nempel di bezel atas (y = 0), animasi simetris ke bawah tanpa glitch samping
        self.setMinimumSize(0, 0)
        self.expanded_container.setMinimumSize(0, 0)
        self.pages_stack.setMinimumSize(0, 0)

        self.anim.stop()
        self._anim_start_w = self._anim_w
        self._anim_start_h = self._anim_h
        self._anim_end_w = float(w)
        self._anim_end_h = float(h)

        # Size HWND ONCE to the max bounding box of start/end so animation runs at locked 60 FPS!
        max_w = int(max(self._anim_start_w, self._anim_end_w)) + self._pad_x * 2
        max_h = int(max(self._anim_start_h, self._anim_end_h)) + self._pad_b
        win_x = (self.screen_width - max_w) // 2
        self.setFixedSize(max_w, max_h)
        self.move(win_x, 0)

        self.anim.setDuration(240 if target_state == "EXPANDED" else 180)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.start()
        enforce_win32_topmost(self.winId())
        self.raise_()
        self.update()

    def _toggle_lyric_search_bar(self):
        vis = not self.lyric_search_bar.isVisible()
        self.lyric_search_bar.setVisible(vis)
        if vis and self.current_media.has_media() and not self.inp_lyric_query.text().strip():
            self.inp_lyric_query.setText(f"{self.current_media.title} {self.current_media.artist}".strip())

    def _do_lyric_search(self):
        q = self.inp_lyric_query.text().strip()
        if not q:
            return
        self.lbl_lyric_curr.setText("Mencari lirik di LRCLIB...")
        LyricsService.search_lyrics_async(q, lambda res: self.lyrics_search_signal.emit(res))

    def _on_lyrics_search_results(self, results: list):
        self._lyric_search_items = results or []
        self.combo_lyric_results.blockSignals(True)
        self.combo_lyric_results.clear()
        for item in self._lyric_search_items:
            tag = "Synced" if item.get("syncedLyrics") else "Plain"
            self.combo_lyric_results.addItem(f"[{tag}] {item.get('trackName', '')} - {item.get('artistName', '')}")
        self.combo_lyric_results.blockSignals(False)
        if self._lyric_search_items:
            self._select_lyric_match(0)
        else:
            self.lbl_lyric_curr.setText("Lirik tidak ditemukan di LRCLIB")

    def _select_lyric_match(self, idx: int):
        items = getattr(self, '_lyric_search_items', [])
        if 0 <= idx < len(items):
            item = items[idx]
            if item.get("syncedLyrics"):
                self.current_lyrics = LyricsService.parse_lrc(item["syncedLyrics"])
            elif item.get("plainLyrics"):
                lines = [ln.strip() for ln in item["plainLyrics"].splitlines() if ln.strip()]
                self.current_lyrics = [(float(i * 4), ln) for i, ln in enumerate(lines[:40])]
            self._tick_lyrics_ui(advance=False)

    def _adjust_lyrics_offset(self, delta: float):
        cur = round(float(self.config.get("lyrics_offset", 0.0)) + delta, 1)
        self.config["lyrics_offset"] = cur
        FALConfigManager.save(self.config)
        if hasattr(self, 'lbl_lyric_sync'):
            self.lbl_lyric_sync.setText(f"Sync: {cur:+.1f}s")
        self._tick_lyrics_ui(advance=False)
        HapticSoundService.get_instance().play('pop')

    def _on_lyrics_loaded(self, parsed: list, matches: list):
        self.current_lyrics = parsed or []
        self._lyric_search_items = matches or []
        if self.current_lyrics:
            self._tick_lyrics_ui(advance=False)
        elif hasattr(self, 'lbl_lyric_curr'):
            self.lbl_lyric_prev.setText("")
            self.lbl_lyric_curr.setText("Lirik belum tersedia — klik 'Cari Lirik'")
            self.lbl_lyric_next.setText("")

    def _tick_lyrics_ui(self, advance: bool = True):
        if not hasattr(self, 'lbl_lyric_curr'):
            return
        if self.current_media.has_media() and self.current_media.is_playing and advance:
            self.current_media.position_sec += 0.5
        if not self.current_media.has_media():
            self.lbl_lyric_prev.setText("")
            self.lbl_lyric_curr.setText("Putar lagu di Spotify atau YouTube untuk lirik live")
            self.lbl_lyric_next.setText("")
            return
        if self.current_lyrics:
            off = float(self.config.get("lyrics_offset", 0.0))
            p_txt, c_txt, n_txt = LyricsService.get_active_lyric_window(self.current_lyrics, self.current_media.position_sec, off)
            self.lbl_lyric_prev.setText(p_txt[:54])
            self.lbl_lyric_curr.setText(c_txt[:54])
            self.lbl_lyric_next.setText(n_txt[:54])

    def wheelEvent(self, event):
        if self.config.get("scroll_action", "Volume") == "Volume":
            try:
                vk = 0xAF if event.angleDelta().y() > 0 else 0xAE
                ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
                ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
            except Exception:
                pass
        super().wheelEvent(event)

    def on_media_update(self, media: MediaInfo):
        track_key = f"{media.title}|{media.artist}"
        if media.has_media() and track_key != self._last_lyric_track:
            self._last_lyric_track = track_key
            self.current_lyrics = []
            if hasattr(self, 'lbl_lyric_curr'):
                self.lbl_lyric_curr.setText("Memuat lirik tersinkron...")
            LyricsService.fetch_synced_lyrics_async(
                media.title, media.artist,
                lambda p, m: self.lyrics_updated_signal.emit(p, m)
            )
        self.current_media = media
        if hasattr(self, 'media_title'):
            if media.has_media():
                self.media_title.setText(media.title[:42])
                src_label = f"{media.source_app} • {media.artist}" if media.artist else (media.source_app or "Media Player")
                self.media_sub.setText(src_label[:48])
                self.btn_play.setText("⏸" if media.is_playing else "▶")
            else:
                self.media_title.setText("Tidak Ada Musik Aktif")
                self.media_sub.setText("Spotify • YouTube • Browser")
        if not self.is_hovered:
            if media.has_media() and media.is_playing and self.config.get("music_auto_show", True):
                self._morph_to("MEDIA")
            elif self.current_state == "MEDIA":
                self._morph_to("IDLE")

    def handle_bridge_payload(self, payload: dict):
        action = payload.get("action")
        if action == "notify":
            title = payload.get("title", "JARVIS")
            msg = payload.get("message", "")
            duration = payload.get("duration", 3.5)
            full_msg = f"{title}: {msg}" if title else msg
            self.show_banner(banner_type="icon", icon="•", message=full_msg, duration_sec=duration)

        elif action == "jarvis_state":
            state = payload.get("state", "STANDBY")
            subtext = payload.get("subtext", "")
            self.jarvis_state = state
            if state == "LISTENING":
                self.show_banner(banner_type="icon", icon="🎙️", message="JARVIS: Listening...", duration_sec=5.0)
            elif state == "SPEAKING":
                if subtext:
                    if any(err_word in subtext.lower() for err_word in ["disturbance", "sorry", "neural", "error"]):
                        msg = "JARVIS: Error koneksi AI"
                    elif len(subtext) > 20:
                        msg = f"JARVIS: {subtext[:18].rstrip()}..."
                    else:
                        msg = f"JARVIS: {subtext}"
                else:
                    msg = "JARVIS: Speaking..."
                self.show_banner(banner_type="icon", icon="•", message=msg, duration_sec=3.5)
            elif state == "STANDBY":
                self._on_auto_collapse()
            self.update()

        elif action == "volume":
            lvl = payload.get("level", 50)
            self.show_banner(banner_type="icon", icon="🔊", message=f"Volume {lvl}%", duration_sec=2.0)

        elif action == "show_shelf":
            self.switch_tab(3)
            self._morph_to("EXPANDED")

        elif action == "show_prayer":
            self.switch_tab(0)
            self._morph_to("EXPANDED")

        elif action == "awaken_eyes":
            dur = payload.get("duration", 30)
            self.trigger_eye_awakening(dur)

    def _on_auto_collapse(self):
        if not self.is_hovered:
            if self.current_media.has_media() and self.current_media.is_playing:
                self._morph_to("MEDIA")
            else:
                self._morph_to("IDLE")

    # --- DRAG & DROP SHELF SUPPORT ---
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.switch_tab(5) # Switch ke Tab Shelf (Index 3)
            self._morph_to("EXPANDED")
            self.lbl_shelf_status.setText("Drop to Store in Shelf")
            self.lbl_shelf_detail.setText("Lepaskan file di sini...")

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        for u in urls:
            local_path = u.toLocalFile()
            if local_path and local_path not in self.dropped_files:
                self.dropped_files.append(local_path)

        self._refresh_shelf_ui()
        HapticSoundService.get_instance().play('drop')
        event.acceptProposedAction()
        self.show_banner(banner_type="icon", icon="•", message=f"{len(self.dropped_files)} File di Shelf", duration_sec=3.0)

    def closeEvent(self, event):
        self.media_watcher.stop()
        self.bridge_server.stop()
        self.prayer_manager.stop()
        super().closeEvent(event)


    def _toggle_sfx(self):
        """Toggle audio feedback on/off."""
        is_on = HapticSoundService.get_instance().toggle()
        if hasattr(self, 'btn_sfx'):
            if is_on:
                self.btn_sfx.setText("🔊 SFX")
                self.btn_sfx.setStyleSheet("""
                    QPushButton {
                        background: rgba(0, 229, 255, 0.15);
                        color: #38BDF8;
                        border-radius: 7px;
                        padding: 2px 8px;
                        font-size: 11.5px;
                        font-weight: 600;
                        border: 1px solid rgba(0, 229, 255, 0.3);
                    }
                """)
                self.show_banner(banner_type="icon", icon="🔊", message="Haptic SFX: Aktif", duration_sec=1.5)
            else:
                self.btn_sfx.setText("🔇 SFX")
                self.btn_sfx.setStyleSheet("""
                    QPushButton {
                        background: rgba(255, 255, 255, 0.06);
                        color: #64748b;
                        border-radius: 7px;
                        padding: 2px 8px;
                        font-size: 11.5px;
                        font-weight: 600;
                        border: 1px solid rgba(255, 255, 255, 0.1);
                    }
                """)
                self.show_banner(banner_type="icon", icon="🔇", message="Haptic SFX: Bisu", duration_sec=1.5)

    def _switch_shelf_mode(self, mode: str):
        """Beralih tampilan antara File Transit vs Riwayat Salin Teks."""
        self.shelf_mode = mode
        if hasattr(self, 'btn_shelf_tab_files') and hasattr(self, 'btn_shelf_tab_clips'):
            if mode == "FILES":
                self.shelf_stack.setCurrentIndex(0)
                self.btn_shelf_tab_files.setStyleSheet("""
                    QPushButton {
                        background: #0E1729;
                        color: #94A3B8;
                        border-radius: 5px;
                        padding: 1px 7px;
                        font-size: 11px;
                        font-weight: 700;
                        border: 1.2px solid #94A3B8;
                    }
                """)
                self.btn_shelf_tab_clips.setStyleSheet("""
                    QPushButton {
                        background: #050A14;
                        color: #94a3b8;
                        border-radius: 5px;
                        padding: 1px 7px;
                        font-size: 11px;
                        font-weight: 600;
                        border: 1px solid #1C2D4D;
                    }
                """)
            else:
                self.shelf_stack.setCurrentIndex(1)
                self.btn_shelf_tab_clips.setStyleSheet("""
                    QPushButton {
                        background: #0E1729;
                        color: #38BDF8;
                        border-radius: 5px;
                        padding: 1px 7px;
                        font-size: 11px;
                        font-weight: 700;
                        border: 1.2px solid #38BDF8;
                    }
                """)
                self.btn_shelf_tab_files.setStyleSheet("""
                    QPushButton {
                        background: #050A14;
                        color: #94a3b8;
                        border-radius: 5px;
                        padding: 1px 7px;
                        font-size: 11px;
                        font-weight: 600;
                        border: 1px solid #1C2D4D;
                    }
                """)

    def _on_clipboard_changed(self):
        """Menangkap teks yang disalin user di Windows ke dalam riwayat transit."""
        try:
            text = QApplication.clipboard().text()
            if not text:
                return
            clean_text = text.strip()
            if len(clean_text) < 2 or len(clean_text) > 4000:
                return
            # Hindari duplikat paling atas
            if self.clipboard_history and self.clipboard_history[0] == clean_text:
                return
            if clean_text in self.clipboard_history:
                self.clipboard_history.remove(clean_text)
            self.clipboard_history.insert(0, clean_text)
            if len(self.clipboard_history) > 6:
                self.clipboard_history.pop()
            self._refresh_clipboard_ui()
            self._refresh_agenda_clipboard_ui()
        except Exception:
            pass

    def _refresh_clipboard_ui(self):
        """Memperbarui daftar riwayat salin teks di UI."""
        if not hasattr(self, 'clip_list_layout'):
            return
        while self.clip_list_layout.count():
            item = self.clip_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
                
        if not self.clipboard_history:
            empty_lbl = QLabel("Belum ada teks yang disalin. Salin teks apa pun di Windows!", self.clip_list_widget)
            empty_lbl.setStyleSheet("color: #64748b; font-size: 11px; font-style: italic; padding: 12px;")
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.clip_list_layout.addWidget(empty_lbl)
        else:
            for text_snippet in self.clipboard_history:
                clip_item = ClipboardSnippetItem(
                    text_snippet,
                    on_copy=self._copy_snippet,
                    on_delete=self._remove_snippet,
                    parent=self.clip_list_widget
                )
                self.clip_list_layout.addWidget(clip_item)

    def _copy_snippet(self, text: str):
        """Menyalin ulang teks dari riwayat ke clipboard + toast HUD banner."""
        try:
            QApplication.clipboard().setText(text)
            HapticSoundService.get_instance().play('pop')
            self.show_banner(banner_type="icon", icon="📋", message="Disalin ke Clipboard!", duration_sec=1.5)
        except Exception:
            pass

    def _remove_snippet(self, text: str):
        """Menghapus item teks dari riwayat."""
        if text in self.clipboard_history:
            self.clipboard_history.remove(text)
            self._refresh_clipboard_ui()
            self._refresh_agenda_clipboard_ui()

    def _clear_active_shelf_data(self):
        """Membersihkan file transit atau riwayat clipboard tergantung mode yang aktif."""
        if self.shelf_mode == "FILES":
            self._clear_shelf()
        else:
            self.clipboard_history.clear()
            self._refresh_clipboard_ui()
            self._refresh_agenda_clipboard_ui()


    def _build_settings_page(self) -> QWidget:
        """Membangun halaman pengaturan lengkap yang diakses lewat gear ⚙ kecil di bawah."""
        page = QWidget()
        layout_set = QVBoxLayout(page)
        layout_set.setContentsMargins(2, 2, 2, 2)
        layout_set.setSpacing(4)

        # Header Row: Judul + Tombol Kembali
        set_header = QHBoxLayout()
        set_header.setSpacing(6)

        lbl_set_title = QLabel("Pengaturan Sistem", page)
        lbl_set_title.setStyleSheet("color: #38BDF8; font-size: 11px; font-weight: 800; letter-spacing: 0.3px;")

        lbl_set_badge = QLabel("v2.1 • Desain Presisi", page)
        lbl_set_badge.setStyleSheet("color: #64748b; font-size: 11px; font-weight: 600;")

        btn_back = QPushButton("‹ Kembali", page)
        btn_back.setFixedHeight(18)
        btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_back.setStyleSheet("""
            QPushButton {
                background: #0E1729;
                color: #94a3b8;
                border-radius: 4px;
                padding: 1px 6px;
                font-size: 10.5px;
                font-weight: 700;
                border: 1px solid #1C2D4D;
            }
            QPushButton:hover {
                color: #F8FAFC;
                border: 1px solid #38BDF8;
            }
        """)
        btn_back.clicked.connect(self._toggle_settings_view)

        set_header.addWidget(lbl_set_title)
        set_header.addWidget(lbl_set_badge)
        set_header.addStretch()
        set_header.addWidget(btn_back)
        layout_set.addLayout(set_header)

        # Scroll area untuk semua opsi pengaturan
        set_scroll = QScrollArea(page)
        set_scroll.setWidgetResizable(True)
        set_scroll.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: 1px solid #0d1b3e;
                border-radius: 6px;
            }
            QScrollBar:vertical {
                width: 3px;
                background: transparent;
            }
            QScrollBar::handle:vertical {
                background: #38BDF8;
                border-radius: 1px;
            }
        """)

        set_content = QWidget()
        set_content_layout = QVBoxLayout(set_content)
        set_content_layout.setContentsMargins(3, 3, 3, 3)
        set_content_layout.setSpacing(4)

        # 1. Baris Audio Haptic SFX
        row_sfx = self._create_setting_card(
            icon="🔊",
            title="Suara Haptic",
            desc="Klik lembut saat Caps Lock, Volume, & tombol ditekan",
            control_widget=self._create_sfx_setting_toggle()
        )
        set_content_layout.addWidget(row_sfx)

        # 2. Baris Siklus Mata Naruto Dōjutsu
        row_eyes = self._create_setting_card(
            icon="•",
            title="Siklus Dōjutsu",
            desc="Interval bangun mata Sharingan & Rinnegan",
            control_widget=self._create_eye_cycle_controls()
        )
        set_content_layout.addWidget(row_eyes)

        # 3. Baris Banner Notifikasi HUD (Caps Lock & Volume)
        row_hud = self._create_setting_card(
            icon="🔤",
            title="Notifikasi HUD",
            desc="Pop-up pill notch saat Caps Lock & Volume berubah",
            control_widget=self._create_hud_controls()
        )
        set_content_layout.addWidget(row_hud)

        # 4. Baris Autohide Fullscreen
        row_auto = self._create_setting_card(
            icon="🖥️",
            title="Layar Penuh",
            desc="Sembunyikan notch saat video/game fullscreen",
            control_widget=self._create_autohide_toggle()
        )
        set_content_layout.addWidget(row_auto)

        # 5. Baris Startup & Sistem
        row_sys = self._create_setting_card(
            icon="🚀",
            title="Startup & Sistem",
            desc="Buka saat startup laptop / Muat ulang sistem",
            control_widget=self._create_system_controls()
        )
        set_content_layout.addWidget(row_sys)

        set_scroll.setWidget(set_content)
        layout_set.addWidget(set_scroll)
        return page

    def _create_setting_card(self, icon: str, title: str, desc: str, control_widget: QWidget) -> QFrame:
        card = QFrame()
        card.setStyleSheet("""
            QFrame {
                background: #0C0F17;
                border: 1px solid #192033;
                border-radius: 5px;
            }
        """)
        lay = QHBoxLayout(card)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(6)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(1)

        title_lbl = QLabel(title, card)
        title_lbl.setStyleSheet("color: #f1f5f9; font-size: 11px; font-weight: 700; background: transparent; border: none;")

        desc_lbl = QLabel(desc, card)
        desc_lbl.setStyleSheet("color: #64748b; font-size: 8px; font-weight: 500; background: transparent; border: none;")

        text_layout.addWidget(title_lbl)
        text_layout.addWidget(desc_lbl)

        lay.addLayout(text_layout, 1)
        lay.addWidget(control_widget, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return card

    def _create_sfx_setting_toggle(self) -> QWidget:
        btn = QPushButton()
        btn.setFixedHeight(26)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)

        def update_btn():
            on = self.config.get("sfx_enabled", True)
            btn.setText("🔊 Aktif" if on else "🔇 Bisu")
            if on:
                btn.setStyleSheet("""
                    QPushButton {
                        background: rgba(0, 229, 255, 0.15);
                        color: #38BDF8;
                        border-radius: 4px;
                        padding: 1px 7px;
                        font-size: 11px;
                        font-weight: 700;
                        border: 1px solid rgba(0, 229, 255, 0.35);
                    }
                    QPushButton:hover {
                        background: rgba(0, 229, 255, 0.25);
                    }
                """)
            else:
                btn.setStyleSheet("""
                    QPushButton {
                        background: rgba(255, 255, 255, 0.06);
                        color: #64748b;
                        border-radius: 4px;
                        padding: 1px 7px;
                        font-size: 11px;
                        font-weight: 600;
                        border: 1px solid rgba(255, 255, 255, 0.12);
                    }
                    QPushButton:hover {
                        background: rgba(255, 255, 255, 0.12);
                    }
                """)

        update_btn()

        def on_click():
            new_state = not self.config.get("sfx_enabled", True)
            self.config["sfx_enabled"] = new_state
            FALConfigManager.save(self.config)
            HapticSoundService.get_instance().enabled = new_state
            if new_state:
                HapticSoundService.get_instance().play('pop')
            update_btn()
            if hasattr(self, 'btn_sfx'):
                self.btn_sfx.setText("🔊 SFX" if new_state else "🔇 SFX")

        btn.clicked.connect(on_click)
        return btn

    def _create_eye_cycle_controls(self) -> QWidget:
        container = QWidget()
        lay = QHBoxLayout(container)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)

        opts = [15, 30, 45, 0]
        labels = {15: "15m", 30: "30m", 45: "45m", 0: "Mati"}
        btns = {}

        def update_styles():
            curr_val = self.config.get("eye_cycle_minutes", 0)
            for v, b in btns.items():
                if v == curr_val:
                    b.setStyleSheet("""
                        QPushButton {
                            background: #1A241E;
                            color: #38BDF8;
                            border-radius: 4px;
                            padding: 1px 5px;
                            font-size: 11px;
                            font-weight: 700;
                            border: 1px solid #38BDF8;
                        }
                    """)
                else:
                    b.setStyleSheet("""
                        QPushButton {
                            background: rgba(255, 255, 255, 0.05);
                            color: #94a3b8;
                            border-radius: 4px;
                            padding: 1px 5px;
                            font-size: 11px;
                            font-weight: 600;
                            border: 1px solid rgba(255, 255, 255, 0.1);
                        }
                    """)

        for val in opts:
            b = QPushButton(labels[val], container)
            b.setFixedHeight(18)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            
            def make_handler(v):
                def handler():
                    self.config["eye_cycle_minutes"] = v
                    FALConfigManager.save(self.config)
                    self.eye_cycle_interval = v * 60 if v > 0 else 999999
                    self.eye_cycle_seconds = 0
                    update_styles()
                    HapticSoundService.get_instance().play('pop')
                return handler

            b.clicked.connect(make_handler(val))
            btns[val] = b
            lay.addWidget(b)

        btn_wake = QPushButton("Tes", container)
        btn_wake.setFixedHeight(18)
        btn_wake.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_wake.setStyleSheet("""
            QPushButton {
                background: #15223D;
                color: #38BDF8;
                border-radius: 4px;
                padding: 1px 5px;
                font-size: 11px;
                font-weight: 700;
                border: 1px solid #38BDF8;
            }
            QPushButton:hover {
                background: #1C2D4D;
            }
        """)
        btn_wake.clicked.connect(lambda: (self.trigger_eye_awakening(35), self._morph_to('IDLE'), HapticSoundService.get_instance().play('pop')))
        lay.addWidget(btn_wake)

        update_styles()
        return container

    def _create_hud_controls(self) -> QWidget:
        container = QWidget()
        lay = QHBoxLayout(container)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)

        btn_caps = QPushButton(container)
        btn_caps.setFixedHeight(18)
        btn_caps.setCursor(Qt.CursorShape.PointingHandCursor)

        btn_vol = QPushButton(container)
        btn_vol.setFixedHeight(18)
        btn_vol.setCursor(Qt.CursorShape.PointingHandCursor)

        def update_hud_btns():
            c_on = self.config.get("caps_hud_enabled", True)
            v_on = self.config.get("volume_hud_enabled", True)
            
            btn_caps.setText("Caps: ON" if c_on else "Caps: OFF")
            btn_vol.setText("Vol: ON" if v_on else "Vol: OFF")

            for b, on in [(btn_caps, c_on), (btn_vol, v_on)]:
                if on:
                    b.setStyleSheet("""
                        QPushButton {
                            background: rgba(34, 197, 94, 0.15);
                            color: #4ade80;
                            border-radius: 4px;
                            padding: 1px 5px;
                            font-size: 8px;
                            font-weight: 700;
                            border: 1px solid rgba(34, 197, 94, 0.35);
                        }
                    """)
                else:
                    b.setStyleSheet("""
                        QPushButton {
                            background: rgba(255, 255, 255, 0.05);
                            color: #64748b;
                            border-radius: 4px;
                            padding: 1px 5px;
                            font-size: 8px;
                            font-weight: 600;
                            border: 1px solid rgba(255, 255, 255, 0.1);
                        }
                    """)

        def toggle_caps():
            new_v = not self.config.get("caps_hud_enabled", True)
            self.config["caps_hud_enabled"] = new_v
            FALConfigManager.save(self.config)
            update_hud_btns()
            HapticSoundService.get_instance().play('pop')

        def toggle_vol():
            new_v = not self.config.get("volume_hud_enabled", True)
            self.config["volume_hud_enabled"] = new_v
            FALConfigManager.save(self.config)
            update_hud_btns()
            HapticSoundService.get_instance().play('pop')

        btn_caps.clicked.connect(toggle_caps)
        btn_vol.clicked.connect(toggle_vol)
        lay.addWidget(btn_caps)
        lay.addWidget(btn_vol)
        update_hud_btns()
        return container

    def _create_autohide_toggle(self) -> QWidget:
        btn = QPushButton()
        btn.setFixedHeight(18)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)

        def update_btn():
            on = self.config.get("fullscreen_autohide", True)
            btn.setText("Sembunyi Otomatis: ON" if on else "Selalu Muncul: OFF")
            if on:
                btn.setStyleSheet("""
                    QPushButton {
                        background: rgba(56, 189, 248, 0.15);
                        color: #38BDF8;
                        border-radius: 4px;
                        padding: 1px 7px;
                        font-size: 8px;
                        font-weight: 700;
                        border: 1px solid rgba(56, 189, 248, 0.35);
                    }
                """)
            else:
                btn.setStyleSheet("""
                    QPushButton {
                        background: rgba(255, 255, 255, 0.05);
                        color: #64748b;
                        border-radius: 4px;
                        padding: 1px 7px;
                        font-size: 8px;
                        font-weight: 600;
                        border: 1px solid rgba(255, 255, 255, 0.1);
                    }
                """)

        def on_click():
            new_val = not self.config.get("fullscreen_autohide", True)
            self.config["fullscreen_autohide"] = new_val
            FALConfigManager.save(self.config)
            update_btn()
            HapticSoundService.get_instance().play('pop')

        btn.clicked.connect(on_click)
        update_btn()
        return btn

    def _create_system_controls(self) -> QWidget:
        container = QWidget()
        lay = QHBoxLayout(container)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)

        btn_startup = QPushButton(container)
        btn_startup.setFixedHeight(18)
        btn_startup.setCursor(Qt.CursorShape.PointingHandCursor)

        def is_startup_on():
            try:
                import winreg
                key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ)
                _, _ = winreg.QueryValueEx(key, "FAL_Island")
                winreg.CloseKey(key)
                return True
            except Exception:
                return False

        def update_startup_ui():
            on = is_startup_on()
            btn_startup.setText("Startup: ON" if on else "Startup: OFF")
            if on:
                btn_startup.setStyleSheet("""
                    QPushButton {
                        background: rgba(16, 185, 129, 0.15);
                        color: #34d399;
                        border-radius: 4px;
                        padding: 1px 5px;
                        font-size: 8px;
                        font-weight: 700;
                        border: 1px solid rgba(16, 185, 129, 0.35);
                    }
                """)
            else:
                btn_startup.setStyleSheet("""
                    QPushButton {
                        background: rgba(255, 255, 255, 0.05);
                        color: #64748b;
                        border-radius: 4px;
                        padding: 1px 5px;
                        font-size: 8px;
                        font-weight: 600;
                        border: 1px solid rgba(255, 255, 255, 0.1);
                    }
                """)

        def toggle_startup():
            try:
                import winreg
                curr = is_startup_on()
                key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
                if not curr:
                    bat_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "JALANKAN_FAL.bat"))
                    cmd = f'"{bat_path}"'
                    winreg.SetValueEx(key, "FAL_Island", 0, winreg.REG_SZ, cmd)
                else:
                    try:
                        winreg.DeleteValue(key, "FAL_Island")
                    except Exception:
                        pass
                winreg.CloseKey(key)
            except Exception:
                pass
            update_startup_ui()
            HapticSoundService.get_instance().play('pop')

        btn_startup.clicked.connect(toggle_startup)
        update_startup_ui()
        lay.addWidget(btn_startup)

        btn_restart = QPushButton("Muat Ulang", container)
        btn_restart.setFixedHeight(18)
        btn_restart.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_restart.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1D212A, stop:1 #0B1426);
                color: #F8FAFC;
                border-radius: 4px;
                padding: 1px 5px;
                font-size: 8px;
                font-weight: 700;
                border: 1px solid #15223D;
            }
            QPushButton:hover {
                background: #243963;
            }
        """)
        btn_restart.clicked.connect(self._restart_fal)
        lay.addWidget(btn_restart)

        btn_quit = QPushButton("❌ Tutup", container)
        btn_quit.setFixedHeight(18)
        btn_quit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_quit.setStyleSheet("""
            QPushButton {
                background: rgba(222, 55, 48, 0.12);
                color: #DE3730;
                border-radius: 4px;
                padding: 1px 5px;
                font-size: 8px;
                font-weight: 700;
                border: 1px solid rgba(239, 68, 68, 0.35);
            }
            QPushButton:hover {
                background: rgba(222, 55, 48, 0.25);
            }
        """)
        btn_quit.clicked.connect(lambda: QApplication.quit())
        lay.addWidget(btn_quit)

        return container

    def _restart_fal(self):
        HapticSoundService.get_instance().play('pop')
        self.show_banner(banner_type="icon", icon="•", message="Memuat Ulang FAL...", duration_sec=1.2)
        QTimer.singleShot(1200, self._do_restart_process)

    def _do_restart_process(self):
        try:
            bat_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "JALANKAN_FAL.bat"))
            os.startfile(bat_path)
            QApplication.quit()
        except Exception:
            pass


    def _build_calendar_agenda_page(self) -> QWidget:
        """Membangun halaman Kalender Interaktif & Tasks/Clipboard persis referensi gambar."""
        page = QWidget()
        h_layout = QHBoxLayout(page)
        h_layout.setContentsMargins(4, 2, 4, 2)
        h_layout.setSpacing(6)

        now = datetime.now()
        self.cal_view_year = now.year
        self.cal_view_month = now.month
        self.cal_today_year = now.year
        self.cal_today_month = now.month
        self.cal_today_day = now.day

        # -------------------------------------------------------------
        # SISI KIRI: KALENDER MINI INTERAKTIF (175 px)
        # -------------------------------------------------------------
        cal_container = QWidget(page)
        cal_container.setFixedWidth(230)
        cal_layout = QVBoxLayout(cal_container)
        cal_layout.setContentsMargins(0, 0, 0, 0)
        cal_layout.setSpacing(2)

        # Header Kalender: [ ‹ ]  November 2026  [ › ]
        cal_header = QHBoxLayout()
        cal_header.setContentsMargins(0, 0, 0, 0)
        cal_header.setSpacing(2)

        btn_cal_prev = QPushButton("‹", cal_container)
        btn_cal_next = QPushButton("›", cal_container)
        for b in [btn_cal_prev, btn_cal_next]:
            b.setFixedSize(16, 16)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet("""
                QPushButton {
                    background: transparent;
                    color: #94a3b8;
                    border: none;
                    font-size: 11px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    color: #38BDF8;
                }
            """)

        self.lbl_cal_month = QLabel("", cal_container)
        self.lbl_cal_month.setStyleSheet("color: #f8fafc; font-size: 11px; font-weight: 700;")
        self.lbl_cal_month.setAlignment(Qt.AlignmentFlag.AlignCenter)

        cal_header.addWidget(btn_cal_prev)
        cal_header.addWidget(self.lbl_cal_month, 1)
        cal_header.addWidget(btn_cal_next)
        cal_layout.addLayout(cal_header)

        # Matriks Grid Kalender
        self.cal_grid_widget = QWidget(cal_container)
        self.cal_grid = QGridLayout(self.cal_grid_widget)
        self.cal_grid.setContentsMargins(0, 0, 0, 0)
        self.cal_grid.setSpacing(1)
        cal_layout.addWidget(self.cal_grid_widget)

        btn_cal_prev.clicked.connect(self._prev_calendar_month)
        btn_cal_next.clicked.connect(self._next_calendar_month)
        self._render_mini_calendar()

        h_layout.addWidget(cal_container)

        # Separator Vertikal
        sep = QFrame(page)
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setStyleSheet("color: rgba(255, 255, 255, 0.12);")
        sep.setFixedHeight(175)
        h_layout.addWidget(sep)

        # -------------------------------------------------------------
        # SISI KANAN: AGENDA TASKS & CLIPBOARD (Persis Screenshot)
        # -------------------------------------------------------------
        right_panel = QWidget(page)
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(2)

        # Header Info Hari Ini + Libur
        info_header = QHBoxLayout()
        info_header.setSpacing(4)
        
        lbl_today_title = QLabel("Hari ini", right_panel)
        lbl_today_title.setStyleSheet("color: #f8fafc; font-size: 11px; font-weight: 700;")
        
        lbl_today_sub = QLabel("Libur: Natal - Jum, 25 Des (41 hari lagi)", right_panel)
        lbl_today_sub.setStyleSheet("color: #64748b; font-size: 10.5px; font-weight: 500;")
        
        info_header.addWidget(lbl_today_title)
        info_header.addStretch()
        info_header.addWidget(lbl_today_sub)
        right_layout.addLayout(info_header)

        # Segmented Control: [ ✓ Tasks ]  [ 📋 Clipboard ]
        task_mode_row = QHBoxLayout()
        task_mode_row.setSpacing(3)

        self.btn_subtab_tasks = QPushButton("Tasks", right_panel)
        self.btn_subtab_clips = QPushButton("Clipboard", right_panel)
        
        for b in [self.btn_subtab_tasks, self.btn_subtab_clips]:
            b.setFixedHeight(18)
            b.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_subtab_tasks.clicked.connect(lambda: self._switch_agenda_submode("TASKS"))
        self.btn_subtab_clips.clicked.connect(lambda: self._switch_agenda_submode("CLIPS"))

        self.lbl_task_counter = QLabel("0 dari 2", right_panel)
        self.lbl_task_counter.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: 600;")

        task_mode_row.addWidget(self.btn_subtab_tasks)
        task_mode_row.addWidget(self.btn_subtab_clips)
        task_mode_row.addStretch()
        task_mode_row.addWidget(self.lbl_task_counter)
        right_layout.addLayout(task_mode_row)

        # Stacked Container: Tasks vs Clipboard
        self.agenda_stack = QStackedWidget(right_panel)

        # Page 0: Tasks List & Add Input
        task_page = QWidget()
        task_page_layout = QVBoxLayout(task_page)
        task_page_layout.setContentsMargins(0, 0, 0, 0)
        task_page_layout.setSpacing(2)

        self.task_scroll = QScrollArea(task_page)
        self.task_scroll.setWidgetResizable(True)
        self.task_scroll.setFixedHeight(120)
        self.task_scroll.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollBar:vertical {
                width: 2px;
                background: transparent;
            }
            QScrollBar::handle:vertical {
                background: #38BDF8;
                border-radius: 1px;
            }
        """)

        self.task_list_widget = QWidget()
        self.task_list_layout = QVBoxLayout(self.task_list_widget)
        self.task_list_layout.setContentsMargins(0, 0, 0, 0)
        self.task_list_layout.setSpacing(2)
        self.task_list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.task_scroll.setWidget(self.task_list_widget)
        task_page_layout.addWidget(self.task_scroll)

        # Add Task Input Box: [ Add a task... ]
        add_row = QHBoxLayout()
        add_row.setContentsMargins(0, 0, 0, 0)
        add_row.setSpacing(3)

        self.edit_new_task = QLineEdit(task_page)
        self.edit_new_task.setPlaceholderText("Add a task...")
        self.edit_new_task.setFixedHeight(20)
        self.edit_new_task.setStyleSheet("""
            QLineEdit {
                background: #0E1729;
                color: #f8fafc;
                border: 1px solid #1C2D4D;
                border-radius: 4px;
                padding: 1px 6px;
                font-size: 11px;
            }
            QLineEdit:focus {
                border: 1px solid #38BDF8;
            }
        """)
        self.edit_new_task.returnPressed.connect(self._add_new_task)

        btn_add_task = QPushButton("+", task_page)
        btn_add_task.setFixedSize(20, 20)
        btn_add_task.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add_task.setStyleSheet("""
            QPushButton {
                background: #15223D;
                color: #38BDF8;
                border: 1px solid #1C2D4D;
                border-radius: 4px;
                font-size: 11px;
                font-weight: bold;
            }
            QPushButton:hover {
                background: #1C2D4D;
            }
        """)
        btn_add_task.clicked.connect(self._add_new_task)

        add_row.addWidget(self.edit_new_task, 1)
        add_row.addWidget(btn_add_task)
        task_page_layout.addLayout(add_row)

        self.agenda_stack.addWidget(task_page) # Index 0: Tasks

        # Page 1: Clipboard Snippets List
        clip_page = QWidget()
        clip_page_layout = QVBoxLayout(clip_page)
        clip_page_layout.setContentsMargins(0, 0, 0, 0)
        clip_page_layout.setSpacing(2)

        self.agenda_clip_scroll = QScrollArea(clip_page)
        self.agenda_clip_scroll.setWidgetResizable(True)
        self.agenda_clip_scroll.setFixedHeight(84)
        self.agenda_clip_scroll.setStyleSheet("""
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollBar:vertical {
                width: 2px;
                background: transparent;
            }
            QScrollBar::handle:vertical {
                background: #38BDF8;
                border-radius: 1px;
            }
        """)

        self.agenda_clip_list_widget = QWidget()
        self.agenda_clip_list_layout = QVBoxLayout(self.agenda_clip_list_widget)
        self.agenda_clip_list_layout.setContentsMargins(0, 0, 0, 0)
        self.agenda_clip_list_layout.setSpacing(2)
        self.agenda_clip_list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.agenda_clip_scroll.setWidget(self.agenda_clip_list_widget)
        clip_page_layout.addWidget(self.agenda_clip_scroll)

        self.agenda_stack.addWidget(clip_page) # Index 1: Clipboard

        right_layout.addWidget(self.agenda_stack, 1)
        h_layout.addWidget(right_panel, 1)

        self.tasks_list = FALTasksManager.load()
        self._switch_agenda_submode("TASKS")
        self._refresh_tasks_ui()
        self._refresh_agenda_clipboard_ui()

        return page

    def _prev_calendar_month(self):
        if self.cal_view_month == 1:
            self.cal_view_month = 12
            self.cal_view_year -= 1
        else:
            self.cal_view_month -= 1
        self._render_mini_calendar()
        HapticSoundService.get_instance().play('pop')

    def _next_calendar_month(self):
        if self.cal_view_month == 12:
            self.cal_view_month = 1
            self.cal_view_year += 1
        else:
            self.cal_view_month += 1
        self._render_mini_calendar()
        HapticSoundService.get_instance().play('pop')

    def _render_mini_calendar(self):
        while self.cal_grid.count():
            item = self.cal_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        m_name = calendar.month_name[self.cal_view_month]
        self.lbl_cal_month.setText(f"{m_name} {self.cal_view_year}")

        headers = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        for col, h in enumerate(headers):
            lbl = QLabel(h, self.cal_grid_widget)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("color: #64748b; font-size: 7.5px; font-weight: 700;")
            self.cal_grid.addWidget(lbl, 0, col)

        cal_matrix = calendar.monthcalendar(self.cal_view_year, self.cal_view_month)
        for r_idx, week in enumerate(cal_matrix):
            for c_idx, d_num in enumerate(week):
                if d_num == 0:
                    lbl = QLabel("", self.cal_grid_widget)
                    self.cal_grid.addWidget(lbl, r_idx + 1, c_idx)
                else:
                    is_today = (
                        self.cal_view_year == self.cal_today_year and
                        self.cal_view_month == self.cal_today_month and
                        d_num == self.cal_today_day
                    )
                    lbl_day = QLabel(str(d_num), self.cal_grid_widget)
                    lbl_day.setFixedSize(18, 14)
                    lbl_day.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    if is_today:
                        lbl_day.setStyleSheet("""
                            QLabel {
                                background: rgba(0, 229, 255, 0.25);
                                color: #38BDF8;
                                border: 1.2px solid #38BDF8;
                                border-radius: 7px;
                                font-size: 8px;
                                font-weight: 800;
                            }
                        """)
                    else:
                        lbl_day.setStyleSheet("""
                            QLabel {
                                color: #cbd5e1;
                                font-size: 8px;
                                font-weight: 500;
                                background: transparent;
                            }
                            QLabel:hover {
                                background: #15223D;
                                border-radius: 3px;
                            }
                        """)
                    self.cal_grid.addWidget(lbl_day, r_idx + 1, c_idx)

    def _switch_agenda_submode(self, mode: str):
        if mode == "TASKS":
            self.agenda_stack.setCurrentIndex(0)
            self.btn_subtab_tasks.setStyleSheet("""
                QPushButton {
                    background: #0E1729;
                    color: #38BDF8;
                    border-radius: 4px;
                    padding: 1px 6px;
                    font-size: 11px;
                    font-weight: 700;
                    border: 1px solid #38BDF8;
                }
            """)
            self.btn_subtab_clips.setStyleSheet("""
                QPushButton {
                    background: #050A14;
                    color: #94a3b8;
                    border-radius: 4px;
                    padding: 1px 6px;
                    font-size: 11px;
                    font-weight: 600;
                    border: 1px solid #1C2D4D;
                }
            """)
        else:
            self.agenda_stack.setCurrentIndex(1)
            self.btn_subtab_clips.setStyleSheet("""
                QPushButton {
                    background: #0E1729;
                    color: #38BDF8;
                    border-radius: 4px;
                    padding: 1px 6px;
                    font-size: 11px;
                    font-weight: 700;
                    border: 1px solid #38BDF8;
                }
            """)
            self.btn_subtab_tasks.setStyleSheet("""
                QPushButton {
                    background: #050A14;
                    color: #94a3b8;
                    border-radius: 4px;
                    padding: 1px 6px;
                    font-size: 11px;
                    font-weight: 600;
                    border: 1px solid #1C2D4D;
                }
            """)

    def _refresh_tasks_ui(self):
        if not hasattr(self, 'task_list_layout'):
            return
        while self.task_list_layout.count():
            item = self.task_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        done_count = sum(1 for t in self.tasks_list if t.get("done", False))
        total_count = len(self.tasks_list)
        if hasattr(self, 'lbl_task_counter'):
            self.lbl_task_counter.setText(f"{done_count} dari {total_count}")

        if not self.tasks_list:
            emp = QLabel("Tidak ada tugas. Tambahkan di bawah!", self.task_list_widget)
            emp.setStyleSheet("color: #64748b; font-size: 8px; font-style: italic; padding: 4px;")
            self.task_list_layout.addWidget(emp)
        else:
            for task in self.tasks_list:
                w = TaskItemWidget(
                    task,
                    on_toggle=self._toggle_task_item,
                    on_delete=self._delete_task_item,
                    parent=self.task_list_widget
                )
                self.task_list_layout.addWidget(w)

    def _toggle_task_item(self, task_data: dict):
        task_data["done"] = not task_data.get("done", False)
        FALTasksManager.save(self.tasks_list)
        self._refresh_tasks_ui()
        HapticSoundService.get_instance().play('pop')

    def _delete_task_item(self, task_data: dict):
        if task_data in self.tasks_list:
            self.tasks_list.remove(task_data)
            FALTasksManager.save(self.tasks_list)
            self._refresh_tasks_ui()
            HapticSoundService.get_instance().play('pop')

    def _add_new_task(self):
        text = self.edit_new_task.text().strip()
        if not text:
            return
        self.tasks_list.append({"text": text, "done": False})
        FALTasksManager.save(self.tasks_list)
        self.edit_new_task.clear()
        self._refresh_tasks_ui()
        HapticSoundService.get_instance().play('pop')

    def _refresh_agenda_clipboard_ui(self):
        if not hasattr(self, 'agenda_clip_list_layout'):
            return
        while self.agenda_clip_list_layout.count():
            item = self.agenda_clip_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not self.clipboard_history:
            emp = QLabel("Belum ada teks di clipboard.", self.agenda_clip_list_widget)
            emp.setStyleSheet("color: #64748b; font-size: 8px; font-style: italic; padding: 4px;")
            self.agenda_clip_list_layout.addWidget(emp)
        else:
            for txt in self.clipboard_history:
                item = ClipboardSnippetItem(
                    txt,
                    on_copy=self._copy_snippet,
                    on_delete=self._remove_snippet,
                    parent=self.agenda_clip_list_widget
                )
                self.agenda_clip_list_layout.addWidget(item)
