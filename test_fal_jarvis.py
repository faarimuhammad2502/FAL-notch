import time
import sys
import os

# Add fal-island path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fal_bridge import FALClient

def test_events():
    client = FALClient()
    print("1. Mengirim notifikasi selamat datang dari JARVIS...")
    client.notify("J.A.R.V.I.S.", "Welcome back, Sir Faari. FAL Notch integrated.", duration_sec=3.0)
    time.sleep(3.5)

    print("2. Simulasi JARVIS Listening (Mendengarkan)...")
    client.set_jarvis_state("LISTENING", "Listening for command...")
    time.sleep(3)

    print("3. Simulasi JARVIS Processing (Memproses)...")
    client.set_jarvis_state("PROCESSING", "Analyzing Code Telemetry...")
    time.sleep(3)

    print("4. Simulasi JARVIS Responding (Berbicara)...")
    client.set_jarvis_state("SPEAKING", "All systems nominal, Sir Faari.")
    time.sleep(3)

    print("5. Mengembalikan status JARVIS ke STANDBY...")
    client.set_jarvis_state("STANDBY")
    time.sleep(1)

    print("6. Simulasi indikator Volume macOS...")
    client.show_volume(75)
    time.sleep(2.5)

    print("7. Simulasi indikator Audio Muted...")
    client.show_mute(True)
    time.sleep(2.5)

    print("8. Simulasi indikator Brightness macOS...")
    client.show_brightness(85)
    time.sleep(2.5)

    print("Semua tes event JARVIS selesai diverifikasi ke FAL!")

if __name__ == "__main__":
    test_events()
