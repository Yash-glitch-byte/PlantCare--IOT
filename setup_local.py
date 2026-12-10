"""One-command local PlantCare setup. Run from a terminal, not Arduino IDE."""
import getpass
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from urllib.parse import quote, urlsplit, parse_qsl, urlencode, urlunsplit
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
VENV = BACKEND / ".venv"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
LOCAL = ROOT / ".env.local.json"

def main():
    print("PlantCare IoT — local setup with Supabase", flush=True)
    if not PY.exists():
        print("Creating Python environment...", flush=True)
        subprocess.check_call([sys.executable, "-m", "venv", str(VENV)])
    print("Installing/checking dependencies...", flush=True)
    subprocess.check_call([str(PY), "-m", "pip", "install", "-r", str(BACKEND / "requirements.txt")])
    if LOCAL.exists():
        saved = json.loads(LOCAL.read_text(encoding="utf-8"))
    else:
        saved = {"device": secrets.token_urlsafe(32), "dashboard": secrets.token_urlsafe(32)}
    template = saved.get("template")
    if not template:
        template = input("Paste the Session pooler URI with [YOUR-DATABASE-PASSWORD] still in it: ").strip()
    placeholder = "[YOUR-DATABASE-PASSWORD]"
    if template.count(placeholder) != 1 or not template.startswith("postgresql://"):
        raise SystemExit("Use the original PostgreSQL URI template with the password placeholder.")
    password = getpass.getpass("Supabase database password (typing is hidden): ")
    if not password:
        raise SystemExit("Password cannot be empty.")
    url = template.replace(placeholder, quote(password, safe=""))
    parts = urlsplit(url)
    if not parts.hostname or not parts.hostname.endswith(".pooler.supabase.com") or parts.port != 5432:
        raise SystemExit("Use the Supabase Session pooler URI on port 5432.")
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["sslmode"] = "require"
    url = urlunsplit(parts._replace(query=urlencode(query)))
    saved["template"] = template
    # Only tokens and the password-free URI template are saved. Database password is never written.
    LOCAL.write_text(json.dumps(saved, indent=2), encoding="utf-8")
    if os.name != "nt":
        LOCAL.chmod(0o600)
    env = dict(os.environ, DATABASE_URL=url, DEVICE_TOKEN=saved["device"], DASHBOARD_TOKEN=saved["dashboard"])
    print("Checking Supabase connection and creating tables...", flush=True)
    check = subprocess.run([str(PY), "-c", "import app; print('Database initialization successful')"], cwd=BACKEND, env=env)
    if check.returncode:
        raise SystemExit("Database setup failed. Check password, network, and pooler URI. Do not share secrets in screenshots.")
    address = "http://127.0.0.1:8000"
    print("\nDashboard token (keep private): " + saved["dashboard"], flush=True)
    print("Device token is stored in the ignored local config file; do not publish it.", flush=True)
    print("Opening dashboard at " + address + ". Keep this terminal running; Ctrl+C stops the server.", flush=True)
    process = subprocess.Popen([str(PY), "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "8000"], cwd=BACKEND, env=env)
    try:
        for _ in range(40):
            if process.poll() is not None:
                raise SystemExit("Backend exited. Check terminal output.")
            try:
                req = urllib.request.Request(address + "/api/dashboard", headers={"X-Dashboard-Token": saved["dashboard"]})
                with urllib.request.urlopen(req, timeout=1) as response:
                    if response.status == 200:
                        webbrowser.open(address)
                        break
            except OSError:
                time.sleep(0.5)
        else:
            print("Open the dashboard URL manually when the server starts.", flush=True)
        process.wait()
    except KeyboardInterrupt:
        pass
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()

if __name__ == "__main__":
    main()
