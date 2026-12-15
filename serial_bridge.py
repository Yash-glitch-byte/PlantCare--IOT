"""USB telemetry bridge to Render (also supports --local legacy backend).
Close Arduino Serial Monitor first. Run python serial_bridge.py COM14.
Uses existing private setup_wifi.py credentials without printing them.
"""
import json
import math
import os
import ssl
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent
PY = ROOT / "backend" / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
LOCAL = "--local" in sys.argv[1:]
BASE = "http://127.0.0.1:8000" if LOCAL else "https://plantcare-iot.onrender.com"
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None
OPENER = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
COMPACT = re.compile(r"^Soil Raw:\s*(\d+)\s*\|\s*Relative moisture:\s*[^|]+\|\s*Temp:\s*(\S+)\s+C\s*\|\s*Pressure:\s*(\S+)\s+hPa\s*\|\s*Light:\s*(\S+)\s+lux\s*\|")
PORT = next((arg for arg in sys.argv[1:] if not arg.startswith("--")), "COM14")
SPECIMEN = "jade-1"
PATTERNS = {
    "soil_raw": re.compile(r"^Soil Raw:\s*(\d+)\s*$", re.I),
    "temperature": re.compile(r"^Temperature:\s*(\S+)\s+C\s*$", re.I),
    "pressure": re.compile(r"^Pressure:\s*(\S+)\s+hPa\s*$", re.I),
    "lux": re.compile(r"^Light:\s*(\S+)\s+lux\s*$", re.I),
}

def parse(lines):
    """Yield a fresh complete measurement group; do not reuse old readings."""
    group = {}
    for line in lines:
        match = COMPACT.match(line.strip())
        if match:
            group = {}
            sample = {"soil_raw": int(match[1])}
            for name, value in zip(("temperature", "pressure", "lux"), match.groups()[1:]):
                try:
                    number = float(value)
                    sample[name] = number if math.isfinite(number) else None
                except ValueError:
                    sample[name] = None
            yield sample
            continue
        for name, pattern in PATTERNS.items():
            match = pattern.fullmatch(line.strip())
            if not match:
                continue
            if name == "soil_raw":
                group = {name: int(match[1])}
            elif "soil_raw" in group:
                try:
                    value = float(match[1])
                except ValueError:
                    value = None
                group[name] = value if value is not None and math.isfinite(value) else None
            if len(group) == len(PATTERNS):
                yield group
                group = {}
            break

def api(path, token, body=None):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body, allow_nan=False).encode() if body is not None else None,
        headers={"X-Device-Token": token, "Content-Type": "application/json"},
    )
    with OPENER.open(req, timeout=100 if not LOCAL else 8) as response:
        return json.load(response)

def config_command(cfg):
    values = [cfg[k] for k in ("dry", "wet", "low", "high", "revision")]
    d,w,l,h,r = values
    if not all(type(x) is int for x in values) or not (0 <= w < d <= 4095 and 0 <= l < h <= 100 and r >= 1):
        raise ValueError("Invalid configuration")
    return ("PCFG " + " ".join(map(str, values + [int(bool(cfg["calibrated"]))])) + "\n").encode("ascii")

def main():
    if not PY.exists():
        raise SystemExit("Run setup_local.py first.")
    if Path(sys.executable).resolve() != PY.resolve():
        subprocess.check_call([str(PY), str(Path(__file__).resolve()), PORT] + (["--local"] if LOCAL else []))
        return
    try:
        import serial
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyserial>=3.5,<4"])
        import serial
    try:
        if LOCAL:
            token = json.loads((ROOT / ".env.local.json").read_text(encoding="utf-8"))["device"]
        else:
            header = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "PlantCareWiFi" / "PlantCare" / "secrets.h"
            match = re.search(r'const char\* DEVICE_TOKEN\s*=\s*("(?:[^"\\]|\\.)*")\s*;', header.read_text(encoding="utf-8"))
            if not match:
                raise ValueError("Missing token")
            token = json.loads(match[1])
        if not isinstance(token, str) or len(token) < 24:
            raise ValueError("Invalid token")
    except (OSError, ValueError, KeyError):
        raise SystemExit("Private device credentials missing or invalid. Do not share secrets.h.")
    print("Checking " + ("local backend" if LOCAL else "Render cloud") + " configuration...", flush=True)
    try:
        cfg = api("/api/config", token)
    except (OSError, urllib.error.URLError):
        raise SystemExit("Backend unavailable or authentication failed. Check internet and device credentials.")
    if cfg["specimen"] != SPECIMEN or cfg["plant"] != "jade":
        raise SystemExit("Select the physical Jade specimen jade-1 before using this bridge.")
    print(f"Reading real ESP32 telemetry from {PORT} at 115200 baud. Ctrl+C stops the bridge.", flush=True)
    try:
        with serial.Serial(PORT, 115200, timeout=1) as port:
            port.reset_input_buffer()
            last = -float("inf")
            acknowledged = None
            def read_line():
                nonlocal acknowledged
                line = port.readline().decode("utf-8", errors="replace")
                if line.startswith("PCFG OK "):
                    acknowledged = line.strip()[8:]
                    print("OLED configuration acknowledged: " + acknowledged, flush=True)
                elif line.startswith("PlantCare basic calibration"):
                    acknowledged = None
                return line
            for sample in parse(iter(read_line, None)):
                if time.monotonic() - last < 10:
                    continue
                last = time.monotonic()
                try:
                    cfg = api("/api/config", token)
                    if cfg["specimen"] != SPECIMEN or cfg["plant"] != "jade":
                        print("Uploads paused: dashboard is not assigned to physical Jade jade-1.", flush=True)
                        continue
                    command = config_command(cfg)
                    if acknowledged != command.decode("ascii").strip()[5:]:
                        port.write(command)
                        port.flush()
                    api("/api/readings", token, dict(sample, specimen=SPECIMEN, revision=cfg["revision"]))
                    print("Uploaded real reading: " + json.dumps(sample), flush=True)
                except urllib.error.HTTPError as exc:
                    print(f"Backend returned HTTP {exc.code}; retrying with the next sample.", flush=True)
                except (OSError, ValueError) as exc:
                    print(f"Upload failed ({type(exc).__name__}); retrying with the next sample.", flush=True)
    except serial.SerialException:
        raise SystemExit(f"Cannot read {PORT}. Close Arduino Serial Monitor and verify the ESP32 is connected.")
    except KeyboardInterrupt:
        print("USB bridge stopped.")

if __name__ == "__main__":
    main()
