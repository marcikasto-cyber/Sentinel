"""Gedeelde, gecontroleerde marktdatafeed voor alle SENTINEL-agentrollen.

Alle agents krijgen dezelfde candles, indicatoren, zones, sessie en nieuwsstatus.
Zo rekent niemand met eigen of verouderde cijfers.
"""
from .. import gates
from .. import indicators as ind
from .. import sessions as sess_mod

TF_SECONDS = {"1D": 86400, "4H": 14400, "1H": 3600, "30M": 1800, "15M": 900, "5M": 300}
ZONE_TFS = ("1D", "4H", "1H", "15M")


def build(inst, raw, now):
    tf = {
        "1D": {"candles": ind.closed_candles(raw.get("1d") or [], 86400, now)},
        "1H": {"candles": ind.closed_candles(raw.get("1h") or [], 3600, now)},
        "4H": {"candles": ind.closed_candles(ind.resample(raw.get("1h") or [], 4), 14400, now)},
        "30M": {"candles": ind.closed_candles(raw.get("30m") or [], 1800, now)},
        "15M": {"candles": ind.closed_candles(raw.get("15m") or [], 900, now)},
        "5M": {"candles": ind.closed_candles(raw.get("5m") or [], 300, now)},
    }
    for v in tf.values():
        cs = v["candles"]
        v["atr"] = ind.atr(cs, 14)
        v["ema20"] = ind.ema(cs, 20)
        v["last_t"] = cs[-1]["t"] if cs else None

    # Nieuwste koers over alle timeframes (5M/15M/30M/1H/1D), niet alleen de 1H-close.
    price, price_t, price_tf = gates.price_info(raw)
    data_age_min, data_age_tf = gates.data_age_minutes(raw, now)

    prev_close = None
    for c in reversed(raw.get("1d") or []):
        if c["t"].date() < now.date():
            prev_close = c["c"]
            break
    change_pct = ((price - prev_close) / prev_close * 100.0) if prev_close else 0.0

    trends = {k: ind.swing_trend(tf[k]["candles"], 2) for k in ("1D", "4H", "1H", "30M")}

    zones = {}
    for k in ZONE_TFS:
        zc = inst["zones"].get(k)
        zones[k] = ind.build_zones(tf[k]["candles"], zc["tol_pct"], zc["max_width_pct"]) if zc else []

    sess = sess_mod.session_info(now, inst["kind"])

    return {
        "inst": inst,
        "now": now,
        "tf": tf,
        "price": price,
        "price_t": price_t,
        "price_tf": price_tf,
        "data_age_min": data_age_min,
        "data_age_tf": data_age_tf,
        "raw": raw,
        "change_pct": round(change_pct, 2),
        "trends": trends,
        "zones": zones,
        "sess": sess,
    }
