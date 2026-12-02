import os
import winreg
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QFrame, QStackedWidget, QScrollArea, QComboBox, QApplication, QSizePolicy
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPainter, QPainterPath, QColor, QPen, QLinearGradient


class MacTrafficLightButton(QPushButton):
    """Authentic macOS Traffic Light button (Close/Minimize/Maximize) with hover glyph."""
    def __init__(self, color_hex: str, symbol: str, tooltip: str, parent=None):
        super().__init__("", parent)
        self.base_color = QColor(color_hex)
        self.symbol = symbol
        self.hovered = False
        self.setFixedSize(13, 13)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)

    def enterEvent(self, event):
        self.hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(self.base_color.darker(120), 0.7))
        p.setBrush(self.base_color)
        p.drawEllipse(1, 1, 11, 11)
        if self.hovered:
            p.setPen(QPen(QColor(25, 10, 10, 220), 1.3))
            if self.symbol == "×":
                p.drawLine(4, 4, 9, 9)
                p.drawLine(9, 4, 4, 9)
            elif self.symbol == "−":
                p.drawLine(3, 6, 10, 6)
            elif self.symbol == "+":
                p.drawLine(6, 3, 6, 10)
                p.drawLine(3, 6, 10, 6)


class NavyToggleSwitch(QPushButton):
    """Tactile Deep Navy Toggle Switch (#38BDF8 active, #1C2D4D inactive)."""
    def __init__(self, checked: bool = True, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(42, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = QColor("#38BDF8") if self.isChecked() else QColor("#091120")
        border = QColor("#38BDF8") if self.isChecked() else QColor("#243963")
        p.setPen(QPen(border, 1.2))
        p.setBrush(bg)
        p.drawRoundedRect(1, 1, 40, 20, 10, 10)

        knob_x = 22 if self.isChecked() else 4
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#050A14") if self.isChecked() else QColor("#94A3B8"))
        p.drawEllipse(knob_x, 3, 16, 16)


class FALSettingsWindow(QWidget):
    """Standalone 900x620 Deep Dark Navy macOS-Style Settings Window for FAL."""
    def __init__(self, island_window=None):
        super().__init__(None)
        self.island = island_window
        self.drag_pos = None

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.resize(960, 620)
        self._center_on_screen()
        self._init_ui()

    def _center_on_screen(self):
        screen = QApplication.primaryScreen().geometry()
        self.move((screen.width() - self.width()) // 2, (screen.height() - self.height()) // 2)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(0.5, 0.5, self.width() - 1, self.height() - 1, 16, 16)
        p.setPen(QPen(QColor("#1C2D4D"), 1.3))
        p.setBrush(QColor("#050A14"))
        p.drawPath(path)

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(1, 1, 1, 1)
        root.setSpacing(0)

        # 1. CUSTOM FRAMELESS macOS TITLEBAR (42px)
        titlebar = QFrame(self)
        titlebar.setFixedHeight(42)
        titlebar.setStyleSheet("""
            QFrame {
                background: #091120;
                border-top-left-radius: 16px;
                border-top-right-radius: 16px;
                border-bottom: 1px solid #1C2D4D;
            }
        """)
        tb_lay = QHBoxLayout(titlebar)
        tb_lay.setContentsMargins(16, 0, 16, 0)
        tb_lay.setSpacing(8)

        btn_close = MacTrafficLightButton("#FF5F56", "×", "Tutup Pengaturan", titlebar)
        btn_min = MacTrafficLightButton("#FFBD2E", "−", "Perkecil", titlebar)
        btn_max = MacTrafficLightButton("#27C93F", "+", "Perbesar / Normal", titlebar)

        btn_close.clicked.connect(self.hide)
        btn_min.clicked.connect(self.showMinimized)
        btn_max.clicked.connect(lambda: self.showNormal() if self.isMaximized() else self.showMaximized())

        tb_lay.addWidget(btn_close)
        tb_lay.addWidget(btn_min)
        tb_lay.addWidget(btn_max)
        tb_lay.addSpacing(12)

        lbl_win_title = QLabel("FAL Settings", titlebar)
        lbl_win_title.setStyleSheet("color: #94A3B8; font-size: 13px; font-weight: 600; font-family: 'Segoe UI Variable Display', 'Segoe UI', sans-serif; border: none;")
        tb_lay.addWidget(lbl_win_title)
        tb_lay.addStretch()

        btn_tb_restart = QPushButton("Restart FAL", titlebar)
        btn_tb_restart.setFixedHeight(26)
        btn_tb_restart.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_tb_restart.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #15223D, stop:1 #0E1729);
                color: #F8FAFC;
                border-top: 1px solid #243963;
                border-bottom: 2px solid #03060C;
                border-radius: 6px;
                padding: 0 12px;
                font-size: 11.5px;
                font-weight: 600;
            }
            QPushButton:hover { color: #38BDF8; }
        """)
        btn_tb_restart.clicked.connect(lambda: self.island._restart_fal() if self.island else None)
        tb_lay.addWidget(btn_tb_restart)

        titlebar.mousePressEvent = self._tb_mouse_press
        titlebar.mouseMoveEvent = self._tb_mouse_move
        root.addWidget(titlebar)

        # 2. MAIN SPLIT BODY (Scrollable Sidebar 235px + Content Area)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        sidebar_frame = QFrame(self)
        sidebar_frame.setFixedWidth(235)
        sidebar_frame.setStyleSheet("""
            QFrame {
                background: #091120;
                border-bottom-left-radius: 16px;
                border-right: 1px solid #1C2D4D;
            }
        """)
        sb_outer = QVBoxLayout(sidebar_frame)
        sb_outer.setContentsMargins(14, 14, 14, 14)
        sb_outer.setSpacing(10)

        # Branding header
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        badge = QLabel("FAL", sidebar_frame)
        badge.setFixedSize(32, 32)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet("""
            background: #0E1729;
            color: #38BDF8;
            border: 1px solid #243963;
            border-radius: 8px;
            font-size: 11px;
            font-weight: 800;
        """)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        lbl_b1 = QLabel("FAL Island", sidebar_frame)
        lbl_b1.setStyleSheet("color: #F8FAFC; font-size: 14px; font-weight: 700; border: none;")
        lbl_b2 = QLabel("Version 2.1.0", sidebar_frame)
        lbl_b2.setStyleSheet("color: #94A3B8; font-size: 11px; border: none;")
        brand_text.addWidget(lbl_b1)
        brand_text.addWidget(lbl_b2)
        brand_row.addWidget(badge)
        brand_row.addLayout(brand_text)
        brand_row.addStretch()
        sb_outer.addLayout(brand_row)

        # Search input
        self.search_box = QLineEdit(sidebar_frame)
        self.search_box.setPlaceholderText("Search settings...")
        self.search_box.setFixedHeight(32)
        self.search_box.setStyleSheet("""
            QLineEdit {
                background: #050A14;
                color: #F8FAFC;
                border: 1px solid #1C2D4D;
                border-radius: 7px;
                padding: 0 10px;
                font-size: 12.5px;
            }
            QLineEdit:focus { border: 1px solid #38BDF8; }
        """)
        self.search_box.textChanged.connect(self._filter_nav)
        sb_outer.addWidget(self.search_box)

        # Scrollable nav list
        sb_scroll = QScrollArea(sidebar_frame)
        sb_scroll.setWidgetResizable(True)
        sb_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sb_scroll.setStyleSheet("""
            QScrollArea { background: transparent; border: none; }
            QScrollBar:vertical { width: 4px; background: transparent; }
            QScrollBar::handle:vertical { background: #1C2D4D; border-radius: 2px; }
        """)
        sb_inner = QWidget()
        sb_inner.setStyleSheet("background: transparent;")
        sb_lay = QVBoxLayout(sb_inner)
        sb_lay.setContentsMargins(0, 0, 4, 0)
        sb_lay.setSpacing(4)

        self.nav_buttons = []
        nav_groups = [
            ("BASICS", [("General", 0), ("About", 1)]),
            ("ISLAND", [("Appearance & Behavior", 2), ("Mascot & Dojutsu", 3)]),
            ("FEATURES", [
                ("Music & Lyrics", 4),
                ("Prayer & Solar Arc", 5),
                ("Notifications & OSD", 6),
                ("Wellness & Timer", 7),
                ("System & Power", 8),
            ]),
        ]

        for group_name, items in nav_groups:
            lbl_g = QLabel(group_name, sb_inner)
            lbl_g.setStyleSheet("color: #64748B; font-size: 10px; font-weight: 700; letter-spacing: 0.7px; margin-top: 8px; margin-bottom: 2px; border: none;")
            sb_lay.addWidget(lbl_g)
            for label, idx in items:
                btn = QPushButton(label, sb_inner)
                btn.setFixedHeight(32)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda checked=False, i=idx: self._switch_page(i))
                sb_lay.addWidget(btn)
                self.nav_buttons.append((btn, label, idx))

        sb_lay.addStretch()
        sb_scroll.setWidget(sb_inner)
        sb_outer.addWidget(sb_scroll, 1)
        body.addWidget(sidebar_frame)

        # --- RIGHT CONTENT SCROLL AREA ---
        content_scroll = QScrollArea(self)
        content_scroll.setWidgetResizable(True)
        content_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content_scroll.setStyleSheet("""
            QScrollArea { background: transparent; border: none; }
            QScrollBar:vertical { width: 5px; background: transparent; }
            QScrollBar::handle:vertical { background: #1C2D4D; border-radius: 2px; }
        """)
        content_wrap = QWidget()
        content_wrap.setStyleSheet("background: transparent;")
        cw_lay = QVBoxLayout(content_wrap)
        cw_lay.setContentsMargins(20, 18, 22, 18)
        cw_lay.setSpacing(12)

        self.stack = QStackedWidget(content_wrap)
        self.stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.stack.setMinimumWidth(0)
        self.stack.addWidget(self._build_page_general())     # 0
        self.stack.addWidget(self._build_page_about())       # 1
        self.stack.addWidget(self._build_page_behavior())    # 2
        self.stack.addWidget(self._build_page_dojutsu())     # 3
        self.stack.addWidget(self._build_page_music())       # 4
        self.stack.addWidget(self._build_page_sholat())      # 5
        self.stack.addWidget(self._build_page_notifs())      # 6
        self.stack.addWidget(self._build_page_wellness())    # 7
        self.stack.addWidget(self._build_page_system())      # 8

        cw_lay.addWidget(self.stack)
        content_scroll.setWidget(content_wrap)
        body.addWidget(content_scroll, 1)
        root.addLayout(body, 1)

        self._switch_page(0)

    def _tb_mouse_press(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def _tb_mouse_move(self, event):
        if self.drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self.drag_pos)

    def _filter_nav(self, text: str):
        q = text.strip().lower()
        for btn, label, _ in self.nav_buttons:
            btn.setVisible(not q or q in label.lower())

    def _switch_page(self, idx: int):
        self.stack.setCurrentIndex(idx)
        for btn, _, b_idx in self.nav_buttons:
            if b_idx == idx:
                btn.setStyleSheet("""
                    QPushButton {
                        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #15223D, stop:1 #0E1729);
                        color: #38BDF8;
                        border-top: 1px solid #243963;
                        border-left: 2px solid #38BDF8;
                        border-bottom: 2px solid #03060C;
                        border-radius: 7px;
                        text-align: left;
                        padding: 0 12px;
                        font-size: 13px;
                        font-weight: 700;
                    }
                """)
            else:
                btn.setStyleSheet("""
                    QPushButton {
                        background: transparent;
                        color: #94A3B8;
                        border: none;
                        border-radius: 7px;
                        text-align: left;
                        padding: 0 12px;
                        font-size: 13px;
                        font-weight: 500;
                    }
                    QPushButton:hover {
                        background: #0E1729;
                        color: #F8FAFC;
                    }
                """)

    def _section_header(self, title: str, subtitle: str) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 0, 0, 8)
        l.setSpacing(3)
        t = QLabel(title, w)
        t.setStyleSheet("color: #F8FAFC; font-size: 21px; font-weight: 700; font-family: 'Segoe UI Variable Display', 'Segoe UI', sans-serif;")
        s = QLabel(subtitle, w)
        s.setWordWrap(True)
        s.setStyleSheet("color: #94A3B8; font-size: 13px;")
        l.addWidget(t)
        l.addWidget(s)
        return w

    def _card_row(self, title: str, desc: str, control: QWidget) -> QFrame:
        card = QFrame()
        card.setStyleSheet("""
            QFrame {
                background: #0E1729;
                border: 1px solid #1C2D4D;
                border-radius: 10px;
            }
        """)
        lay = QHBoxLayout(card)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(14)

        txt = QVBoxLayout()
        txt.setSpacing(2)
        lt = QLabel(title, card)
        lt.setStyleSheet("color: #F8FAFC; font-size: 13.5px; font-weight: 600; border: none;")
        ld = QLabel(desc, card)
        ld.setWordWrap(True)
        ld.setStyleSheet("color: #94A3B8; font-size: 11.5px; border: none;")
        txt.addWidget(lt)
        txt.addWidget(ld)

        lay.addLayout(txt, 1)
        lay.addWidget(control)
        return card

    def _seg_buttons(self, options: list, cfg_key: str, default_val, on_change=None) -> QWidget:
        wrap = QWidget()
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        btns = {}

        def refresh():
            cur = self._get_cfg(cfg_key, default_val)
            for v, b in btns.items():
                if v == cur:
                    b.setStyleSheet("background: #38BDF8; color: #050A14; border: none; border-radius: 6px; padding: 5px 12px; font-size: 12px; font-weight: 700;")
                else:
                    b.setStyleSheet("background: #050A14; color: #94A3B8; border: 1px solid #1C2D4D; border-radius: 6px; padding: 5px 12px; font-size: 12px;")

        for val, lbl in options:
            b = QPushButton(lbl, wrap)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            def make_fn(v):
                def fn():
                    self._set_cfg(cfg_key, v)
                    refresh()
                    if on_change:
                        on_change(v)
                return fn
            b.clicked.connect(make_fn(val))
            btns[val] = b
            lay.addWidget(b)
        refresh()
        return wrap

    def _get_cfg(self, key: str, default=True):
        if self.island and hasattr(self.island, "config"):
            return self.island.config.get(key, default)
        return default

    def _set_cfg(self, key: str, val):
        if self.island and hasattr(self.island, "config"):
            self.island.config[key] = val
            from island_ui import FALConfigManager
            FALConfigManager.save(self.island.config)

    def _is_startup_enabled(self) -> bool:
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ)
            winreg.QueryValueEx(key, "FAL_Dynamic_Island")
            winreg.CloseKey(key)
            return True
        except Exception:
            return False

    def _toggle_startup(self, enable: bool):
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
            if enable:
                vbs_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Mulai_FAL.vbs")
                if not os.path.exists(vbs_path):
                    vbs_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_silent.vbs")
                winreg.SetValueEx(key, "FAL_Dynamic_Island", 0, winreg.REG_SZ, f'wscript.exe "{vbs_path}"')
            else:
                try:
                    winreg.DeleteValue(key, "FAL_Dynamic_Island")
                except FileNotFoundError:
                    pass
            winreg.CloseKey(key)
        except Exception:
            pass

    def _build_page_general(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._section_header("General", "Bahasa, startup Windows, dan audio feedback sistem."))

        lang_ctrl = self._seg_buttons([("Indonesia", "Bahasa Indonesia"), ("English", "English")], "language", "Indonesia")
        lay.addWidget(self._card_row("Language / Bahasa", "Pilih bahasa tampilan antarmuka FAL.", lang_ctrl))

        sw_startup = NavyToggleSwitch(self._is_startup_enabled())
        sw_startup.clicked.connect(lambda: self._toggle_startup(sw_startup.isChecked()))
        lay.addWidget(self._card_row("Start with Windows", "Otomatis jalankan FAL secara senyap saat Windows 11 menyala.", sw_startup))

        sw_sfx = NavyToggleSwitch(self._get_cfg("sfx_enabled", True))
        def on_sfx():
            val = sw_sfx.isChecked()
            self._set_cfg("sfx_enabled", val)
            if self.island:
                from island_ui import HapticSoundService
                HapticSoundService.get_instance().enabled = val
        sw_sfx.clicked.connect(on_sfx)
        lay.addWidget(self._card_row("Audio Haptic SFX", "Efek suara mekanik halus saat berpindah menu & notifikasi.", sw_sfx))

        lay.addStretch()
        return p

    def _build_page_about(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._section_header("About FAL", "Fun Assistant Land — Dynamic Island untuk Windows 11."))

        btn_ver = QPushButton("v2.1.0 Stable")
        btn_ver.setFixedHeight(30)
        btn_ver.setStyleSheet("background: #050A14; color: #38BDF8; border: 1px solid #1C2D4D; border-radius: 6px; padding: 0 14px; font-size: 12px; font-weight: 700;")
        lay.addWidget(self._card_row("FAL Notch", "Dibangun oleh Muhammad Faari Akbar & EV (SYSTEM JF).", btn_ver))
        lay.addStretch()
        return p

    def _build_page_behavior(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._section_header("Appearance & Behavior", "Kontrol fullscreen autohide, gulir mouse di notch, dan daftar hitam game."))

        sw_fs = NavyToggleSwitch(self._get_cfg("fullscreen_autohide", True))
        sw_fs.clicked.connect(lambda: self._set_cfg("fullscreen_autohide", sw_fs.isChecked()))
        lay.addWidget(self._card_row("Hide in Fullscreen / Games", "Sembunyikan notch otomatis saat menonton video layar penuh atau bermain game.", sw_fs))

        wheel_ctrl = self._seg_buttons([("Volume", "Adjust Volume"), ("None", "Disabled")], "scroll_action", "Volume")
        lay.addWidget(self._card_row("Mouse Wheel on Notch", "Putar roda mouse di atas notch untuk mengatur volume Windows secara cepat.", wheel_ctrl))

        bl_text = ", ".join(self._get_cfg("blacklist", ["valorant.exe"]))
        inp_bl = QLineEdit(bl_text)
        inp_bl.setFixedWidth(220)
        inp_bl.setFixedHeight(30)
        inp_bl.setStyleSheet("background: #050A14; color: #F8FAFC; border: 1px solid #1C2D4D; border-radius: 6px; padding: 0 10px; font-size: 12px;")
        def save_bl():
            items = [x.strip() for x in inp_bl.text().split(",") if x.strip()]
            self._set_cfg("blacklist", items)
        inp_bl.editingFinished.connect(save_bl)
        lay.addWidget(self._card_row("App Blacklist", "Pisahkan dengan koma (misal: valorant.exe, cs2.exe).", inp_bl))

        lay.addStretch()
        return p

    def _build_page_dojutsu(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._section_header("Mascot & Dojutsu", "Pilih karakter animasi notch (Cyber-Kitsune atau Sharingan & Rinnegan) serta mood baterai."))

        def on_mode_change(mk):
            if self.island:
                if mk == "off":
                    self.island._sleep_eyes()
                else:
                    self.island.trigger_eye_awakening(25, force_mode=mk)

        mode_ctrl = self._seg_buttons(
            [("dojutsu", "Sharingan"), ("kitsune", "Kitsune 3D"), ("off", "Mati")],
            "idle_anim_mode", "dojutsu", on_change=on_mode_change
        )
        lay.addWidget(self._card_row("Idle Companion Mode", "Animasi yang muncul di tengah notch hitam polos.", mode_ctrl))

        def on_cycle_change(v):
            if self.island:
                self.island.eye_cycle_interval = v * 60 if v > 0 else 999999
                self.island.eye_cycle_seconds = 0

        cycle_ctrl = self._seg_buttons([(15, "15m"), (30, "30m"), (45, "45m"), (0, "Mati")], "eye_cycle_minutes", 45, on_change=on_cycle_change)
        lay.addWidget(self._card_row("Siklus Animasi Otomatis", "Jarak waktu kemunculan animasi secara otomatis.", cycle_ctrl))

        sw_mood = NavyToggleSwitch(self._get_cfg("battery_moods", True))
        sw_mood.clicked.connect(lambda: self._set_cfg("battery_moods", sw_mood.isChecked()))
        lay.addWidget(self._card_row("Kitsune Battery Moods", "Ekspresi mata Kitsune berubah saat laptop mengisi daya atau baterai lemah.", sw_mood))

        btn_tes = QPushButton("Tes Animasi Sekarang")
        btn_tes.setFixedHeight(30)
        btn_tes.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_tes.setStyleSheet("background: #15223D; color: #38BDF8; border: 1px solid #243963; border-radius: 6px; padding: 0 14px; font-size: 12px; font-weight: 700;")
        btn_tes.clicked.connect(lambda: (self.island.trigger_eye_awakening(25), self.island._morph_to("IDLE")) if self.island else None)
        lay.addWidget(self._card_row("Pratinjau Notch", "Jalankan animasi aktif sekarang di notch atas layar.", btn_tes))

        lay.addStretch()
        return p

    def _build_page_music(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._section_header("Music & Lyrics", "Integrasi Spotify/YouTube Windows dan sinkronisasi lirik LRCLIB."))

        sw_auto = NavyToggleSwitch(self._get_cfg("music_auto_show", True))
        sw_auto.clicked.connect(lambda: self._set_cfg("music_auto_show", sw_auto.isChecked()))
        lay.addWidget(self._card_row("Auto-Show on Play", "Tampilkan bar musik otomatis di notch saat lagu diputar.", sw_auto))

        off_wrap = QWidget()
        off_lay = QHBoxLayout(off_wrap)
        off_lay.setContentsMargins(0, 0, 0, 0)
        off_lay.setSpacing(6)
        lbl_off = QLabel(f"{float(self._get_cfg('lyrics_offset', 0.0)):+.1f}s")
        lbl_off.setStyleSheet("color: #38BDF8; font-size: 13px; font-weight: 700; padding: 0 8px; border: none;")

        def adj(d):
            if self.island:
                self.island._adjust_lyrics_offset(d)
                lbl_off.setText(f"{float(self._get_cfg('lyrics_offset', 0.0)):+.1f}s")

        for lbl, delta in [("-0.5s", -0.5), ("Reset", 0.0), ("+0.5s", 0.5)]:
            b = QPushButton(lbl)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet("background: #050A14; color: #F8FAFC; border: 1px solid #1C2D4D; border-radius: 6px; padding: 5px 12px; font-size: 12px; font-weight: 600;")
            if delta == 0.0:
                def do_reset():
                    self._set_cfg("lyrics_offset", 0.0)
                    lbl_off.setText("+0.0s")
                    if self.island and hasattr(self.island, "lbl_lyric_sync"):
                        self.island.lbl_lyric_sync.setText("Sync: +0.0s")
                b.clicked.connect(do_reset)
            else:
                b.clicked.connect(lambda checked=False, dd=delta: adj(dd))
            off_lay.addWidget(b)
        off_lay.insertWidget(1, lbl_off)
        lay.addWidget(self._card_row("Lyrics Timing Offset", "Atur jeda lirik jika terlalu cepat atau terlambat dibanding audio.", off_wrap))

        lay.addStretch()
        return p

    def _build_page_sholat(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._section_header("Prayer & Solar Arc", "Pengingat waktu sholat, jeda musik saat adzan, dan lokasi kota."))

        sw_prayer = NavyToggleSwitch(self._get_cfg("prayer_alert_enabled", True))
        sw_prayer.clicked.connect(lambda: self._set_cfg("prayer_alert_enabled", sw_prayer.isChecked()))
        lay.addWidget(self._card_row("Notifikasi Waktu Sholat", "Munculkan banner pengingat saat masuk waktu sholat.", sw_prayer))

        sw_pause = NavyToggleSwitch(self._get_cfg("pause_music_adzan", True))
        sw_pause.clicked.connect(lambda: self._set_cfg("pause_music_adzan", sw_pause.isChecked()))
        lay.addWidget(self._card_row("Pause Music on Adzan", "Jeda pemutaran musik otomatis saat masuk waktu adzan.", sw_pause))

        btn_ref = QPushButton("Refresh Lokasi")
        btn_ref.setFixedHeight(30)
        btn_ref.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ref.setStyleSheet("background: #15223D; color: #38BDF8; border: 1px solid #243963; border-radius: 6px; padding: 0 14px; font-size: 12px; font-weight: 700;")
        btn_ref.clicked.connect(lambda: self.island._manual_refresh_location() if self.island else None)
        lay.addWidget(self._card_row("Sinkronisasi Lokasi Kota", "Perbarui jadwal sholat & lintasan Solar Arc sesuai lokasi terkini.", btn_ref))

        lay.addStretch()
        return p

    def _build_page_notifs(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._section_header("Notifications & OSD", "Banner pengganti HUD bawaan Windows di notch atas."))

        sw_caps = NavyToggleSwitch(self._get_cfg("caps_hud_enabled", True))
        sw_caps.clicked.connect(lambda: self._set_cfg("caps_hud_enabled", sw_caps.isChecked()))
        lay.addWidget(self._card_row("Caps Lock HUD", "Tampilkan indikator Caps Lock ON/OFF di notch.", sw_caps))

        sw_vol = NavyToggleSwitch(self._get_cfg("volume_hud_enabled", True))
        sw_vol.clicked.connect(lambda: self._set_cfg("volume_hud_enabled", sw_vol.isChecked()))
        lay.addWidget(self._card_row("Volume HUD", "Tampilkan bar level suara di notch saat volume diubah.", sw_vol))

        lay.addStretch()
        return p

    def _build_page_wellness(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._section_header("Wellness & Timer", "Target hidrasi harian dan interval istirahat mata 20-20-20."))

        wt_ctrl = self._seg_buttons([(1500, "1.5 L"), (2000, "2.0 L"), (2500, "2.5 L")], "water_target_ml", 2000)
        lay.addWidget(self._card_row("Target Minum Harian", "Target hidrasi yang ditampilkan pada tab Water.", wt_ctrl))

        eye_ctrl = self._seg_buttons([(20, "20m"), (30, "30m"), (45, "45m"), (0, "Mati")], "eye_break_minutes", 20)
        lay.addWidget(self._card_row("20-20-20 Eye Care", "Pengingat berkala untuk mengistirahatkan mata dari layar.", eye_ctrl))

        lay.addStretch()
        return p

    def _build_page_system(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._section_header("System & Power", "Muat ulang atau hentikan layanan FAL Notch."))

        btn_restart = QPushButton("Muat Ulang FAL")
        btn_restart.setFixedHeight(30)
        btn_restart.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_restart.setStyleSheet("background: #15223D; color: #F8FAFC; border: 1px solid #243963; border-radius: 6px; padding: 0 14px; font-size: 12px; font-weight: 700;")
        btn_restart.clicked.connect(lambda: self.island._restart_fal() if self.island else None)
        lay.addWidget(self._card_row("Restart FAL", "Segarkan seluruh tampilan dan layanan latar belakang.", btn_restart))

        btn_quit = QPushButton("Tutup FAL")
        btn_quit.setFixedHeight(30)
        btn_quit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_quit.setStyleSheet("background: rgba(222, 55, 48, 0.15); color: #DE3730; border: 1px solid rgba(222, 55, 48, 0.35); border-radius: 6px; padding: 0 14px; font-size: 12px; font-weight: 700;")
        btn_quit.clicked.connect(lambda: (self.island.close(), QApplication.quit()) if self.island else QApplication.quit())
        lay.addWidget(self._card_row("Matikan FAL", "Keluar sepenuhnya dari aplikasi FAL Dynamic Island.", btn_quit))

        lay.addStretch()
        return p
