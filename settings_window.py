import os
import sys
import winreg
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QFrame, QStackedWidget, QScrollArea, QComboBox
)
from PyQt6.QtCore import Qt, QPoint
from PyQt6.QtGui import QPainter, QPainterPath, QColor, QPen, QFont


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
            p.setPen(QPen(QColor(25, 10, 10, 210), 1.3))
            cx, cy = 6.5, 6.5
            if self.symbol == "×":
                p.drawLine(4, 4, 9, 9)
                p.drawLine(9, 4, 4, 9)
            elif self.symbol == "−":
                p.drawLine(3, 6, 10, 6)
            elif self.symbol == "+":
                p.drawLine(6, 3, 6, 10)
                p.drawLine(3, 6, 10, 6)


class MatteToggleSwitch(QPushButton):
    """Minimalist Matte Toggle Switch (#22C55E active, #242730 inactive)."""
    def __init__(self, checked: bool = True, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(38, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = QColor("#22C55E") if self.isChecked() else QColor("#1A1C20")
        border = QColor("#22C55E") if self.isChecked() else QColor("#2E323D")
        p.setPen(QPen(border, 1.0))
        p.setBrush(bg)
        p.drawRoundedRect(1, 1, 36, 18, 9, 9)

        knob_x = 20 if self.isChecked() else 3
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#0B0C0E") if self.isChecked() else QColor("#8B919E"))
        p.drawEllipse(knob_x, 3, 14, 14)


class FALSettingsWindow(QWidget):
    """Standalone macOS-style Settings Window (820x560) for FAL."""
    def __init__(self, island_window=None):
        super().__init__(None)
        self.island = island_window
        self.drag_pos = None

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.resize(820, 560)
        self._center_on_screen()
        self._init_ui()

    def _center_on_screen(self):
        from PyQt6.QtWidgets import QApplication
        screen = QApplication.primaryScreen().geometry()
        self.move((screen.width() - self.width()) // 2, (screen.height() - self.height()) // 2)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(0.5, 0.5, self.width() - 1, self.height() - 1, 14, 14)
        p.setPen(QPen(QColor("#242730"), 1.2))
        p.setBrush(QColor("#0B0C0E"))
        p.drawPath(path)

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(1, 1, 1, 1)
        root.setSpacing(0)

        # 1. CUSTOM FRAMELESS macOS TITLEBAR
        titlebar = QFrame(self)
        titlebar.setFixedHeight(38)
        titlebar.setStyleSheet("""
            QFrame {
                background: #0F1014;
                border-top-left-radius: 14px;
                border-top-right-radius: 14px;
                border-bottom: 1px solid #242730;
            }
        """)
        tb_lay = QHBoxLayout(titlebar)
        tb_lay.setContentsMargins(14, 0, 14, 0)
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
        tb_lay.addSpacing(10)

        lbl_win_title = QLabel("FAL Settings", titlebar)
        lbl_win_title.setStyleSheet("color: #8B919E; font-size: 12px; font-weight: 600; background: transparent; border: none;")
        tb_lay.addWidget(lbl_win_title)
        tb_lay.addStretch()

        # Make titlebar draggable
        titlebar.mousePressEvent = self._tb_mouse_press
        titlebar.mouseMoveEvent = self._tb_mouse_move
        root.addWidget(titlebar)

        # 2. MAIN SPLIT BODY (Sidebar 210px + Content Area)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # --- LEFT SIDEBAR ---
        sidebar = QFrame(self)
        sidebar.setFixedWidth(210)
        sidebar.setStyleSheet("""
            QFrame {
                background: #0F1014;
                border-bottom-left-radius: 14px;
                border-right: 1px solid #242730;
            }
        """)
        sb_lay = QVBoxLayout(sidebar)
        sb_lay.setContentsMargins(14, 14, 14, 14)
        sb_lay.setSpacing(8)

        # Branding header
        brand_row = QHBoxLayout()
        brand_row.setSpacing(8)
        badge = QLabel("FAL", sidebar)
        badge.setFixedSize(28, 28)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet("""
            background: #14161A;
            color: #22C55E;
            border: 1px solid #242730;
            border-radius: 8px;
            font-size: 10px;
            font-weight: 800;
        """)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        lbl_b1 = QLabel("FAL Island", sidebar)
        lbl_b1.setStyleSheet("color: #F4F5F7; font-size: 13px; font-weight: 700; border: none;")
        lbl_b2 = QLabel("Version 2.1.0", sidebar)
        lbl_b2.setStyleSheet("color: #8B919E; font-size: 10px; border: none;")
        brand_text.addWidget(lbl_b1)
        brand_text.addWidget(lbl_b2)
        brand_row.addWidget(badge)
        brand_row.addLayout(brand_text)
        brand_row.addStretch()
        sb_lay.addLayout(brand_row)

        # Search input
        self.search_box = QLineEdit(sidebar)
        self.search_box.setPlaceholderText("Search settings...")
        self.search_box.setFixedHeight(30)
        self.search_box.setStyleSheet("""
            QLineEdit {
                background: #14161A;
                color: #F4F5F7;
                border: 1px solid #242730;
                border-radius: 6px;
                padding: 0 10px;
                font-size: 11px;
            }
            QLineEdit:focus {
                border: 1px solid #22C55E;
            }
        """)
        self.search_box.textChanged.connect(self._filter_nav)
        sb_lay.addWidget(self.search_box)

        # Sidebar Nav Categories
        self.nav_buttons = []
        nav_groups = [
            ("BASICS", [("General", 0), ("About", 1)]),
            ("ISLAND", [("Dōjutsu & HUD", 2), ("Behavior", 3)]),
            ("FEATURES", [("Sholat & Solar Arc", 4), ("System & Power", 5)]),
        ]

        for group_name, items in nav_groups:
            lbl_g = QLabel(group_name, sidebar)
            lbl_g.setStyleSheet("color: #64748B; font-size: 9.5px; font-weight: 700; letter-spacing: 0.6px; margin-top: 6px; border: none;")
            sb_lay.addWidget(lbl_g)
            for label, idx in items:
                btn = QPushButton(label, sidebar)
                btn.setFixedHeight(30)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda checked=False, i=idx: self._switch_page(i))
                sb_lay.addWidget(btn)
                self.nav_buttons.append((btn, label, idx))

        sb_lay.addStretch()
        body.addWidget(sidebar)

        # --- RIGHT CONTENT STACK ---
        content_wrap = QWidget(self)
        content_wrap.setStyleSheet("background: transparent;")
        cw_lay = QVBoxLayout(content_wrap)
        cw_lay.setContentsMargins(24, 20, 24, 20)
        cw_lay.setSpacing(12)

        self.stack = QStackedWidget(content_wrap)
        self.stack.addWidget(self._build_page_general())
        self.stack.addWidget(self._build_page_about())
        self.stack.addWidget(self._build_page_dojutsu())
        self.stack.addWidget(self._build_page_behavior())
        self.stack.addWidget(self._build_page_sholat())
        self.stack.addWidget(self._build_page_system())

        cw_lay.addWidget(self.stack)
        body.addWidget(content_wrap, 1)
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
                        background: #14161A;
                        color: #22C55E;
                        border: 1px solid #242730;
                        border-radius: 6px;
                        text-align: left;
                        padding: 0 10px;
                        font-size: 12px;
                        font-weight: 600;
                    }
                """)
            else:
                btn.setStyleSheet("""
                    QPushButton {
                        background: transparent;
                        color: #8B919E;
                        border: none;
                        border-radius: 6px;
                        text-align: left;
                        padding: 0 10px;
                        font-size: 12px;
                        font-weight: 500;
                    }
                    QPushButton:hover {
                        background: #14161A;
                        color: #F4F5F7;
                    }
                """)

    def _section_header(self, title: str, subtitle: str) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 0, 0, 6)
        l.setSpacing(2)
        t = QLabel(title, w)
        t.setStyleSheet("color: #F4F5F7; font-size: 18px; font-weight: 700;")
        s = QLabel(subtitle, w)
        s.setStyleSheet("color: #8B919E; font-size: 11.5px;")
        l.addWidget(t)
        l.addWidget(s)
        return w

    def _card_row(self, title: str, desc: str, control: QWidget) -> QFrame:
        card = QFrame()
        card.setStyleSheet("""
            QFrame {
                background: #14161A;
                border: 1px solid #242730;
                border-radius: 8px;
            }
        """)
        lay = QHBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(12)

        txt = QVBoxLayout()
        txt.setSpacing(2)
        lt = QLabel(title, card)
        lt.setStyleSheet("color: #F4F5F7; font-size: 12.5px; font-weight: 600; border: none;")
        ld = QLabel(desc, card)
        ld.setStyleSheet("color: #8B919E; font-size: 10.5px; border: none;")
        txt.addWidget(lt)
        txt.addWidget(ld)

        lay.addLayout(txt, 1)
        lay.addWidget(control)
        return card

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
        lay.addWidget(self._section_header("General", "Startup Windows, audio feedback, dan tampilan dasar FAL."))

        # Windows Startup
        sw_startup = MatteToggleSwitch(self._is_startup_enabled())
        sw_startup.clicked.connect(lambda: self._toggle_startup(sw_startup.isChecked()))
        lay.addWidget(self._card_row("Start with Windows", "Otomatis jalankan FAL saat Windows 11 menyala.", sw_startup))

        # Audio Haptic SFX
        sw_sfx = MatteToggleSwitch(self._get_cfg("sfx_enabled", True))
        def on_sfx():
            val = sw_sfx.isChecked()
            self._set_cfg("sfx_enabled", val)
            if self.island:
                from island_ui import HapticSoundService
                HapticSoundService.get_instance().enabled = val
        sw_sfx.clicked.connect(on_sfx)
        lay.addWidget(self._card_row("Audio Haptic SFX", "Efek suara mekanik lembut saat klik tab & notifikasi.", sw_sfx))

        # Fullscreen Autohide
        sw_fs = MatteToggleSwitch(self._get_cfg("fullscreen_autohide", True))
        sw_fs.clicked.connect(lambda: self._set_cfg("fullscreen_autohide", sw_fs.isChecked()))
        lay.addWidget(self._card_row("Fullscreen Autohide", "Sembunyikan notch otomatis saat menonton video atau bermain game.", sw_fs))

        lay.addStretch()
        return p

    def _build_page_about(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._section_header("About FAL", "Fun Assistant Land — Dynamic Island utility untuk Windows 11."))

        btn_ver = QPushButton("Version 2.1.0")
        btn_ver.setFixedHeight(28)
        btn_ver.setStyleSheet("background: #0B0C0E; color: #22C55E; border: 1px solid #242730; border-radius: 6px; padding: 0 12px; font-size: 11px; font-weight: 600;")
        lay.addWidget(self._card_row("FAL Dynamic Island", "Didesain khusus untuk ekosistem SYSTEM JF (Faari & EV).", btn_ver))
        lay.addStretch()
        return p

    def _build_page_dojutsu(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._section_header("Animasi & HUD", "Pilih animasi notch (Sharingan & Rinnegan atau Maskot Cyber-Kitsune) serta banner HUD."))

        # Mode Animasi Notch: [ Sharingan & Rinnegan | Maskot Kitsune | Mati ]
        mode_wrap = QWidget()
        mode_lay = QHBoxLayout(mode_wrap)
        mode_lay.setContentsMargins(0, 0, 0, 0)
        mode_lay.setSpacing(6)
        mode_opts = [("dojutsu", "Sharingan & Rinnegan"), ("kitsune", "Maskot Kitsune"), ("off", "Mati")]
        mode_btns = {}

        def refresh_mode_btns():
            cur_m = self._get_cfg("idle_anim_mode", "dojutsu")
            for k, b in mode_btns.items():
                if k == cur_m:
                    b.setStyleSheet("background: #22C55E; color: #0B0C0E; border: none; border-radius: 5px; padding: 4px 10px; font-size: 11px; font-weight: 700;")
                else:
                    b.setStyleSheet("background: #0B0C0E; color: #8B919E; border: 1px solid #242730; border-radius: 5px; padding: 4px 10px; font-size: 11px;")

        for m_key, m_lbl in mode_opts:
            mb = QPushButton(m_lbl)
            mb.setCursor(Qt.CursorShape.PointingHandCursor)
            def make_mode_fn(mk):
                def fn():
                    self._set_cfg("idle_anim_mode", mk)
                    refresh_mode_btns()
                    if self.island:
                        if mk == "off":
                            self.island._sleep_eyes()
                        else:
                            self.island.trigger_eye_awakening(25, force_mode=mk)
                return fn
            mb.clicked.connect(make_mode_fn(m_key))
            mode_btns[m_key] = mb
            mode_lay.addWidget(mb)
        refresh_mode_btns()
        lay.addWidget(self._card_row("Mode Animasi Notch", "Pilih karakter animasi yang tampil di notch saat mode diam.", mode_wrap))

        # Eye Cycle + Tes
        ctrl_wrap = QWidget()
        ctrl_lay = QHBoxLayout(ctrl_wrap)
        ctrl_lay.setContentsMargins(0, 0, 0, 0)
        ctrl_lay.setSpacing(6)

        opts = [(15, "15m"), (30, "30m"), (45, "45m"), (0, "Mati")]
        btns = {}
        def refresh_eye_btns():
            cur = self._get_cfg("eye_cycle_minutes", 45)
            for v, b in btns.items():
                if v == cur:
                    b.setStyleSheet("background: #22C55E; color: #0B0C0E; border: none; border-radius: 5px; padding: 4px 10px; font-size: 11px; font-weight: 700;")
                else:
                    b.setStyleSheet("background: #0B0C0E; color: #8B919E; border: 1px solid #242730; border-radius: 5px; padding: 4px 10px; font-size: 11px;")

        for val, lbl in opts:
            b = QPushButton(lbl)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            def make_fn(v):
                def fn():
                    self._set_cfg("eye_cycle_minutes", v)
                    if self.island:
                        self.island.eye_cycle_interval = v * 60 if v > 0 else 999999
                        self.island.eye_cycle_seconds = 0
                    refresh_eye_btns()
                return fn
            b.clicked.connect(make_fn(val))
            btns[val] = b
            ctrl_lay.addWidget(b)
        refresh_eye_btns()

        btn_tes = QPushButton("Tes Mata")
        btn_tes.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_tes.setStyleSheet("background: #1A1C20; color: #F4F5F7; border: 1px solid #242730; border-radius: 5px; padding: 4px 10px; font-size: 11px; font-weight: 600;")
        btn_tes.clicked.connect(lambda: (self.island.trigger_eye_awakening(25), self.island._morph_to("IDLE")) if self.island else None)
        ctrl_lay.addWidget(btn_tes)

        lay.addWidget(self._card_row("Siklus Mata Dōjutsu", "Interval kemunculan animasi Sharingan & Rinnegan di notch.", ctrl_wrap))

        sw_caps = MatteToggleSwitch(self._get_cfg("caps_hud_enabled", True))
        sw_caps.clicked.connect(lambda: self._set_cfg("caps_hud_enabled", sw_caps.isChecked()))
        lay.addWidget(self._card_row("Caps Lock HUD", "Tampilkan banner singkat saat tombol Caps Lock ditekan.", sw_caps))

        sw_vol = MatteToggleSwitch(self._get_cfg("volume_hud_enabled", True))
        sw_vol.clicked.connect(lambda: self._set_cfg("volume_hud_enabled", sw_vol.isChecked()))
        lay.addWidget(self._card_row("Volume HUD", "Tampilkan level volume di notch saat tombol volume diubah.", sw_vol))

        lay.addStretch()
        return p

    def _build_page_behavior(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._section_header("Behavior", "Perilaku notch saat disentuh kursor dan mode clipboard."))
        lbl = QLabel("Notch otomatis terbuka saat kursor menyentuh area atas layar dan kembali ke mode ringkas saat kursor menjauh.")
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color: #8B919E; font-size: 12px; background: #14161A; border: 1px solid #242730; border-radius: 8px; padding: 14px;")
        lay.addWidget(lbl)
        lay.addStretch()
        return p

    def _build_page_sholat(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._section_header("Sholat & Solar Arc", "Pengingat adzan dan animasi lintasan matahari terbit hingga terbenam."))

        sw_prayer = MatteToggleSwitch(self._get_cfg("prayer_alert_enabled", True))
        sw_prayer.clicked.connect(lambda: self._set_cfg("prayer_alert_enabled", sw_prayer.isChecked()))
        lay.addWidget(self._card_row("Notifikasi Waktu Sholat", "Munculkan banner pengingat saat masuk waktu sholat.", sw_prayer))

        btn_ref = QPushButton("Refresh Lokasi")
        btn_ref.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ref.setStyleSheet("background: #1A1C20; color: #22C55E; border: 1px solid #242730; border-radius: 6px; padding: 5px 12px; font-size: 11px; font-weight: 600;")
        btn_ref.clicked.connect(lambda: self.island._manual_refresh_location() if self.island else None)
        lay.addWidget(self._card_row("Sinkronisasi Lokasi", "Perbarui koordinat kota & jadwal sholat terbaru.", btn_ref))

        lay.addStretch()
        return p

    def _build_page_system(self) -> QWidget:
        p = QWidget()
        lay = QVBoxLayout(p)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._section_header("System & Power", "Muat ulang atau hentikan layanan FAL Dynamic Island."))

        btn_restart = QPushButton("Muat Ulang FAL")
        btn_restart.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_restart.setStyleSheet("background: #1A1C20; color: #F4F5F7; border: 1px solid #242730; border-radius: 6px; padding: 5px 14px; font-size: 11px; font-weight: 600;")
        btn_restart.clicked.connect(lambda: self.island._restart_fal() if self.island else None)
        lay.addWidget(self._card_row("Restart FAL", "Segarkan seluruh tampilan dan layanan latar belakang.", btn_restart))

        btn_quit = QPushButton("Tutup FAL")
        btn_quit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_quit.setStyleSheet("background: rgba(222, 55, 48, 0.15); color: #DE3730; border: 1px solid rgba(222, 55, 48, 0.35); border-radius: 6px; padding: 5px 14px; font-size: 11px; font-weight: 600;")
        from PyQt6.QtWidgets import QApplication
        btn_quit.clicked.connect(lambda: (self.island.close(), QApplication.quit()) if self.island else QApplication.quit())
        lay.addWidget(self._card_row("Matikan FAL", "Keluar sepenuhnya dari aplikasi FAL Dynamic Island.", btn_quit))

        lay.addStretch()
        return p
