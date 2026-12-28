#!/usr/bin/env python3
"""Dayframe local server: serves index.html and proxies Open-Meteo.

Run:  python3 server.py        (then open http://<this-mac-ip>:8080/ on the tab)

Why: Android 5.1's old TLS stack cannot talk to Open-Meteo's modern
servers, so the tab's direct HTTPS calls fail while a laptop's succeed.
This server (on the Mac, modern TLS) fetches the API instead and hands
the JSON to the tab over plain HTTP on the home Wi-Fi. Responses are
cached for 10 minutes so the free API is not hammered.
"""
import json
import os
import time
import urllib.parse
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 8080
CACHE_TTL = 600  # seconds


def load_env(path):
    """Minimal .env reader (no dependencies): KEY=value lines."""
    env = {}
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                env[key.strip()] = val.strip().strip('"').strip("'")
    except OSError:
        pass
    return env


ENV = load_env(os.path.join(HERE, ".env"))
LAT = ENV.get("LAT", "0")
LON = ENV.get("LON", "0")
TZ = urllib.parse.quote(ENV.get("TZ", "UTC"), safe="")
TZ_RAW = ENV.get("TZ", "UTC")
for _name in ("LAT", "LON"):
    try:
        float(globals()[_name])
    except ValueError:
        globals()[_name] = "0"
WEATHER_URL = (
    "https://api.open-meteo.com/v1/forecast?latitude=" + LAT + "&longitude=" + LON +
    "&current=temperature_2m,relative_humidity_2m,apparent_temperature,is_day,precipitation,"
    "weather_code,cloud_cover,surface_pressure,wind_speed_10m,wind_direction_10m,wind_gusts_10m"
    "&hourly=temperature_2m,weather_code,precipitation_probability,visibility,dew_point_2m,"
    "uv_index,surface_pressure"
    "&daily=weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,uv_index_max,"
    "precipitation_probability_max,daylight_duration"
    "&temperature_unit=celsius&wind_speed_unit=kmh&timezone=" + TZ + "&forecast_days=6"
)
AIR_URL = (
    "https://air-quality-api.open-meteo.com/v1/air-quality?latitude=" + LAT +
    "&longitude=" + LON +
    "&current=us_aqi,pm2_5,pm10,ozone,nitrogen_dioxide&timezone=" + TZ + "&domains=auto"
)

_cache = {}


def fetch_json(key, url):
    now = time.time()
    hit = _cache.get(key)
    if hit and now - hit[0] < CACHE_TTL:
        return hit[1]
    req = urllib.request.Request(url, headers={"User-Agent": "dayframe/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        body = resp.read()
    json.loads(body)  # validate before caching
    _cache[key] = (now, body)
    return body


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=HERE, **kwargs)

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/config.js":
            # Hand the page its location at runtime so coordinates live
            # only in the local .env, never in the committed HTML.
            body = ("window.DF_LOCATION={lat:%s,lon:%s,tz:%s};"
                    % (LAT, LON, json.dumps(TZ_RAW))).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path in ("/api/weather", "/api/air"):
            key, url = ("wx", WEATHER_URL) if path == "/api/weather" else ("air", AIR_URL)
            try:
                body = fetch_json(key, url)
                self.send_response(200)
            except Exception as e:  # upstream down: tell the page, don't hang it
                body = json.dumps({"error": str(e)}).encode()
                self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print("Dayframe serving on http://0.0.0.0:%d/  (Ctrl+C to stop)" % PORT)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
