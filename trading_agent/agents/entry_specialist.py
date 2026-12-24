"""Agent 2 - Entry Specialist: entryzones, prijsactie, bevestiging en timing.

De markt bepaalt de handelsstijl: elke stijl (swing, intraday, scalp en
pip-scalp) wordt onafhankelijk onderzocht. Alleen een complete setup met
voldoende kwaliteit komt door. Geen setup = geen signaal.
"""
from .. import engine
from .. import indicators as ind
from .. import sessions as sess_mod

NAME = "Entry-specialist"
ROLE = "Entryzones, prijsactie, bevestiging, timing"

STYLES = [
    {"type": "SWING", "trend_tf": "1D", "zone_tf": "1D", "entry_tf": "4H",
     "need": None, "expiry_hours": 120, "align": ["4H"]},
    {"type": "INTRADAY", "trend_tf": "1D", "zone_tf": "4H", "entry_tf": "1H",
     "need": "london_ny", "expiry_hours": 24, "align": ["4H", "30M"]},
    {"type": "SCALP", "trend_tf": "4H", "zone_tf": "15M", "entry_tf": "5M",
     "need": "killzone", "expiry_hours": 4, "align": ["1H", "30M"]},
    {"type": "PIPSCALP", "trend_tf": "1H", "zone_tf": "15M", "entry_tf": "5M",
     "need": "killzone", "expiry_hours": 2, "align": ["4H", "30M"]},
]
STYLE_LABEL = {"SWING": "Swing", "INTRADAY": "Intraday", "SCALP": "Scalp", "PIPSCALP": "Pip-scalp"}
TF_LABEL = {"1D": "daily", "4H": "4H", "1H": "1H", "30M": "30 min", "15M": "15 min", "5M": "5 min"}
RANKS = {"no_touch": 1, "no_rejection": 2, "no_confirm": 3, "invalidated": 3, "stale": 4}


def style_of(type_name):
    for s in STYLES:
        if s["type"] == type_name:
            return s
    return None


def scalp_stop_bounds(atr5, stop_atr_mult, max_stop_atr_mult):
    """Grenzen voor de stopafstand van een scalp, op basis van ATR(5M)."""
    if not atr5 or atr5 <= 0:
        return None, None
    return atr5 * stop_atr_mult, atr5 * max_stop_atr_mult


def evaluate(ctx, style, cfg):
    inst = ctx["inst"]
    tf = ctx["tf"]
    trends = ctx["trends"]
    now = ctx["now"]
    sess = ctx["sess"]
    price = ctx["price"]

    res = {"type": style["type"], "entry_tf": style["entry_tf"], "ok": False, "side": None,
           "stage": None, "rank": 0, "quality": 0, "quality_parts": [], "reason": "",
           "checks": [], "signal": None, "zone": None,
           "timeframes": {"trend": style["trend_tf"], "zone": style["zone_tf"],
                          "entry": style["entry_tf"], "align": list(style["align"])}}
    checks = res["checks"]
    is_pip = style["type"] == "PIPSCALP"
    pc = cfg.get("pipscalp") or {}
    min_q = (int(pc.get("min_quality_score", 90)) if is_pip
             else int(cfg.get("min_quality_score", 70)))
    res["min_quality"] = min_q

    if is_pip:
        allowed = list(pc.get("instruments") or [])
        if allowed and inst["symbol"] not in allowed:
            checks.append({"label": "Pip-scalp", "ok": False,
                           "detail": f"{inst['symbol']} doet niet mee; alleen " + ", ".join(allowed)})
            res.update(stage="disabled", rank=-1,
                       reason=f"Pip-scalp is alleen voor {', '.join(allowed)}")
            return res

    tdir, tdetail = trends[style["trend_tf"]]
    checks.append({"label": f"Trend {TF_LABEL[style['trend_tf']]}", "ok": tdir is not None,
                   "detail": (("stijgend" if tdir == "up" else "dalend") + ": " if tdir else "onduidelijk: ") + tdetail})

    if style["need"]:
        ok, detail = sess_mod.session_allows(style["need"], sess, inst["kind"], now)
        label = ("Killzone (open van Londen/NY/Tokio)" if style["need"] == "killzone"
                 else "Sessie (Londen/New York)")
        checks.append({"label": label, "ok": ok, "detail": detail})
        if not ok:
            res.update(stage="session", rank=-1, reason=detail)
            return res

    if tdir is None:
        res.update(stage="trend", rank=-1, reason="Geen duidelijke trend op " + TF_LABEL[style["trend_tf"]])
        return res

    if len(tf[style["entry_tf"]]["candles"]) < 20:
        checks.append({"label": f"Data {TF_LABEL[style['entry_tf']]}", "ok": False,
                       "detail": "te weinig candles op " + TF_LABEL[style["entry_tf"]]})
        res.update(stage="data", rank=-1, reason=f"Data op {TF_LABEL[style['entry_tf']]} ontbreekt")
        return res

    side = "long" if tdir == "up" else "short"
    res["side"] = side

    zone = ind.pick_zone(ctx["zones"][style["zone_tf"]], side, price)
    ztf = TF_LABEL[style["zone_tf"]]
    if zone is None:
        checks.append({"label": f"Zone {ztf}", "ok": False,
                       "detail": ("geen " + ztf + " zone boven de prijs") if side == "short"
                       else ("geen " + ztf + " zone onder de prijs")})
        res.update(stage="zone", rank=0, reason="Geen " + ztf + " zone gevonden")
        return res
    res["zone"] = zone
    w = zone["top"] - zone["bottom"]
    dist = max(0.0, zone["bottom"] - price) if side == "short" else max(0.0, price - zone["top"])

    fib = ind.fib_zone(tf[style["zone_tf"]]["candles"], side)
    fib_ok = bool(fib and fib[0] <= zone["top"] + 0.5 * w and fib[1] >= zone["bottom"] - 0.5 * w)
    zone_detail = (f"{engine.fmt_price(zone['bottom'], inst)} – {engine.fmt_price(zone['top'], inst)} "
                   f"({zone['touches']} reacties)")
    if fib:
        zone_detail += (f"; Fibonacci 50-61,8% = {engine.fmt_price(fib[0], inst)} – "
                        f"{engine.fmt_price(fib[1], inst)}")
        zone_detail += " (confluentie)" if fib_ok else " (geen overlap)"
    else:
        zone_detail += "; geen duidelijke Fibonacci-leg"
    checks.append({"label": f"Zone {ztf}", "ok": True, "detail": zone_detail})
    checks.append({"label": f"Prijs bij zone ({TF_LABEL[style['entry_tf']]} entry)",
                   "ok": dist == 0,
                   "detail": (f"prijs is {engine.fmt_price(dist, inst)} van de zone verwijderd"
                              if dist > 0 else "prijs zit in de zone")})

    etf = TF_LABEL[style["entry_tf"]]
    det = engine.detect_entry(tf[style["entry_tf"]]["candles"], zone, side,
                              tf[style["entry_tf"]]["atr"],
                              lookback=int(inst["lookback"].get(style["entry_tf"], 10)))
    rej = det.get("rejection")
    checks.append({"label": f"Afwijzing {etf}", "ok": rej is not None,
                   "detail": (", ".join(det["patterns"]) + (" in de zone" if rej else "")) if rej
                   else ("candle in de zone, maar geen patroon"
                         if det["stage"] in ("no_rejection", "no_confirm")
                         else "nog geen candle die de zone raakt")})
    conf = det.get("confirm")
    if conf:
        conf_detail = f"close {engine.fmt_price(conf['c'], inst)}"
    else:
        conf_detail = ("wacht op close " + ("onder de low" if side == "short" else "boven de high")
                       + " van de afwijzingscandle")
    checks.append({"label": f"Bevestiging {etf}", "ok": conf is not None, "detail": conf_detail})

    if not det["ok"]:
        stage = det["stage"]
        res.update(stage=stage, rank=RANKS.get(stage, 0), reason=det["detail"])
        return res

    sig = det["signal"]
    sig["confirm_tf"] = style["entry_tf"]
    sig["type"] = style["type"]
    sig["fib_confluence"] = fib_ok
    sig["min_quality"] = min_q

    # Scalp: stop tussen 1× en 1,5× ATR(5M) van de entry. Breder = geen scalp.
    sc = cfg.get("scalp") or {}
    if style["type"] == "SCALP":
        atr5 = tf[style["entry_tf"]].get("atr") or 0.0
        min_mult = float(sc.get("stop_atr_mult", 1.0))
        max_mult = float(sc.get("max_stop_atr_mult", 1.5))
        min_dist, max_dist = scalp_stop_bounds(atr5, min_mult, max_mult)
        if max_dist and sig["risk"] > max_dist + 1e-12:
            detail = (f"stop {engine.fmt_price(sig['risk'], inst)} is meer dan {max_mult:g}×ATR 5M "
                      f"({engine.fmt_price(max_dist, inst)}); zone te breed voor een scalp")
            checks.append({"label": "Scalp-afstand", "ok": False, "detail": detail})
            res.update(stage="zone", rank=1, reason="Zone te breed voor een scalp: " + detail)
            return res
        if min_dist and sig["risk"] < min_dist:
            ent = sig["entry"]
            sig["sl"] = ent - min_dist if side == "long" else ent + min_dist
            sig["risk"] = min_dist
            sig["tp"] = ent + 2 * min_dist if side == "long" else ent - 2 * min_dist
            sig["rr"] = 2.0

    # Pip-scalp: stop achter de zone én minimaal de ingestelde ATR-buffer op 5M.
    if is_pip:
        atr5 = tf[style["entry_tf"]].get("atr") or 0.0
        min_dist = float(pc.get("stop_atr_mult", 1.0)) * atr5
        if min_dist > 0 and sig["risk"] < min_dist:
            ent = sig["entry"]
            sig["sl"] = ent - min_dist if side == "long" else ent + min_dist
            sig["risk"] = min_dist
            sig["tp"] = ent + 2 * min_dist if side == "long" else ent - 2 * min_dist
            sig["rr"] = 2.0
    stop_detail = (f"stop {engine.fmt_price(sig['sl'], inst)} "
                   f"(buffer {engine.fmt_price(sig['buffer'], inst)})")
    if is_pip:
        stop_detail += f"; min. {float(pc.get('stop_atr_mult', 1.0)):g}×ATR 5M"
    elif style["type"] == "SCALP":
        stop_detail += (f"; scalp-stop {float(sc.get('stop_atr_mult', 1.0)):g}–"
                        f"{float(sc.get('max_stop_atr_mult', 1.5)):g}×ATR 5M")
    checks.append({"label": "Stop voorbij de zone", "ok": True, "detail": stop_detail})

    # ---------- kwaliteitsscore (echte 0-100 schaal) ----------
    # Setup 40 + trendbevestiging max 20 + Fibonacci 15 + zone 10 + patroon 10
    # + sessie 5 = max 100 (swing zonder sessiebonus: max 95). Drempel in config.
    q = 40
    parts = [("Setup compleet: afwijzing + bevestiging in de zone", 40)]

    def add(label, pts):
        nonlocal q
        q += pts
        parts.append((label, pts))

    align = style["align"]
    per = int(20 / len(align)) if align else 0
    for atf in align:
        d = trends[atf][0] if atf in trends else None
        if d is not None and d == tdir:
            add(f"Trend {TF_LABEL[atf]} bevestigt de richting", per)
        elif d is not None and d != tdir:
            add(f"Trend {TF_LABEL[atf]} loopt tegengesteld", -10)
    if fib_ok:
        add("Fibonacci-confluentie (50-61,8%)", 15)
    if zone["touches"] >= 3:
        add("Zone met 3 of meer reacties", 10)
    if len(sig["patterns"]) >= 2:
        add("Sterk afwijkingspatroon", 10)
    if style["need"]:
        add("Actieve sessie/killzone", 5)

    confirm_c = det["confirm"]["c"]
    risk_ref = abs(confirm_c - sig["sl"])
    chase = abs(sig["entry"] - confirm_c)
    if risk_ref > 0 and chase > 0:
        pen = round(min(80.0, chase / risk_ref * 100.0) * 0.10, 1)  # max ~8 punten bij najagen
        if pen > 0:
            add("Prijs is al deels weggelopen van de zone", -pen)

    sig["quality"] = max(0, min(100, int(round(q))))
    sig["quality_parts"] = parts
    checks.append({"label": "Kwaliteitsscore", "ok": sig["quality"] >= min_q,
                   "detail": f"{sig['quality']}/100 (drempel {min_q})"})
    res.update(ok=True, stage="ok", rank=5, signal=sig, quality=sig["quality"],
               quality_parts=parts,
               reason=f"Setup compleet: {side.upper()} volgens {STYLE_LABEL[style['type']].lower()}, "
                      f"kwaliteit {sig['quality']}/100")
    return res


def best_idea(ideas):
    """Beste idee voor de wacht-uitleg: verst gevorderd, dan swing > intraday > pip-scalp > scalp."""
    order = {"SWING": 3, "INTRADAY": 2, "PIPSCALP": 1, "SCALP": 0}
    return max(ideas, key=lambda i: (i["rank"], order.get(i["type"], 0)))

