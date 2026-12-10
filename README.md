# PlantCare IoT
A standalone ESP32 smart plant care prototype with OLED expressions, real environmental telemetry, configurable plant profiles and persistent cloud-ready history. Separate from PlantCare-AI research repository.

## Status
Physical sensor response and OLED verified in today's earlier sketch; see `data/bench-observations.csv` and `data/calibration-observations.csv`. The current default moisture index uses measured air/water references (3258 / 1086 ADC), not soil-specific calibration. New bundled firmware and backend/dashboard are starter implementations, not verified on the physical ESP32 or deployed cloud. No credentials or private invoice/photos included.

## Structure
- `firmware/PlantCare/` — Arduino sketch, local mode by default, optional authenticated HTTPS cloud sync.
- `backend/` — FastAPI API, SQLAlchemy storage, browser dashboard. SQLite local; PostgreSQL (e.g. Supabase) for cloud.
- `docs/` — wiring, calibration, demonstration and roadmap.
- `data/` — actual screenshot observations (not automatically imported into live storage).

## Run the dashboard locally
Install Python 3.11+ and open a terminal in backend. Create a virtual environment and run `pip install -r requirements.txt`. Set separate long random tokens (at least 24 chars each) in the environment. On PowerShell:

```powershell
$env:DEVICE_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(32))"
$env:DASHBOARD_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(32))"
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```
Open http://127.0.0.1:8000 and enter your dashboard token from the same shell (`$env:DASHBOARD_TOKEN`). No fabricated readings are shown. Configure dry/wet endpoints, species and specimen ID. Keep tokens private.

## Deploy cloud
Create a PostgreSQL database (Supabase is one option), and deploy the backend on a Python HTTPS host. Set `DATABASE_URL` to a valid PostgreSQL connection string with TLS (use provider's compatible connection endpoint), plus separate DEVICE_TOKEN and DASHBOARD_TOKEN as hosting secrets. Start with `uvicorn app:app --host 0.0.0.0 --port $PORT` (adapt PORT to host). Use one worker for this single-device MVP. Database tables are initialized automatically. Do not expose PostgreSQL credentials to browser or ESP32. On the ESP32 copy `secrets.example.h` to ignored `secrets.h`, configure Wi-Fi, HTTPS backend, device token and trusted root CA; enable CLOUD_ENABLED and install ArduinoJson v7. Compile and upload. Do not use insecure TLS bypass. The cloud config is fetched every 10 seconds, followed by real telemetry. Local sampling continues between network calls; blocking HTTP may delay screen updates. Latest values are overwritten, history stored every 5 minutes or on status/revision changes. New specimen IDs preserve historical identity. No offline buffering yet.

## Dashboard features
Responsive dashboard with latest measurements, separate moisture/temperature/light/pressure charts, browser-session live readings (up to 720), stored history (latest 288 records), time filters, CSV export, 5 species profiles, editable calibration and thresholds, watering log, stale indicator, and sign-out. Browser-session readings are not additional permanent database records. Starter shared-token authentication for one device/user; replace with account/device-scoped auth before multi-user deployment. Config changes require network connectivity and do not survive ESP32 reboot offline. Pressure is informational. No exact watering amount or date prediction yet.

## Roadmap
- [x] Earlier hardware bench test and observed variation
- [x] Record provisional air/water reference measurements (3258 / 1086 ADC)
- [ ] Validate soil-specific calibration and verify new sketch
- [x] Verify local FastAPI / Supabase ingestion via USB bridge (see data/cloud-dashboard-validation.csv)
- [x] Commit redesigned dashboard; browser verification pending
- [ ] Deploy HTTPS backend and verify direct ESP32 Wi-Fi ingestion
- [ ] Test profile switching, watering log and reconnection
- [ ] Add server-side extended history queries, day/night light integration, secure multi-user auth and Telegram alerts
- [ ] Validate species-specific recommendations and drying-rate prediction; no unverified AI claims

See `docs/hardware-and-testing.md` for wiring and demo steps.
