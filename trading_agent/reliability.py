"""Betrouwbaarheid van paper-trades.

Historie blijft altijd staan. Trades die op oude koersdata of tijdens een
gesloten markt zijn geopend of afgehandeld, krijgen de markering
"onbetrouwbaar". De statistieken tonen zowel alles als alles zonder deze
trades.
"""
from datetime import datetime, timezone
from . import sessions as sess_mod

LATE_EXPIRY_MINUTES = 30

# Trades van vóór de markt- en data-poorten (ronde 1, 25-12-2026). Ze blijven
# in de historie staan, maar tellen niet mee in de statistieken zonder
# onbetrouwbaar.
LEGACY_UNRELIABLE = {
    "GBPJPY-1798161920": "geopend op Eerste Kerstdag met oude koersdata (laatste data 24-12 21:55 UTC)",
    "EURUSD-1798146880": "entryprijs uit oude 1H-candle (20:00-21:00 UTC), niet de live prijs",
    "GBPUSD-1798146880": "entryprijs uit oude 1H-candle (20:00-21:00 UTC), niet de live prijs",
}


def _dt(value):
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def reasons_for(sig):
    """Lijst met redenen waarom dit signaal onbetrouwbaar is (leeg = betrouwbaar)."""
    reasons = []
    sid = sig.get("id")
    if sid in LEGACY_UNRELIABLE:
        reasons.append(LEGACY_UNRELIABLE[sid])

    kind = sig.get("kind") or "forex"
    if kind != "crypto":
        for field, label in (("opened_at", "geopend"), ("closed_at", "afgesloten")):
            val = sig.get(field)
            if not val:
                continue
            try:
                dt = _dt(val)
            except (TypeError, ValueError):
                continue
            sess = sess_mod.session_info(dt, kind)
            if not sess["market_open"]:
                reason = sess.get("closed_reason") or "gesloten"
                reasons.append(f"{label} terwijl de markt dicht was ({reason})")

    if sig.get("status") == "EXPIRED" and sig.get("closed_at") and sig.get("expires_at"):
        try:
            late = (_dt(sig["closed_at"]) - _dt(sig["expires_at"])).total_seconds() / 60.0
        except (TypeError, ValueError):
            late = 0.0
        if late > LATE_EXPIRY_MINUTES:
            reasons.append(f"verlopen, maar pas {int(round(late))} min later afgesloten (scan gemist)")

    if not reasons and sig.get("unreliable") is True:
        reasons.append(sig.get("unreliable_reason") or "als onbetrouwbaar gemarkeerd")

    unique = []
    for r in reasons:
        if r and r not in unique:
            unique.append(r)
    return unique


def is_unreliable(sig):
    """Geeft (bool, reden-tekst)."""
    reasons = reasons_for(sig)
    return bool(reasons), "; ".join(reasons)


def annotate(state):
    """Markeer onbetrouwbare signalen in de state. Verwijdert niets."""
    for sig in (state or {}).get("signals", []):
        bad, why = is_unreliable(sig)
        if bad:
            sig["unreliable"] = True
            sig["unreliable_reason"] = why
    return state
