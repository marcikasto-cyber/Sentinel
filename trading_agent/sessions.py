"""Sessies (Sydney, Tokio, Londen, New York) en killzones in UTC-tijd."""
from datetime import time
from zoneinfo import ZoneInfo

ZONES = {
    "Sydney": "Australia/Sydney",   # 07:00-16:00 lokaal
    "Tokio": "Asia/Tokyo",          # 09:00-18:00 lokaal
    "Londen": "Europe/London",      # 08:00-17:00 lokaal
    "New York": "America/New_York", # 08:00-17:00 lokaal
}


def _between(t, a, b):
    return a <= t < b


def session_info(now, kind="forex"):
    """Bepaalt welke sessies open zijn, of het weekend is en of we in een killzone zitten."""
    sydney = now.astimezone(ZoneInfo(ZONES["Sydney"]))
    tokyo = now.astimezone(ZoneInfo(ZONES["Tokio"]))
    london = now.astimezone(ZoneInfo(ZONES["Londen"]))
    ny = now.astimezone(ZoneInfo(ZONES["New York"]))

    active = []
    if _between(sydney.time(), time(7), time(16)):
        active.append("Sydney")
    if _between(tokyo.time(), time(9), time(18)):
        active.append("Tokio")
    if _between(london.time(), time(8), time(17)):
        active.append("Londen")
    if _between(ny.time(), time(8), time(17)):
        active.append("New York")

    # forex en goud: dicht van vrijdag 17:00 New York tot zondag 17:00 New York
    wd = ny.weekday()
    market_open = not (wd == 5 or (wd == 4 and ny.time() >= time(17)) or (wd == 6 and ny.time() < time(17)))
    weekend = not market_open

    killzone = None
    if market_open:
        if _between(london.time(), time(8), time(11)):
            killzone = "London open"
        elif _between(ny.time(), time(8, 30), time(11, 30)):
            killzone = "New York open"
        elif _between(tokyo.time(), time(9), time(11)):
            killzone = "Tokio open"

    if not market_open:
        active = []  # forex-sessies zijn dicht in het weekend

    london_ny = ("Londen" in active) or ("New York" in active)

    return {
        "active": active,
        "london_ny": london_ny,
        "killzone": killzone,
        "market_open": True if kind == "crypto" else market_open,
        "weekend": weekend,
        "sydney_time": sydney.strftime("%H:%M"),
        "tokyo_time": tokyo.strftime("%H:%M"),
        "london_time": london.strftime("%H:%M"),
        "ny_time": ny.strftime("%H:%M"),
    }


def session_allows(needed, sess, kind, now):
    """Mag dit handelstype nu? Geeft (bool, uitleg)."""
    if kind == "crypto" and sess["weekend"]:
        return True, "crypto handelt 24/7: ook in het weekend toegestaan"
    if needed == "london_ny":
        if sess.get("london_ny"):
            open_ln = [s for s in sess.get("active", []) if s in ("Londen", "New York")]
            return True, "actieve sessie: " + ", ".join(open_ln)
        return False, "buiten de sessies Londen en New York"
    if needed == "killzone":
        if sess["killzone"]:
            return True, sess["killzone"] + " actief"
        return False, ("buiten de killzones (London open 08:00-11:00, New York open 08:30-11:30, "
                       "Tokio open 09:00-11:00 lokaal)")
    return True, "altijd"
