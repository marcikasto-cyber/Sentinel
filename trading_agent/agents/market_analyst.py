"""Agent 1 - Marktanalist: trend, structuur en marktregime op D1/H4/H1/30M/M15/M5."""
from .. import indicators as ind

NAME = "Marktanalist"
ROLE = "Trend, structuur, regime (D1/H4/H1/30M/M15/M5)"

DIR_TXT = {"up": "stijgend", "down": "dalend"}


def _dir_txt(d):
    return DIR_TXT.get(d, "onduidelijk")


def analyze(ctx):
    tf = ctx["tf"]
    trends = ctx["trends"]
    price = ctx["price"]

    dirs = {k: trends[k][0] for k in ("1D", "4H", "1H", "30M")}
    dirs["30M"] = ind.swing_trend(tf["30M"]["candles"], 2)[0] if len(tf["30M"]["candles"]) >= 12 else None
    dirs["15M"] = ind.swing_trend(tf["15M"]["candles"], 2)[0] if len(tf["15M"]["candles"]) >= 12 else None
    dirs["5M"] = ind.swing_trend(tf["5M"]["candles"], 2)[0] if len(tf["5M"]["candles"]) >= 12 else None

    # Structuur op 1H: hogere/lagere toppen en bodems
    highs, lows = ind.find_swings(tf["1H"]["candles"], 2)
    if len(highs) >= 2 and len(lows) >= 2:
        hh = highs[-1]["price"] > highs[-2]["price"]
        hl = lows[-1]["price"] > lows[-2]["price"]
        lh = highs[-1]["price"] < highs[-2]["price"]
        ll = lows[-1]["price"] < lows[-2]["price"]
        if hh and hl:
            structure = "hogere toppen en hogere bodems (1H)"
        elif lh and ll:
            structure = "lagere toppen en lagere bodems (1H)"
        else:
            structure = "gemengde structuur (1H)"
    else:
        structure = "te weinig swingpunten (1H)"

    # Regime: volatiliteit op 4H (ATR nu tegenover gemiddelde ATR) en trendaanblik
    c4h = tf["4H"]["candles"]
    atr4 = tf["4H"]["atr"]
    vol_pct = (atr4 / price * 100.0) if atr4 and price else None
    vol_ratio = None
    if atr4 and len(c4h) >= 130:
        trs = []
        for i in range(1, len(c4h)):
            h, l, pc = c4h[i]["h"], c4h[i]["l"], c4h[i - 1]["c"]
            trs.append(max(h - l, abs(h - pc), abs(l - pc)))
        # ATR-14 van ongeveer 100 candles geleden als vergelijkingsbasis
        base_trs = trs[-114:-14]
        base = sum(base_trs) / len(base_trs) if base_trs else None
        if base and base > 0:
            vol_ratio = atr4 / base

    d1, h4 = dirs["1D"], dirs["4H"]
    if vol_ratio is not None and vol_ratio >= 1.6:
        regime = "VOLATIEL"
        regime_detail = f"ATR is {vol_ratio:.1f}× het gemiddelde: grote bewegingen, meer ruis"
    elif d1 and h4 and d1 == h4:
        regime = "TREND"
        regime_detail = f"Dagtrend en 4H lopen gelijk ({_dir_txt(d1)}): trendmarkt"
    elif d1 and h4 and d1 != h4:
        regime = "CORRECTIE"
        regime_detail = "Dagtrend en 4H lopen tegengesteld: correctie of omslag"
    else:
        regime = "RANGE"
        regime_detail = "Geen duidelijke trend op D1 en 4H: zijwaarts"

    status = "ok" if (d1 or h4) else "warn"
    summary = (f"Dagtrend {_dir_txt(d1)}, 4H {_dir_txt(h4)}, 1H {_dir_txt(dirs['1H'])}. "
               f"Regime: {regime.lower()}.")

    return {
        "name": NAME,
        "role": ROLE,
        "status": status,
        "dirs": dirs,
        "trends": {k: {"dir": dirs[k], "detail": trends[k][1]} for k in ("1D", "4H", "1H", "30M")},
        "structure": structure,
        "regime": regime,
        "regime_detail": regime_detail,
        "volatility_pct": round(vol_pct, 2) if vol_pct is not None else None,
        "volatility_ratio": round(vol_ratio, 2) if vol_ratio is not None else None,
        "summary": summary,
    }
