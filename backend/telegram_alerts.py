"""Telegram alert policy. Basic calibration is an experimental index."""
import json
import os
import re
import urllib.request
import ssl
import logging

LOG = logging.getLogger("plantcare.telegram")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT = os.getenv("TELEGRAM_CHAT_ID", "").strip()
ENABLED = bool(re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", TOKEN) and re.fullmatch(r"-?[0-9]+", CHAT))
COOLDOWN = 1800
REPEAT = 21600

def alert_condition(cfg, reading):
    if any(reading.get(k) is None for k in ("temperature", "pressure", "lux")):
        return "Sensor unavailable"
    if reading["temperature"] > 35:
        return "High temperature"
    if reading["temperature"] < 10:
        return "Low temperature"
    if reading["moisture"] < cfg.low:
        return "Low relative moisture"
    if reading["moisture"] > cfg.high:
        return "High relative moisture"
    # Darkness can be normal at night; do not send nighttime alarms.
    return None

def advance_alert(old, key, condition, now):
    """Two fresh, consecutive observations; persistent rate limiting."""
    old = dict(old or {})
    if old.get("key") != key or now - old.get("seen", 0) > 60:
        old.update(key=key, candidate=None, count=0)
    if now <= old.get("seen", 0):
        return old, False
    count = old.get("count", 0) + 1 if old.get("candidate") == condition else 1
    old.update(candidate=condition, count=min(count, 2), seen=now)
    due = (condition is not None and count >= 2
           and now - old.get("attempt", 0) >= COOLDOWN
           and (old.get("sent_key") != key or old.get("sent_condition") != condition
                or now - old.get("attempt", 0) >= REPEAT))
    if due:
        old.update(attempt=now, sent_key=key, sent_condition=condition)
    return old, due

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def send_message(text):
    if not ENABLED:
        return False
    try:
        payload = json.dumps({"chat_id": CHAT, "text": text}).encode("utf-8")
        request = urllib.request.Request(
            "https://api.telegram.org/bot" + TOKEN + "/sendMessage",
            data=payload, headers={"Content-Type": "application/json"})
        opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
        with opener.open(request, timeout=8) as response:
            ok = json.loads(response.read(65536)).get("ok") is True
        if not ok:
            LOG.warning("Telegram rejected a message")
        return ok
    except Exception:
        # Do not log request URLs, response bodies or credentials.
        LOG.warning("Telegram delivery failed")
        return False

def alert_text(cfg, reading, condition):
    return ("PlantCare — " + cfg.specimen + "\n" + condition
            + "\nRelative moisture index: " + str(reading["moisture"]) + "%"
            + "\nTemperature: " + str(reading["temperature"]) + " C"
            + "\nCheck the plant and sensor before taking action. Experimental thresholds; not a watering prescription."
            + "\nhttps://plantcare-iot.onrender.com/")
