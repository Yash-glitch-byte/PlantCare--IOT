"""Temporary USB telemetry bridge for the tested multiline Arduino sketch.

Keep the local backend running. Close Arduino Serial Monitor before use.
Run from any directory: python serial_bridge.py [COM14]
No credentials are sent anywhere except the local authenticated backend.
This bridge does not change OLED thresholds or firmware configuration.
"""
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent
PY = ROOT / "backend" / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
BASE = "http://127.0.0.1:8000"
PORT = sys.argv[1] if len(sys.argv) > 1 else "COM14"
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
    with urllib.request.urlopen(req, timeout=8) as response:
        return json.load(response)

def main():
    if not PY.exists():
        raise SystemExit("Run setup_local.py first.")
    if Path(sys.executable).resolve() != PY.resolve():
        subprocess.check_call([str(PY), str(Path(__file__).resolve()), PORT])
        return
    try:
        import serial
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyserial>=3.5,<4"])
        import serial
    token = json.loads((ROOT / ".env.local.json").read_text(encoding="utf-8"))["device"]
    try:
        cfg = api("/api/config", token)
    except (OSError, urllib.error.URLError):
        raise SystemExit("Cannot connect to local backend. Keep setup_local.py running.")
    if cfg["specimen"] != SPECIMEN or cfg["plant"] != "jade":
        raise SystemExit("Select the physical Jade specimen jade-1 before using this bridge.")
    print(f"Reading real ESP32 telemetry from {PORT} at 115200 baud. Ctrl+C stops the bridge.", flush=True)
    try:
        with serial.Serial(PORT, 115200, timeout=1) as port:
            port.reset_input_buffer()
            last = -float("inf")
            for sample in parse(iter(lambda: port.readline().decode("utf-8", errors="replace"), None)):
                if time.monotonic() - last < 10:
                    continue
                last = time.monotonic()
                try:
                    cfg = api("/api/config", token)
                    if cfg["specimen"] != SPECIMEN or cfg["plant"] != "jade":
                        print("Uploads paused: dashboard is not assigned to physical Jade jade-1.", flush=True)
                        continue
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
