"""Sessies (Sydney, Tokio, Londen, New York) en killzones in UTC-tijd.

Forex, goud en indices zijn dicht in het weekend, op Nieuwjaar en Eerste
Kerstdag, en sluiten vroeg op kerstavond (24 december) en oudejaarsavond
(31 december) vanaf 17:00 New York. Crypto handelt 24/7.
"""
from datetime import date, time, timedelta
from zoneinfo import ZoneInfo

ZONES = {
    "Sydney": "Australia/Sydney",   # 07:00-16:00 lokaal
    "Tokio": "Asia/Tokyo",          # 09:00-18:00 lokaal
    "Londen": "Europe/London",      # 08:00-17:00 lokaal
    "New York": "America/New_York", # 08:00-17:00 lokaal
}

EARLY_CLOSE_DATES = ((12, 24), (12, 31))
EARLY_CLOSE_TIME = time(17, 0)
WEEK_CLOSE_TIME = time(17, 0)


def _between(t, a, b):
    return a <= t < b


def holiday_name(d):
    """Naam van de feestdag op datum d (New York), of None.

    Nieuwjaar (1 januari) en Eerste Kerstdag (25 december). Valt zo'n dag in
    het weekend, dan geldt de vrijdag ervoor of de maandag erna als feestdag.
    """
    for year in (d.year, d.year + 1):
        nyd = date(year, 1, 1)
        if nyd.weekday() == 5:        # zaterdag -> vrijdag 31 december ervoor
            observed = nyd - timedelta(days=1)
        elif nyd.weekday() == 6:      # zondag -> maandag 2 januari
            observed = nyd + timedelta(days=1)
        else:
            observed = nyd
        if d in (nyd, observed):
            return "Nieuwjaar"
    xmas = date(d.year, 12, 25)
    if xmas.weekday() == 5:           # zaterdag -> vrijdag 24 december
        observed = xmas - timedelta(days=1)
    elif xmas.weekday() == 6:         # zondag -> maandag 26 december
        observed = xmas + timedelta(days=1)
    else:
        observed = xmas
    if d in (xmas, observed):
        return "Eerste Kerstdag"
    return None


def _closed_reason_forex(ny):
    """Waarom de forexmarkt dicht is op tijdstip `ny` (New York), of None."""
    wd = ny.weekday()
    if wd == 5 or (wd == 4 and ny.time() >= WEEK_CLOSE_TIME) or (wd == 6 and ny.time() < WEEK_CLOSE_TIME):
        return "weekend"
    hol = holiday_name(ny.date())
    if hol:
        return "feestdag: " + hol
    if (ny.month, ny.day) in EARLY_CLOSE_DATES and ny.time() >= EARLY_CLOSE_TIME:
        return "vroege sluiting (17:00 New York)"
    return None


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

    # forex en goud: dicht in het weekend, op feestdagen en na vroege sluiting
    closed_reason = _closed_reason_forex(ny)
    forex_open = closed_reason is None
    weekend = closed_reason == "weekend"

    market_open = True if kind == "crypto" else forex_open

    killzone = None
    if market_open:
        if _between(london.time(), time(8), time(11)):
            killzone = "London open"
        elif _between(ny.time(), time(8, 30), time(11, 30)):
            killzone = "New York open"
        elif _between(tokyo.time(), time(9), time(11)):
            killzone = "Tokio open"

    if not market_open:
        active = []  # forex-sessies zijn dicht in het weekend of op feestdagen

    london_ny = ("Londen" in active) or ("New York" in active)

    return {
        "active": active,
        "london_ny": london_ny,
        "killzone": killzone,
        "market_open": market_open,
        "weekend": weekend,
        "closed_reason": None if kind == "crypto" else closed_reason,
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
