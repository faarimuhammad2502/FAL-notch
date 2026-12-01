import os
import sys
import time

sys.stdout.reconfigure(encoding='utf-8')

# Set headless Qt
os.environ["QT_QPA_PLATFORM"] = "offscreen"

fal_dir = r"C:\Users\Faari\Documents\SYSTEM JF\FAL"
if fal_dir not in sys.path:
    sys.path.insert(0, fal_dir)

from PyQt6.QtWidgets import QApplication
from island_ui import FALIslandWindow

app = QApplication.instance()
if not app:
    app = QApplication(sys.argv)

print("=" * 60)
print("FAL COMPREHENSIVE INTEGRATION TEST SUITE (WITH JADWAL SHOLAT)")
print("=" * 60)

window = FALIslandWindow()
window.show()
print("[TEST 1] Window initialized successfully.")

# Test Page Navigation across all 5 pages
pages_expected = [
    (1, "FAL Utilities"),
    (2, "Drop Shelf"),
    (3, "J.A.R.V.I.S. Hub"),
    (4, "Jadwal Sholat"),
    (0, "Media Player"),
]

for exp_idx, exp_title in pages_expected:
    window._next_page()
    curr = window.pages_stack.currentIndex()
    title = window.lbl_page_title.text()
    assert curr == exp_idx, f"Expected page index {exp_idx}, got {curr}"
    assert title == exp_title, f"Expected title '{exp_title}', got '{title}'"
    print(f"[TEST 2] Navigated to Page {curr} ({title}) -> OK")

# Test Jadwal Sholat (Page 4) Integration
window.pages_stack.setCurrentIndex(4)
window._update_page_nav_labels(4)
window.crescent_widget.repaint()
app.processEvents()
print(f"[TEST 3] Active Page: {window.lbl_page_title.text()} (Index {window.pages_stack.currentIndex()})")
print(f"  Next prayer label: {window.lbl_prayer_next.text()}")

# Verify all 5 prayer labels exist and have time populated
for p_name in ["Subuh", "Dzuhur", "Ashar", "Maghrib", "Isya"]:
    lbl = window.prayer_labels[p_name]
    text = lbl.text()
    print(f"  Prayer '{p_name}': {text.replace(chr(10), ' ')}")
    assert ":" in text, f"Prayer {p_name} should contain valid time ':'"

print("[TEST 3] Jadwal Sholat HUD verified successfully -> OK")

# Test Focus Timer
window._set_timer_preset(5 * 60, "5m Break")
assert window.focus_running == True, "Focus timer should be running"
print(f"[TEST 4] Focus timer started: {window.btn_focus.text()} -> OK")
window._tick_focus()
print(f"[TEST 4.1] Focus timer ticked: {window.btn_focus.text()} -> OK")
window._reset_focus()
assert window.focus_running == False, "Focus timer should be stopped after reset"
print(f"[TEST 4.2] Focus timer reset: {window.btn_focus.text()} -> OK")

# Test Drop Shelf
dummy_file = r"C:\Users\Faari\Documents\SYSTEM JF\FAL\main.py"
window.dropped_files.append(dummy_file)
print(f"[TEST 5] Added dropped file: {len(window.dropped_files)} file(s) in shelf -> OK")
window._clear_shelf()
assert len(window.dropped_files) == 0, "Shelf should be cleared"
print(f"[TEST 5.1] Clear shelf executed: {len(window.dropped_files)} file(s) -> OK")

# Test Media Controls Fallback
window._media_play_pause()
window._media_next()
window._media_prev()
print("[TEST 6] Media playback controls executed without error -> OK")

# Test Diagnostic Scan Trigger
print("[TEST 7] Triggering _trigger_jarvis_scan...")
window._trigger_jarvis_scan()
print(f"  Current state: {window.jarvis_state} | Text: {window.lbl_jarvis_state.text()}")
assert window.jarvis_state == "PROCESSING", "State should be PROCESSING immediately"

# Wait for local scan thread to complete (sleep 1.6s)
time.sleep(1.6)
app.processEvents()

print(f"  After scan completion: {window.jarvis_state} | Text: {window.lbl_jarvis_state.text()}")
print(f"  Diagnostics Hint: {window.lbl_jarvis_hint.text()}")
assert "DIAGNOSTIK SELESAI" in window.lbl_jarvis_state.text(), "Scan should display completion"
assert "CPU:" in window.lbl_jarvis_hint.text(), "Hint should contain real hardware metrics"

# Test Auto-Restore to STANDBY
window._restore_jarvis_standby()
assert window.jarvis_state == "STANDBY", "State should return to STANDBY"
print("[TEST 7] Diagnostic Scan cycle fully verified and PASSED -> OK")

# Test Executive Briefing Trigger
print("[TEST 8] Triggering _trigger_jarvis_briefing...")
window._trigger_jarvis_briefing()
assert window.jarvis_state == "PROCESSING", "State should be PROCESSING"

time.sleep(1.6)
app.processEvents()

assert "BRIEFING SELESAI" in window.lbl_jarvis_state.text(), "Briefing should display completion"

window._restore_jarvis_standby()
assert window.jarvis_state == "STANDBY", "State should return to STANDBY"
print("[TEST 8] Executive Briefing cycle fully verified and PASSED -> OK")

# Test Toast Notification (WhatsApp/LINE multi-line)
window.show_toast_notification("WhatsApp", "Budi Santoso", "Halo Faari, besok jadwal kuliah jam 9 pagi ya di Lab.", "💬")
print(f"[TEST 9] Toast Notification sender: '{window.lbl_toast_sender.text()}' | body: '{window.lbl_toast_body.text()}' -> OK")

# Test Prayer Toast Notification
window.show_toast_notification("WAKTU SHOLAT TIBA", "Adzan Dzuhur", "Waktu Sholat Dzuhur telah tiba (11:36 WIB). Mari tunaikan ibadah, Sir Faari.", "🕌")
print(f"[TEST 10] Prayer Notification sender: '{window.lbl_toast_sender.text()}' | body: '{window.lbl_toast_body.text()}' -> OK")

# Test Battery Saver and Charger HUD
window.show_battery_saver_hud(True)
print(f"[TEST 11] Battery Saver HUD: '{window.banner_message}' -> OK")
window.show_charger_hud(True)
print(f"[TEST 12] Charger HUD: '{window.banner_message}' -> OK")

print("=" * 60)
print("ALL 12 FAL FEATURE TESTS PASSED 100% WITH ZERO ERRORS!")
print("=" * 60)

window.close()
