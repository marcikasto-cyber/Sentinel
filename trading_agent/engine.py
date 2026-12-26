"""De analysekern: trend, zone, afwijzing, bevestiging, entry/stop/target."""
from . import gates
from . import indicators as ind
from . import sessions as sess_mod

SETUPS = [
    {"type": "SWING", "trend_tf": "1D", "zone_tf": "1D", "entry_tf": "4H", "need": None, "expiry_hours": 120},
    {"type": "INTRADAY", "trend_tf": "1D", "zone_tf": "4H", "entry_tf": "1H", "need": "london_ny", "expiry_hours": 24},
    {"type": "SCALP", "trend_tf": "4H", "zone_tf": "1H", "entry_tf": "15M", "need": "killzone", "expiry_hours": 4},
]

TF_LABEL = {"1D": "daily", "4H": "4H", "1H": "1H", "15M": "15 min"}


def fmt_price(x, inst):
    if x is None:
        return "-"
    if inst["kind"] == "forex" and not inst["symbol"].endswith("JPY"):
        return f"{x:.5f}"
    if inst["symbol"].endswith("JPY"):
        return f"{x:.3f}"
    if inst["kind"] == "crypto":
        return f"{x:,.0f}" if x >= 1000 else f"{x:.2f}"
    return f"{x:,.2f}"


# ---------- candle-patronen ----------
def candle_patterns(c, prev, side):
    out = []
    rng = c["h"] - c["l"]
    if rng <= 0:
        return out
    if side == "short":
        upper = c["h"] - max(c["o"], c["c"])
        if upper >= 0.45 * rng:
            out.append("lange bovenlont")
        if prev and prev["c"] > prev["o"] and c["c"] < c["o"] and c["o"] >= prev["c"] and c["c"] <= prev["o"]:
            out.append("bearish engulfing")
        if c["c"] < c["o"] and (c["c"] - c["l"]) <= 0.25 * rng:
            out.append("rode candle sluit bij de low")
    else:
        lower = min(c["o"], c["c"]) - c["l"]
        if lower >= 0.45 * rng:
            out.append("lange onderlont")
        if prev and prev["c"] < prev["o"] and c["c"] > c["o"] and c["o"] <= prev["c"] and c["c"] >= prev["o"]:
            out.append("bullish engulfing")
        if c["c"] > c["o"] and (c["h"] - c["c"]) <= 0.25 * rng:
            out.append("groene candle sluit bij de high")
    return out


# ---------- afwijzing + bevestiging ----------
def detect_entry(candles, zone, side, atr_entry, lookback=10, confirm_max=6):
    """Zoekt een gesloten afwijzingscandle in de zone en een latere bevestigingsclose."""
    z_top, z_bot = zone["top"], zone["bottom"]
    w = z_top - z_bot
    buf = max(0.25 * atr_entry, 0.15 * w)
    n = len(candles)
    price = candles[-1]["c"]
    out = {"ok": False, "stage": "no_touch", "rejection": None, "confirm": None,
           "patterns": [], "detail": "", "signal": None}
    if n < 5:
        out["detail"] = "te weinig candles"
        return out
    saw_touch = False
    for i in range(n - 2, max(0, n - 1 - lookback) - 1, -1):
        c = candles[i]
        prev = candles[i - 1] if i > 0 else None
        if side == "short":
            touch = c["l"] <= z_top + 0.10 * w and c["h"] >= z_bot
            closed_ok = c["c"] <= z_top
        else:
            touch = c["h"] >= z_bot - 0.10 * w and c["l"] <= z_top
            closed_ok = c["c"] >= z_bot
        if not (touch and closed_ok):
            continue
        saw_touch = True
        pats = candle_patterns(c, prev, side)
        if not pats:
            continue
        out["rejection"] = {"t": c["t"].isoformat(), "h": c["h"], "l": c["l"], "c": c["c"], "o": c["o"]}
        out["patterns"] = pats
        # bevestiging: eerste close voorbij de low (short) of high (long) van de afwijzingscandle
        j = None
        invalidated = False
        for k in range(i + 1, min(n, i + 1 + confirm_max)):
            ck = candles[k]
            if side == "short":
                if ck["c"] > z_top + buf:
                    invalidated = True
                    break
                if ck["c"] < c["l"]:
                    j = k
                    break
            else:
                if ck["c"] < z_bot - buf:
                    invalidated = True
                    break
                if ck["c"] > c["h"]:
                    j = k
                    break
        if invalidated:
            out["stage"] = "invalidated"
            out["detail"] = "close voorbij de zone: idee ongeldig"
            return out
        if j is None:
            out["stage"] = "no_confirm"
            out["detail"] = "afwijzing gezien, wacht op close " + ("onder de low" if side == "short" else "boven de high") + " van de afwijzingscandle"
            return out
        # na bevestiging: mag de prijs niet meer door de zone sluiten
        for k in range(j + 1, n):
            ck = candles[k]
            if side == "short" and ck["c"] > z_top + buf:
                out["stage"] = "invalidated"
                out["detail"] = "na bevestiging boven de zone gesloten: idee ongeldig"
                return out
            if side == "long" and ck["c"] < z_bot - buf:
                out["stage"] = "invalidated"
                out["detail"] = "na bevestiging onder de zone gesloten: idee ongeldig"
                return out
        cc = candles[j]
        out["confirm"] = {"t": cc["t"].isoformat(), "c": cc["c"]}
        entry_ref = cc["c"]
        sl = z_top + buf if side == "short" else z_bot - buf
        risk_ref = (sl - entry_ref) if side == "short" else (entry_ref - sl)
        if risk_ref <= 0:
            out["stage"] = "stale"
            out["detail"] = "stop ligt verkeerd ten opzichte van de entry"
            return out
        # entry = huidige prijs, mits de trigger nog geldt en de prijs niet te ver is weggelopen
        if side == "short":
            if not (price < c["l"]):
                out["stage"] = "stale"
                out["detail"] = "prijs is terug boven de trigger: wacht op een nieuwe afwijzing"
                return out
            chase = entry_ref - price
        else:
            if not (price > c["h"]):
                out["stage"] = "stale"
                out["detail"] = "prijs is terug onder de trigger: wacht op een nieuwe afwijzing"
                return out
            chase = price - entry_ref
        if chase > 0.40 * risk_ref:
            out["stage"] = "stale"
            out["detail"] = "prijs is te ver van de zone weggelopen: niet meer najagen"
            return out
        risk = (sl - price) if side == "short" else (price - sl)
        if risk <= 0 or risk > 2.2 * (w + buf):
            out["stage"] = "stale"
            out["detail"] = "prijs is te ver van de zone: risico te groot"
            return out
        tp = price - 2 * risk if side == "short" else price + 2 * risk
        out["ok"] = True
        out["stage"] = "ok"
        out["detail"] = "afwijzing en bevestiging gevonden"
        out["signal"] = {
            "side": side, "entry": price, "sl": sl, "tp": tp, "risk": risk,
            "rr": 2.0, "buffer": buf, "zone": zone, "patterns": pats,
            "rejection": out["rejection"], "confirm": out["confirm"],
            "confirm_tf": None,
        }
        return out
    out["stage"] = "no_rejection" if saw_touch else "no_touch"
    if saw_touch:
        out["detail"] = "prijs raakt de zone, maar er is nog geen duidelijke afwijzingscandle"
    else:
        out["detail"] = "prijs is nog niet in de zone"
    return out


# ---------- een setup evalueren (swing / intraday / scalp) ----------
def evaluate_setup(inst, setup, tf, trends, zones_by_tf, fib_cache, now, sess, price):
    res = {"type": setup["type"], "ok": False, "side": None, "stage": None, "rank": 0,
           "reason": "", "checks": [], "signal": None, "zone": None}
    checks = res["checks"]

    tdir, tdetail = trends[setup["trend_tf"]]
    checks.append({"label": f"Trend {TF_LABEL[setup['trend_tf']]}", "ok": tdir is not None,
                   "detail": (("stijgend" if tdir == "up" else "dalend") + ": " if tdir else "onduidelijk: ") + tdetail})
    if setup["need"]:
        ok, detail = sess_mod.session_allows(setup["need"], sess, inst["kind"], now)
        label = "Killzone (London/NY open)" if setup["need"] == "killzone" else "Sessie (Londen of New York)"
        checks.append({"label": label, "ok": ok, "detail": detail})
        if not ok:
            res.update(stage="session", rank=-1, reason=detail)
            return res
    if tdir is None:
        res.update(stage="trend", rank=-1, reason="Geen duidelijke trend op " + TF_LABEL[setup["trend_tf"]])
        return res

    side = "long" if tdir == "up" else "short"
    res["side"] = side
    zones = zones_by_tf[setup["zone_tf"]]
    zone = ind.pick_zone(zones, side, price)
    if zone is None:
        checks.append({"label": f"Zone {TF_LABEL[setup['zone_tf']]}", "ok": False,
                       "detail": "geen " + TF_LABEL[setup["zone_tf"]] + " zone boven de prijs" if side == "short"
                       else "geen " + TF_LABEL[setup["zone_tf"]] + " zone onder de prijs"})
        res.update(stage="zone", rank=0, reason="Geen " + TF_LABEL[setup["zone_tf"]] + " zone gevonden")
        return res
    res["zone"] = zone
    w = zone["top"] - zone["bottom"]
    if side == "short":
        dist = max(0.0, zone["bottom"] - price)
    else:
        dist = max(0.0, price - zone["top"])

    key = (setup["zone_tf"], side)
    if key not in fib_cache:
        fib_cache[key] = ind.fib_zone(tf[setup["zone_tf"]]["candles"], side)
    fib = fib_cache[key]
    fib_ok = bool(fib and fib[0] <= zone["top"] + 0.5 * w and fib[1] >= zone["bottom"] - 0.5 * w)
    zone_detail = (f"{fmt_price(zone['bottom'], inst)} – {fmt_price(zone['top'], inst)} "
                   f"({zone['touches']} reacties)")
    if fib:
        zone_detail += f"; Fibonacci 50-61,8% = {fmt_price(fib[0], inst)} – {fmt_price(fib[1], inst)}"
        zone_detail += " (confluentie)" if fib_ok else " (geen overlap)"
    else:
        zone_detail += "; geen duidelijke Fibonacci-leg"
    checks.append({"label": f"Zone {TF_LABEL[setup['zone_tf']]}", "ok": True, "detail": zone_detail})
    if dist > 0:
        dist_txt = f"prijs is {fmt_price(dist, inst)} van de zone verwijderd"
    else:
        dist_txt = "prijs zit in de zone"
    checks.append({"label": f"Prijs bij zone ({TF_LABEL[setup['entry_tf']]} entry)", "ok": dist == 0,
                   "detail": dist_txt})

    det = detect_entry(tf[setup["entry_tf"]]["candles"], zone, side, tf[setup["entry_tf"]]["atr"],
                       lookback=inst["lookback"][setup["entry_tf"]])
    rej = det.get("rejection")
    checks.append({"label": f"Afwijzing {TF_LABEL[setup['entry_tf']]}", "ok": rej is not None,
                   "detail": (", ".join(det["patterns"]) + (" in de zone" if rej else "")) if rej
                   else ("candle in de zone, maar geen patroon" if det["stage"] in ("no_rejection", "no_confirm")
                         else "nog geen candle die de zone raakt")})
    conf = det.get("confirm")
    checks.append({"label": f"Bevestiging {TF_LABEL[setup['entry_tf']]}", "ok": conf is not None,
                   "detail": ("close " + fmt_price(conf["c"], inst)) if conf
                   else ("wacht op close " + ("onder de low" if side == "short" else "boven de high") + " van de afwijzingscandle")})
    if det["ok"]:
        sig = det["signal"]
        sig["confirm_tf"] = setup["entry_tf"]
        sig["type"] = setup["type"]
        sig["fib_confluence"] = fib_ok
        checks.append({"label": "Stop voorbij de zone", "ok": True,
                       "detail": f"stop {fmt_price(sig['sl'], inst)} (buffer {fmt_price(sig['buffer'], inst)})"})
        checks.append({"label": "Risk:reward 1:2", "ok": True,
                       "detail": f"entry {fmt_price(sig['entry'], inst)}, stop {fmt_price(sig['sl'], inst)}, "
                                 f"target {fmt_price(sig['tp'], inst)}"})
        res.update(ok=True, stage="ok", rank=5, signal=sig,
                   reason=f"Setup compleet: {side.upper()} volgens {setup['type'].lower()}")
        return res

    stage = det["stage"]
    ranks = {"no_touch": 1, "no_rejection": 2, "no_confirm": 3, "invalidated": 3, "stale": 4}
    res.update(stage=stage, rank=ranks.get(stage, 0), reason=det["detail"])
    return res


# ---------- volledige analyse van een instrument ----------
def analyze(inst, raw, cfg, now, news_info, account, risk_pct):
    from . import risk as risk_mod

    tf = {}
    tf["1D"] = {"candles": ind.closed_candles(raw["1d"], 86400, now)}
    tf["1H"] = {"candles": ind.closed_candles(raw["1h"], 3600, now)}
    tf["15M"] = {"candles": ind.closed_candles(raw["15m"], 900, now)}
    tf["4H"] = {"candles": ind.closed_candles(ind.resample(raw["1h"], 4), 14400, now)}
    for k in tf:
        tf[k]["atr"] = ind.atr(tf[k]["candles"], 14)

    price = gates.latest_price(raw)
    day = raw["1d"]
    prev_close = None
    for c in reversed(day):
        if c["t"].date() < now.date():
            prev_close = c["c"]
            break
    change_pct = ((price - prev_close) / prev_close * 100.0) if prev_close else 0.0

    trends = {}
    for k in ("1D", "4H", "1H"):
        trends[k] = ind.swing_trend(tf[k]["candles"], 2)

    zones_by_tf = {}
    for k, zc in (("1D", "1D"), ("4H", "4H"), ("1H", "1H")):
        p = inst["zones"][zc]
        zones_by_tf[k] = ind.build_zones(tf[k]["candles"], p["tol_pct"], p["max_width_pct"])

    sess = sess_mod.session_info(now, inst["kind"])
    fib_cache = {}
    setups = [evaluate_setup(inst, s, tf, trends, zones_by_tf, fib_cache, now, sess, price) for s in SETUPS]

    out = {
        "symbol": inst["symbol"], "name": inst["name"], "kind": inst["kind"],
        "price": price, "change_pct": round(change_pct, 2),
        "data_note": inst.get("data_note", ""),
        "trends": {k: {"dir": v[0], "detail": v[1]} for k, v in trends.items() if k != "1H"},
        "spark": [c["c"] for c in raw["1h"][-48:]],
        "setups": [{"type": s["type"], "ok": s["ok"], "side": s["side"], "stage": s["stage"],
                    "rank": s["rank"], "reason": s["reason"], "checks": s["checks"]} for s in setups],
        "news": _news_view(news_info),
        "bias": ("long" if trends["1D"][0] == "up" else "short" if trends["1D"][0] == "down" else None),
        "signal": None,
        "status": "GEEN SETUP",
        "status_kind": "wait",
        "notes": [],
    }

    # kies de setup die het verst is (bij gelijke stand: swing > intraday > scalp)
    best = max(setups, key=lambda s: (s["rank"], -SETUPS.index(next(x for x in SETUPS if x["type"] == s["type"]))))
    complete = [s for s in setups if s["ok"]]
    if complete:
        best = complete[0]
    out["best_setup"] = next((s for s in out["setups"] if s["type"] == best["type"]), None)

    if not sess["market_open"]:
        reason_lbl = sess.get("closed_reason") or "gesloten"
        out.update(status="MARKT GESLOTEN", status_kind="closed")
        out["notes"].append("markt is dicht (" + reason_lbl + ")")
        return out

    if complete and news_info["blocked"]:
        out.update(status="GEBLOKKEERD: NIEUWS", status_kind="blocked")
        if news_info["blocked_by"]:
            e = news_info["blocked_by"]
            out["status"] += f" — {e['currency']} {e['title']}"
        return out

    if complete:
        sig = dict(best["signal"])
        sig["setup_type"] = best["type"]
        out["signal"] = sig
        out["status"] = "SIGNAAL " + sig["side"].upper()
        out["status_kind"] = "signal"
        return out

    # geen volledige setup: toon de beste wachtreden
    out["status"] = "WACHT" if best["stage"] not in ("trend", "session", "zone") else "GEEN TRADE"
    out["status_kind"] = "wait" if best["stage"] not in ("trend", "session") else "none"
    out["reason"] = best["reason"]
    return out


def _news_view(n):
    def ev(e):
        return {"title": e["title"], "currency": e["currency"], "time": e["time"].isoformat()} if e else None
    return {"available": n["available"], "blocked": n["blocked"], "blocked_by": ev(n["blocked_by"]),
            "next": ev(n["next"]), "minutes_to_next": n["minutes_to_next"]}
