"""Poorten voor handelen: markt open, koersdata vers, en de nieuwste koers.

Eén plek die bepaalt of een instrument nu bijgewerkt of gehandeld mag worden.
Als de markt dicht is (weekend, feestdag, vroege sluiting) of de koersdata te
oud is, dan volgen er geen trade-updates en geen nieuwe signalen.
"""
from datetime import datetime
from . import sessions as sess_mod

PRICE_KEYS = ("5m", "15m", "30m", "1h", "1d")
INTRADAY_KEYS = ("5m", "15m", "30m", "1h")
DEFAULT_MAX_AGE_MINUTES = 90


def _parse_t(t):
    if isinstance(t, datetime):
        return t
    return datetime.fromisoformat(str(t).replace("Z", "+00:00"))


def latest_bar(raw):
    """Nieuwste candle over alle timeframes. Geeft (sleutel, candle, tijd) of None."""
    best = None
    for key in reversed(PRICE_KEYS):  # 1d eerst, dan korter; bij gelijke tijd wint de kortere
        bars = (raw or {}).get(key) or []
        if not bars:
            continue
        b = bars[-1]
        try:
            t = _parse_t(b["t"])
        except (KeyError, TypeError, ValueError):
            continue
        if best is None or t > best[2]:
            best = (key, b, t)
    return best


def price_info(raw):
    """(prijs, tijdstip, timeframe) van de nieuwste koers."""
    best = latest_bar(raw)
    if best is None:
        return 0.0, None, None
    return float(best[1]["c"]), best[2], best[0]


def latest_price(raw):
    """Laatste prijs uit de nieuwste candle (niet automatisch de 1H-close)."""
    return price_info(raw)[0]


def data_age_minutes(raw, now):
    """Leeftijd in minuten van de nieuwste intraday-candle (5M/15M/30M/1H)."""
    best = None
    for key in INTRADAY_KEYS:
        bars = (raw or {}).get(key) or []
        if not bars:
            continue
        try:
            t = _parse_t(bars[-1]["t"])
        except (KeyError, TypeError, ValueError):
            continue
        if best is None or t > best[1]:
            best = (key, t)
    if best is None:
        return None, None
    return (now - best[1]).total_seconds() / 60.0, best[0]


def max_age_minutes(cfg):
    val = ((cfg or {}).get("data") or {}).get("max_age_minutes", DEFAULT_MAX_AGE_MINUTES)
    try:
        return float(val)
    except (TypeError, ValueError):
        return float(DEFAULT_MAX_AGE_MINUTES)


def market_allowed(inst, now, cfg=None):
    """Mag dit instrument nu gehandeld/beheerd worden? (markt dicht = nee)"""
    sess = sess_mod.session_info(now, inst.get("kind", "forex"))
    if not sess["market_open"]:
        reason = "markt gesloten" + (f" ({sess['closed_reason']})" if sess.get("closed_reason") else "")
        return False, reason, sess
    return True, "", sess


def trading_allowed(inst, raw, now, cfg):
    """Poort voor trade-updates en nieuwe signalen: markt open én data vers.

    Geeft (bool, reden, info). info bevat de leeftijd van de data, het tijdstip
    en de timeframe van de nieuwste koers, en de sessiegegevens.
    """
    ok, reason, sess = market_allowed(inst, now, cfg)
    price, price_t, price_tf = price_info(raw)
    age, age_tf = data_age_minutes(raw, now)
    info = {"age_min": age, "age_tf": age_tf, "price": price, "price_t": price_t,
            "price_tf": price_tf, "sess": sess}
    if not ok:
        return False, reason, info
    if age is None:
        return False, "geen intraday-koersdata", info
    lim = max_age_minutes(cfg)
    if age > lim:
        return False, f"koersdata te oud ({age:.0f} min, max {lim:g} min)", info
    if age < -5:
        return False, f"tijdstempel van koersdata ligt in de toekomst ({age:.0f} min)", info
    return True, "", info
