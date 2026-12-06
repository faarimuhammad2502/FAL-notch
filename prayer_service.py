import os
import json
import math
import time
import threading
import urllib.parse
import urllib.request
from datetime import datetime, date
from typing import Optional, Callable, Dict

CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prayer_cache.json")

def _system_utc_offset() -> float:
    try:
        off = datetime.now().astimezone().utcoffset()
        if off is not None:
            return round(off.total_seconds() / 3600.0, 2)
    except Exception:
        pass
    return 7.0

def calculate_prayer_times(lat: float, lon: float, tz: float = 7.0, target_date: Optional[date] = None) -> Dict[str, str]:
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
        self.timezone = _system_utc_offset()
        self.manual_mode = False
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
                    self.timezone = float(data.get("tz", self.timezone))
                    self.manual_mode = bool(data.get("manual_mode", False))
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
                    "tz": self.timezone,
                    "manual_mode": self.manual_mode,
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

    @staticmethod
    def _parse_ipapi_offset(raw_off) -> float:
        try:
            s = str(raw_off or "").strip()
            if len(s) >= 5 and s[0] in ("+", "-"):
                sign = 1 if s[0] == "+" else -1
                hh = int(s[1:3])
                mm = int(s[3:5])
                return round(sign * (hh + mm / 60.0), 2)
        except Exception:
            pass
        return _system_utc_offset()

    def set_manual_location(self, city_query: str):
        """Atur lokasi sholat secara manual berdasarkan nama kota di seluruh dunia."""
        q = (city_query or "").strip()
        if not q:
            return False, "Nama kota tidak boleh kosong."
        try:
            geo_url = (
                "https://geocoding-api.open-meteo.com/v1/search?"
                + urllib.parse.urlencode({"name": q, "count": 1, "language": "en", "format": "json"})
            )
            req = urllib.request.Request(geo_url, headers={"User-Agent": "FAL-Notch/2.1"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                geo = json.loads(resp.read().decode("utf-8"))
            results = geo.get("results") or []
            if not results:
                return False, f"Kota '{q}' tidak ditemukan."
            top = results[0]
            lat = float(top["latitude"])
            lon = float(top["longitude"])
            name = top.get("name", q)
            country = top.get("country", "")
            label = f"{name}, {country}" if country else name

            # Resolve exact UTC offset (including DST) without external tzdata
            tz_off = _system_utc_offset()
            try:
                tz_url = (
                    "https://api.open-meteo.com/v1/forecast?"
                    + urllib.parse.urlencode({"latitude": lat, "longitude": lon, "timezone": "auto"})
                )
                req_tz = urllib.request.Request(tz_url, headers={"User-Agent": "FAL-Notch/2.1"})
                with urllib.request.urlopen(req_tz, timeout=5) as r_tz:
                    tz_data = json.loads(r_tz.read().decode("utf-8"))
                if "utc_offset_seconds" in tz_data:
                    tz_off = round(float(tz_data["utc_offset_seconds"]) / 3600.0, 2)
            except Exception:
                pass

            self.city = label
            self.latitude = lat
            self.longitude = lon
            self.timezone = tz_off
            self.manual_mode = True
            self.alerted_today.clear()
            self._save_cache()
            self._recalculate()
            return True, f"Lokasi diatur ke {label} (UTC{tz_off:+g})"
        except Exception as exc:
            return False, f"Gagal mencari kota: {exc}"

    def update_location_network(self, force: bool = False):
        """Deteksi lokasi otomatis via IP (mendukung seluruh zona waktu dunia)."""
        if self.manual_mode and not force:
            return False
        if force:
            self.manual_mode = False

        endpoints = [
            (
                "https://ipwho.is/",
                lambda d: (
                    f"{d.get('city')}, {d.get('country')}" if d.get("city") and d.get("country") else (d.get("city") or d.get("region")),
                    float(d.get("latitude")),
                    float(d.get("longitude")),
                    round(float((d.get("timezone") or {}).get("offset", _system_utc_offset() * 3600)) / 3600.0, 2),
                ),
            ),
            (
                "https://ipapi.co/json/",
                lambda d: (
                    f"{d.get('city')}, {d.get('country_name')}" if d.get("city") and d.get("country_name") else (d.get("city") or d.get("region")),
                    float(d.get("latitude")),
                    float(d.get("longitude")),
                    self._parse_ipapi_offset(d.get("utc_offset")),
                ),
            ),
            (
                "http://ip-api.com/json/?fields=status,city,country,lat,lon,offset",
                lambda d: (
                    f"{d.get('city')}, {d.get('country')}" if d.get("city") and d.get("country") else d.get("city"),
                    float(d.get("lat")),
                    float(d.get("lon")),
                    round(float(d.get("offset", _system_utc_offset() * 3600)) / 3600.0, 2),
                ),
            ),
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
                        self.manual_mode = False
                        self._save_cache()
                        self._recalculate()
                        print(f"[Prayer Service] Lokasi diperbarui: {self.city} ({self.latitude:.4f}, {self.longitude:.4f}, UTC{self.timezone:+g})")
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
                
                # Cek apakah waktu sholat telah tiba. Bandingkan datetime, bukan
                # string menit, supaya alert tetap muncul setelah laptop sleep dan
                # tidak terlewat saat polling bergeser sedikit.
                for prayer_name, p_time in self.schedule.items():
                    key = f"{now_date_str}_{prayer_name}"
                    if key in self.alerted_today or not p_time:
                        continue
                    try:
                        hh, mm = [int(x) for x in p_time.split(":")]
                        scheduled = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
                        late_by = (now - scheduled).total_seconds()
                    except Exception:
                        continue
                    if 0 <= late_by <= 90:
                        self.alerted_today.add(key)
                        if self.on_prayer_alert:
                            self.on_prayer_alert(prayer_name, self.city, p_time)
                
                # Periksa perpindahan lokasi setiap 30 menit
                if time.time() - last_loc_check > 1800:
                    last_loc_check = time.time()
                    threading.Thread(target=self.update_location_network, daemon=True).start()
                    
            except Exception:
                pass
            
            time.sleep(15) # Polling halus setiap 15 detik

    def trigger_test(self, prayer_name: Optional[str] = None):
        """Fire the same alert path as a real prayer time (used by Settings)."""
        name = prayer_name or self.get_next_prayer()[0]
        if self.on_prayer_alert:
            self.on_prayer_alert(name, self.city, datetime.now().strftime("%H:%M"))

    def stop(self):
        self.running = False
