"""Prepare a separate, Wi-Fi-enabled PlantCare sketch on this Windows PC.

Python 3.13+; no additional Python dependencies. Never commit or share the
generated private secrets.h. The existing Arduino sketch is not overwritten.
"""
import getpass
import json
import os
from pathlib import Path
import socket
import ssl
import sys
import urllib.error
import urllib.request
import warnings

HOST = "plantcare-iot.onrender.com"
BASE = "https://" + HOST
ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "firmware" / "PlantCare" / "PlantCare.ino"
DEST = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "PlantCareWiFi" / "PlantCare"

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def private_input(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(prompt)

def c_string(value):
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError("Control characters are not allowed in credentials.")
    return json.dumps(value, ensure_ascii=False)

def main():
    if sys.version_info < (3, 13):
        raise RuntimeError("Use Python 3.13 or newer for verified TLS chain support.")
    if not sys.stdin.isatty():
        raise RuntimeError("Run this script directly in CMD, not through redirected input.")
    if not SOURCE.is_file():
        raise RuntimeError("Firmware source missing. Run git pull from the repository.")
    print("PlantCare Wi-Fi preparation. Your original sketch is not changed.")
    print("Use a 2.4 GHz Wi-Fi network or phone hotspot.")
    ssid = input("Wi-Fi network name (SSID): ")
    password = private_input("Wi-Fi password (hidden): ")
    token = private_input("Render DEVICE_TOKEN (hidden, not DASHBOARD_TOKEN): ").strip()
    if not ssid or not password or len(token) < 24:
        raise ValueError("Missing Wi-Fi credentials or invalid device token length.")
    for value in (ssid, password, token):
        c_string(value)
    print("Checking cloud authentication and TLS. Free hosting may need to wake up.")
    context = ssl.create_default_context()
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=context), NoRedirect()
    )
    req = urllib.request.Request(BASE + "/api/config", headers={"X-Device-Token": token})
    try:
        with opener.open(req, timeout=100) as response:
            config = json.loads(response.read(65536))
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise RuntimeError("Render rejected the device token. Copy DEVICE_TOKEN from Environment.") from None
        raise RuntimeError(f"Cloud returned HTTP {exc.code}. No local files changed.") from None
    if config.get("plant") != "jade" or config.get("specimen") != "jade-1":
        raise RuntimeError("Active cloud plant must match the physical Jade specimen (jade-1).")
    with socket.create_connection((HOST, 443), timeout=20) as sock:
        with context.wrap_socket(sock, server_hostname=HOST) as tls:
            chain = tls.get_verified_chain()
    if not chain or chain[-1] not in context.get_ca_certs(binary_form=True):
        raise RuntimeError("Could not identify a trusted certificate anchor. No files changed.")
    root_pem = ssl.DER_cert_to_PEM_cert(chain[-1])
    source = SOURCE.read_text(encoding="utf-8")
    marker = "#define CLOUD_ENABLED 0"
    if source.count(marker) != 1:
        raise RuntimeError("Unexpected firmware configuration. No files changed.")
    source = source.replace(marker, "#define CLOUD_ENABLED 1", 1)
    if DEST.exists():
        confirm = input("A previous Wi-Fi setup exists. Replace that generated copy? [y/N]: ")
        if confirm.lower() != "y":
            print("Cancelled; no files changed.")
            return
    header = (
        "#pragma once\n"
        "// Private local credentials: do not share or commit this file.\n"
        + "const char* WIFI_SSID=" + c_string(ssid) + ";\n"
        + "const char* WIFI_PASSWORD=" + c_string(password) + ";\n"
        + "const char* API_BASE=" + c_string(BASE) + ";\n"
        + "const char* DEVICE_TOKEN=" + c_string(token) + ";\n"
        + 'const char* SERVER_ROOT_CA=R"PEM(' + root_pem + ')PEM";\n'
    )
    DEST.mkdir(parents=True, exist_ok=True)
    (DEST / "secrets.h").write_text(header, encoding="utf-8")
    sketch = DEST / "PlantCare.ino"
    sketch.write_text(source, encoding="utf-8")
    print("SUCCESS: Cloud authentication checked. Wi-Fi sketch prepared.")
    print("Open this sketch in Arduino IDE:", sketch)
    print("Install ArduinoJson version 7 if needed. Keep the original sketch for rollback.")
    print("Do not share the secrets.h tab, and never upload it to GitHub.")
    if os.name == "nt":
        try:
            os.startfile(str(sketch))
        except OSError:
            pass

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nCancelled.")
        sys.exit(1)
    except (OSError, RuntimeError, ValueError, getpass.GetPassWarning) as exc:
        # Never print request headers, URLs containing credentials, or tracebacks.
        if isinstance(exc, OSError):
            print("Setup failed: network, TLS or local file access error. Check connectivity and try again.")
        else:
            print("Setup failed:", str(exc))
        sys.exit(1)
