"""Telegram alert policy. Basic calibration is an experimental index."""
import json
import os
import re
import urllib.request
import ssl
import logging
from datetime import datetime, timezone, timedelta

LOG = logging.getLogger("plantcare.telegram")
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
CHAT = os.getenv("TELEGRAM_CHAT_ID", "").strip()
ENABLED = bool(re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", TOKEN) and re.fullmatch(r"-?[0-9]+", CHAT))
COOLDOWN = 1800
REPEAT = 21600
STATUS_INTERVAL = 10800  # three hours
LIGHT_INTERVAL = 3600   # one hour between repeated low-light notices
IST = timezone(timedelta(hours=5, minutes=30))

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
    if reading['lux'] < 100:
        return 'Low light now'
    return 'Plant is happy'

def advance_alert(old, key, condition, now):
    """Two fresh, consecutive observations; persistent rate limiting."""
    old = dict(old or {})
    if old.get("key") != key or now - old.get("seen", 0) > 60:
        old.update(key=key, candidate=None, count=0)
    if now <= old.get("seen", 0):
        return old, False
    count = old.get("count", 0) + 1 if old.get("candidate") == condition else 1
    old.update(candidate=condition, count=min(count, 2), seen=now)
    # Keep routine updates separate from actionable alerts: a happy report
    # must never consume the moisture/temperature alert cooldown.
    routine = condition in ("Plant is happy", "Low light now")
    if routine:
        interval = STATUS_INTERVAL if condition == "Plant is happy" else LIGHT_INTERVAL
        # Recovery or a new mood gets a report after confirmation; limit
        # rapid toggles to one routine message per five minutes.
        changed = old.get("routine_key") != key or old.get("routine_condition") != condition or old.get("reported_mood") != condition
        due = count >= 2 and (now - old.get("routine_attempt", 0) >= interval
                             or (changed and now - old.get("routine_attempt", 0) >= 300))
        if due:
            old.update(routine_attempt=now, routine_key=key, routine_condition=condition, reported_mood=condition)
    else:
        due = (condition is not None and count >= 2
               and now - old.get("attempt", 0) >= COOLDOWN
               and (old.get("sent_key") != key or old.get("sent_condition") != condition
                    or now - old.get("attempt", 0) >= REPEAT))
        if due:
            old.update(attempt=now, sent_key=key, sent_condition=condition, reported_mood=condition)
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
    mood = {"Plant is happy": "😊 Plant is happy", "Low light now": "😴 Low light now"}.get(condition, "⚠️ " + condition)
    if condition == "Plant is happy":
        advice = "All monitored readings are within configured limits. Routine update; not a direct measure of plant health."
    elif condition == "Low light now":
        advice = "Low light detected. Darkness at night is normal."
    else:
        advice = "Check the plant and sensor before taking action. Experimental thresholds; not a watering prescription."
    stamp = datetime.fromtimestamp(reading["timestamp"], IST).strftime("%d %b %Y, %I:%M %p IST")
    return ("🌱 PlantCare — " + cfg.specimen + "\n" + mood
            + "\nRelative moisture index: " + str(reading["moisture"]) + "%"
            + "\nTemperature: " + str(reading["temperature"]) + " C"
            + "\nLight: " + str(reading["lux"]) + " lux"
            + "\nPressure: " + str(reading["pressure"]) + " hPa"
            + "\n" + stamp + "\n" + advice
            + "\nhttps://plantcare-iot.onrender.com/")
