import sys
import os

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

from PyQt6.QtWidgets import QApplication, QSystemTrayIcon, QMenu
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor, QFont
from PyQt6.QtCore import Qt

from island_ui import FALIslandWindow

def create_tray_pixmap():
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(11, 12, 16))
    painter.setPen(QColor(0, 229, 255))
    painter.drawRoundedRect(2, 6, 28, 20, 10, 10)
    painter.setPen(QColor(255, 255, 255))
    font = QFont("Arial", 8, QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "FAL")
    painter.end()
    return pixmap

def main():
    # Set high DPI awareness
    os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
    app = QApplication(sys.argv)
    app.setApplicationName("FAL - Fun Assistant Land")
    app.setQuitOnLastWindowClosed(False)

    window = FALIslandWindow()
    window.show()

    # System Tray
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

    print("[FAL] Fun Assistant Land started successfully.")
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
