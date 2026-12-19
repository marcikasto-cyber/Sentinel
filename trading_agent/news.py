"""Economische kalender (ForexFactory, gratis JSON) en nieuwsblokkade."""
import json
import os
import time
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(ROOT, "data_cache")
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def load_calendar(cfg, ttl=600):
    """Geeft (events, bron) terug. events = lijst met titel, valuta, tijd, impact."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    cache_path = os.path.join(CACHE_DIR, "calendar_raw.json")
    events = []
    ok = False
    if os.path.exists(cache_path) and time.time() - os.path.getmtime(cache_path) < ttl:
        try:
            with open(cache_path) as fh:
                raw = json.load(fh)
            ok = True
        except Exception:
            raw = []
    if not ok:
        raw = []
        for url in cfg["news"]["urls"]:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=20) as resp:
                    part = json.loads(resp.read().decode("utf-8"))
                if isinstance(part, list):
                    raw.extend(part)
                    ok = True
            except Exception:
                continue
        if ok:
            with open(cache_path, "w") as fh:
                json.dump(raw, fh)
    for e in raw:
        try:
            t = datetime.fromisoformat(e["date"]).astimezone(timezone.utc)
        except Exception:
            continue
        events.append({"title": e.get("title", ""), "currency": e.get("country", ""),
                       "impact": e.get("impact", ""), "time": t,
                       "forecast": e.get("forecast", ""), "previous": e.get("previous", "")})
    events.sort(key=lambda x: x["time"])
    src = "ForexFactory-kalender" if ok else "niet beschikbaar"
    return events, src


def relevant_events(events, currencies):
    out = []
    for e in events:
        if (e["impact"] or "").lower() != "high":
            continue
        if e["currency"] in currencies:
            out.append(e)
    return out


def news_status(events, currencies, now, blackout_min, strict=True, source=""):
    """Blokkade rond hoog-impact nieuws + het eerstvolgende event."""
    rel = relevant_events(events, currencies)
    blocked = None
    nxt = None
    win = timedelta(minutes=blackout_min)
    for e in rel:
        if e["time"] - win <= now <= e["time"] + win:
            blocked = e
        if e["time"] > now and nxt is None:
            nxt = e
    if not rel and not source:
        return {"available": False, "blocked": strict, "blocked_by": None, "next": None,
                "until": None, "minutes_to_next": None}
    return {
        "available": True,
        "blocked": blocked is not None,
        "blocked_by": blocked,
        "next": nxt,
        "minutes_to_next": round((nxt["time"] - now).total_seconds() / 60) if nxt else None,
        "minutes_since": round((now - blocked["time"]).total_seconds() / 60) if blocked else None,
    }
