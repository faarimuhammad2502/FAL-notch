import sys
import os
import subprocess

FAL_DIR = os.path.dirname(os.path.abspath(__file__))
if FAL_DIR not in sys.path:
    sys.path.insert(0, FAL_DIR)
os.chdir(FAL_DIR)


def excepthook(exc_type, exc_val, exc_tb):
    import traceback
    try:
        with open(os.path.join(FAL_DIR, "fal_error.log"), "a", encoding="utf-8") as f:
            traceback.print_exception(exc_type, exc_val, exc_tb, file=f)
    except Exception:
        pass
    print("FAL Exception:", exc_val)


sys.excepthook = excepthook

ELECTRON_CANDIDATES = [
    os.path.join(os.path.dirname(FAL_DIR), "macos-finder", "node_modules", "electron", "dist", "electron.exe"),
    os.path.join(FAL_DIR, "node_modules", "electron", "dist", "electron.exe"),
]


def find_electron_exe():
    for p in ELECTRON_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


def launch_electron_ui():
    electron_exe = find_electron_exe()
    electron_app = os.path.join(FAL_DIR, "electron_ui")
    if not electron_exe or not os.path.exists(os.path.join(electron_app, "main.js")):
        return False

    # Launch Python backend daemon cleanly, then start Electron GPU UI
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    py_exe = pythonw if os.path.exists(pythonw) else sys.executable
    backend_script = os.path.join(FAL_DIR, "fal_backend.py")

    creation_flags = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW
    subprocess.Popen([py_exe, backend_script], cwd=FAL_DIR, creationflags=creation_flags)
    subprocess.Popen([electron_exe, electron_app], cwd=FAL_DIR, creationflags=creation_flags)
    print("[FAL] Launched GPU Electron Notch + Python Backend.")
    return True


def launch_pyqt_fallback():
    from PyQt6.QtWidgets import QApplication, QSystemTrayIcon, QMenu
    from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor, QFont
    from PyQt6.QtCore import Qt
    from island_ui import FALIslandWindow

    def create_tray_pixmap():
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QColor(5, 10, 20))
        painter.setPen(QColor(56, 189, 248))
        painter.drawRoundedRect(2, 6, 28, 20, 10, 10)
        painter.setPen(QColor(255, 255, 255))
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "FAL")
        painter.end()
        return pixmap

    os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
    app = QApplication(sys.argv)
    app.setApplicationName("FAL - Fun Assistant Land")
    app.setQuitOnLastWindowClosed(False)

    window = FALIslandWindow()
    window.show()

    tray_icon = QSystemTrayIcon(app)
    tray_icon.setIcon(QIcon(create_tray_pixmap()))
    tray_icon.setToolTip("FAL — Fun Assistant Land (Dynamic Island)")

    tray_menu = QMenu()
    act_toggle = tray_menu.addAction("Toggle Notch FAL")
    act_toggle.triggered.connect(lambda: window.setVisible(not window.isVisible()))
    tray_menu.addSeparator()
    act_quit = tray_menu.addAction("Keluar dari FAL")
    act_quit.triggered.connect(lambda: (window.close(), app.quit()))

    tray_icon.setContextMenu(tray_menu)
    tray_icon.show()
    print("[FAL] PyQt6 Fallback started successfully.")
    sys.exit(app.exec())


def main():
    if "--pyqt" not in sys.argv:
        if launch_electron_ui():
            return
    launch_pyqt_fallback()


if __name__ == "__main__":
    main()
