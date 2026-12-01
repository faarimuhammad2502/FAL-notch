import os
import json
import math
import time
import threading
import urllib.request
from datetime import datetime, date
from typing import Optional, Callable, Dict

CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prayer_cache.json")

def calculate_prayer_times(lat: float, lon: float, tz: int = 7, target_date: Optional[date] = None) -> Dict[str, str]:
    """Menghitung waktu sholat presisi standar Kemenag RI secara matematis & offline."""
    if target_date is None:
        target_date = date.today()
    
    N = target_date.timetuple().tm_yday
    B = 2 * math.pi * (N - 81) / 365
    eot = 9.87 * math.sin(2 * B) - 7.53 * math.cos(B) - 1.5 * math.sin(B)
    decl = 23.45 * math.sin(math.radians((360 / 365) * (N - 81)))
    
    noon = 12 + (tz * 15 - lon) / 15 - (eot / 60)
    
    def fmt(h):
        h = h % 24
        ih = int(h)
        im = int(round((h - ih) * 60))
        if im >= 60:
            ih += 1
            im = 0
        return f"{ih:02d}:{im:02d}"
    
    rad_lat = math.radians(lat)
    rad_decl = math.radians(decl)
    
    # Subuh (Kemenag: 20 derajat)
    cos_fajr = (math.sin(math.radians(-20)) - math.sin(rad_lat) * math.sin(rad_decl)) / (math.cos(rad_lat) * math.cos(rad_decl))
    fajr_dur = math.degrees(math.acos(max(-1, min(1, cos_fajr)))) / 15
    fajr = noon - fajr_dur + (2 / 60) # +2 menit ihtiyat Kemenag
    
    # Maghrib (0.833 derajat solar depression)
    cos_maghrib = (math.sin(math.radians(-0.833)) - math.sin(rad_lat) * math.sin(rad_decl)) / (math.cos(rad_lat) * math.cos(rad_decl))
    maghrib_dur = math.degrees(math.acos(max(-1, min(1, cos_maghrib)))) / 15
    maghrib = noon + maghrib_dur + (2 / 60)
    
    # Ashar (bayangan = panjang benda + bayangan saat dzuhur)
    asr_alt = math.degrees(math.atan(1 / (1 + math.tan(math.radians(abs(lat - decl))))))
    cos_asr = (math.sin(math.radians(asr_alt)) - math.sin(rad_lat) * math.sin(rad_decl)) / (math.cos(rad_lat) * math.cos(rad_decl))
    asr_dur = math.degrees(math.acos(max(-1, min(1, cos_asr)))) / 15
    asr = noon + asr_dur + (2 / 60)
    
    # Isya (Kemenag: 18 derajat)
    cos_isha = (math.sin(math.radians(-18)) - math.sin(rad_lat) * math.sin(rad_decl)) / (math.cos(rad_lat) * math.cos(rad_decl))
    isha_dur = math.degrees(math.acos(max(-1, min(1, cos_isha)))) / 15
    isha = noon + isha_dur + (2 / 60)
    
    dhuhr = noon + (2 / 60) # +2 menit ihtiyat
    
    return {
        "Subuh": fmt(fajr),
        "Dzuhur": fmt(dhuhr),
        "Ashar": fmt(asr),
        "Maghrib": fmt(maghrib),
        "Isya": fmt(isha)
    }

class PrayerScheduleManager:
    """Manajer jadwal sholat otomatis berdasarkan lokasi real-time IP."""
    def __init__(self, on_prayer_alert: Optional[Callable[[str, str], None]] = None):
        self.on_prayer_alert = on_prayer_alert
        self.city = "Indonesia"
        self.latitude = -6.2349  # Default Bekasi / Jabodetabek
        self.longitude = 106.9896
        self.timezone = 7
        self.schedule = {}
        self.running = False
        self.thread = None
        self.alerted_today = set()
        self.last_date_str = ""
        self._load_cache()

    def _load_cache(self):
        if os.path.exists(CACHE_FILE):
            try:
                with open(CACHE_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.city = data.get("city", self.city)
                    self.latitude = float(data.get("lat", self.latitude))
                    self.longitude = float(data.get("lon", self.longitude))
                    self.timezone = int(data.get("tz", self.timezone))
            except Exception:
                pass
        self._recalculate()

    def _save_cache(self):
        try:
            with open(CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump({
                    "city": self.city,
                    "lat": self.latitude,
                    "lon": self.longitude,
                    "tz": self.timezone
                }, f, indent=2)
        except Exception:
            pass

    def _recalculate(self):
        self.schedule = calculate_prayer_times(self.latitude, self.longitude, self.timezone)

    def get_next_prayer(self):
        now_hm = datetime.now().strftime("%H:%M")
        for name in ["Subuh", "Dzuhur", "Ashar", "Maghrib", "Isya"]:
            t = self.schedule.get(name, "")
            if t and t > now_hm:
                return name, t
        return "Subuh", self.schedule.get("Subuh", "--:--")

    def update_location_network(self):
        """Deteksi lokasi otomatis via IP (berubah otomatis saat berpindah tempat/koneksi)."""
        endpoints = [
            ("https://ipapi.co/json/", lambda d: (d.get("city") or d.get("region"), float(d.get("latitude")), float(d.get("longitude")), 7)),
            ("http://ip-api.com/json/", lambda d: (d.get("city"), float(d.get("lat")), float(d.get("lon")), 7))
        ]
        
        for url, parser in endpoints:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    data = json.loads(resp.read().decode())
                    city, lat, lon, tz = parser(data)
                    if city and lat and lon:
                        self.city = city
                        self.latitude = lat
                        self.longitude = lon
                        self.timezone = tz
                        self._save_cache()
                        self._recalculate()
                        print(f"[Prayer Service] Lokasi diperbarui: {self.city} ({self.latitude:.4f}, {self.longitude:.4f})")
                        return True
            except Exception:
                continue
        return False

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()

    def _run_loop(self):
        # Update lokasi pertama kali di background thread
        self.update_location_network()
        
        last_loc_check = time.time()
        
        while self.running:
            try:
                now = datetime.now()
                now_date_str = now.strftime("%Y-%m-%d")
                now_time_str = now.strftime("%H:%M")
                
                # Reset alerted set setiap hari baru
                if now_date_str != self.last_date_str:
                    self.alerted_today.clear()
                    self.last_date_str = now_date_str
                    self._recalculate()
                
                # Cek apakah waktu sholat telah tiba
                for prayer_name, p_time in self.schedule.items():
                    key = f"{now_date_str}_{prayer_name}"
                    if now_time_str == p_time and key not in self.alerted_today:
                        self.alerted_today.add(key)
                        if self.on_prayer_alert:
                            self.on_prayer_alert(prayer_name, self.city)
                
                # Periksa perpindahan lokasi setiap 30 menit
                if time.time() - last_loc_check > 1800:
                    last_loc_check = time.time()
                    threading.Thread(target=self.update_location_network, daemon=True).start()
                    
            except Exception:
                pass
            
            time.sleep(15) # Polling halus setiap 15 detik

    def stop(self):
        self.running = False
