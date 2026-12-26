"""Agent 4 - Independent Reviewer: zoekt fouten, tegenargumenten en bezwaren.

Deze agent heeft vetorecht. Ook als alle andere agents positief zijn, kan de
Reviewer een signaal tegenhouden. Vier keer BUY en één fundamenteel risico
leidt dus nooit automatisch tot BUY.
"""
from datetime import datetime

NAME = "Independent Reviewer"
ROLE = "Controle, tegenargumenten, vetorecht"


def review(ctx, idea, risk, news_info, cfg):
    inst = ctx["inst"]
    style = idea["type"]
    sig = idea["signal"]
    side = sig["side"]
    entry = sig["entry"]
    price = ctx["price"]
    now = ctx["now"]
    sess = ctx["sess"]
    trends = ctx["trends"]
    cfg_rev = cfg.get("reviewer", {})
    mgmt = cfg["management"]
    pc = cfg.get("pipscalp") or {}
    is_pip = style == "PIPSCALP"

    objections = []
    warnings = []

    # 1. Hoog-impact nieuws
    if news_info.get("blocked"):
        e = news_info.get("blocked_by")
        if e:
            objections.append(f"Hoog-impact nieuws: {e['currency']} {e['title']} binnen "
                              f"±{int(cfg['news']['blackout_minutes'])} min")
        else:
            objections.append("Nieuws-kalender niet beschikbaar: geen nieuwe entries (strikte modus)")

    # 2. Datakwaliteit: is de koersdata vers? (nieuwste koers en entry-timeframe)
    entry_tf = idea["entry_tf"]
    last_t = ctx["tf"][entry_tf]["last_t"]
    stale_limits = cfg_rev.get("stale_minutes", {"5M": 30, "15M": 60, "30M": 120, "1H": 180, "4H": 540, "1D": 5760})
    limit_min = stale_limits.get(entry_tf, 180)
    data_age = ctx.get("data_age_min")
    max_data_age = ((cfg.get("data") or {}).get("max_age_minutes"))
    if data_age is not None and max_data_age is not None:
        try:
            if float(data_age) > float(max_data_age):
                objections.append(f"Koersdata is verouderd ({float(data_age):.0f} min oud, "
                                  f"max {float(max_data_age):g} min)")
        except (TypeError, ValueError):
            pass
    if last_t is None:
        objections.append(f"Geen gesloten candles op {entry_tf}")
    else:
        age_min = (now - last_t).total_seconds() / 60.0
        if age_min > limit_min:
            objections.append(f"Marktdata op {entry_tf} is verouderd ({age_min:.0f} min oud, "
                              f"max {limit_min} min)")
        if age_min < 0:
            objections.append(f"Tijdstempel van data op {entry_tf} ligt in de toekomst")

    # 3. Rekenkundige controle op prijzen, stop, targets en risico
    if not risk["ok"]:
        failed = [c["label"] for c in risk["checks"] if not c["ok"]]
        objections.append("Risk-manager keurt af: " + "; ".join(failed))
    if is_pip:
        min_last = float(pc.get("min_last_rr", 1.0))
        if float(risk.get("last_rr", 0.0)) < min_last - 1e-9:
            objections.append(f"Laatste pip-doel geeft {risk.get('last_rr', 0):.2f}R, "
                              f"minder dan 1:{min_last:g}")
    elif risk["rr"] < float(cfg.get("min_rr", 2.0)) - 1e-9:
        objections.append(f"Risk:reward {risk['rr']:.2f} is lager dan 1:{float(cfg.get('min_rr', 2.0)):g}")
    sl = sig["sl"]
    tp1, tp2 = risk["tp1"], risk["tp2"]
    levels = [x for x in (sl, entry, tp1, tp2, risk.get("tp3"), risk.get("tp4")) if x is not None]
    if side == "long" and not all(levels[i] < levels[i + 1] for i in range(len(levels) - 1)):
        objections.append("Prijsniveaus kloppen niet: verwacht stop < entry < TP1 < TP2 < TP3 < TP4")
    if side == "short" and not all(levels[i] > levels[i + 1] for i in range(len(levels) - 1)):
        objections.append("Prijsniveaus kloppen niet: verwacht stop > entry > TP1 > TP2 > TP3 > TP4")
    if sig["risk"] <= 0:
        objections.append("Stopafstand is nul of negatief")
    if price and entry and tp1 is not None:
        if side == "long" and price >= tp1:
            objections.append("Prijs staat al op of voorbij TP1: te laat voor entry")
        if side == "short" and price <= tp1:
            objections.append("Prijs staat al op of voorbij TP1: te laat voor entry")

    # 4. Trendconflict met de dagtrend (voor intraday, scalp en pip-scalp)
    d1 = trends["1D"][0]
    if style in ("SCALP", "INTRADAY", "PIPSCALP") and d1 is not None:
        if (side == "long" and d1 == "down") or (side == "short" and d1 == "up"):
            objections.append(f"Richting ({side}) gaat tegen de dagtrend in ({'stijgend' if d1 == 'up' else 'dalend'})")

    # 5. Overextensie: prijs te ver van het 20-EMA op de entry-timeframe
    tf_entry = ctx["tf"][entry_tf]
    ema20, atr_e = tf_entry.get("ema20"), tf_entry.get("atr")
    if ema20 and atr_e and atr_e > 0:
        dist_atr = abs(entry - ema20) / atr_e
        maxd = float(cfg_rev.get("max_ema_atr", 3.0))
        in_move_dir = (side == "long" and entry > ema20) or (side == "short" and entry < ema20)
        if in_move_dir and dist_atr > maxd:
            objections.append(f"Prijs is te ver uitgerekt: {dist_atr:.1f}×ATR van het 20-EMA "
                              f"(max {maxd:g}×)")
        elif dist_atr > maxd:
            warnings.append(f"Prijs ligt {dist_atr:.1f}×ATR van het 20-EMA")

    # 6. Sessie en marktstatus
    crypto_weekend = inst["kind"] == "crypto" and sess["weekend"]
    if not sess["market_open"]:
        objections.append("Markt is gesloten")
    if style == "SCALP" and not sess["killzone"] and not crypto_weekend:
        objections.append("Buiten de killzone: geen scalp")
    if is_pip and not sess["killzone"] and not crypto_weekend:
        objections.append("Buiten de killzone: geen pip-scalp")
    if style == "INTRADAY" and not sess["london_ny"] and not crypto_weekend:
        objections.append("Buiten de sessies Londen en New York: geen intraday")
    if inst["kind"] != "crypto" and sess["weekend"]:
        objections.append("Weekend: forex, goud en indices zijn gesloten")

    # 7. Kwaliteitsdrempel (voor pip-scalp geldt de zwaardere eigen drempel)
    min_q = int(idea.get("min_quality", cfg.get("min_quality_score", 70)))
    if idea["quality"] < min_q:
        objections.append(f"Kwaliteitsscore {idea['quality']} ligt onder de drempel {min_q}")

    # 8. Beheerplan aanwezig en logisch
    if is_pip:
        plan = risk.get("plan") or {}
        plan_targets = plan.get("targets") or []
        if plan.get("mode") != "pips" or len(plan_targets) < 2:
            objections.append("Pip-scalp-beheerplan ontbreekt of heeft te weinig doelen")
        if sum(int(t.get("pct", 0)) for t in plan_targets) != 100:
            objections.append("De deelwinsten van het pip-scalp-plan tellen niet op tot 100%")
        if plan.get("expiry_hours") != int(pc.get("expiry_hours", 2)):
            objections.append("Pip-scalp-geldigheid wijkt af van de ingestelde 2 uur")
    else:
        if mgmt["tp1_r"] < float(cfg.get("min_rr", 2.0)) - 1e-9:
            objections.append("TP1 ligt onder 1:2 risk:reward")
        if not (0 < mgmt["be_trigger_r"] <= mgmt["tp1_r"]):
            objections.append("Break-even niveau ligt niet tussen 0R en TP1")

    # 9. Aanvullende waarschuwingen (geen veto)
    nxt = news_info.get("next")
    if nxt is not None:
        try:
            mins = (nxt["time"] - now).total_seconds() / 60.0
            if 0 < mins <= 90:
                warnings.append(f"Hoog-impact nieuws over {int(mins)} min: {nxt['currency']} {nxt['title']}")
        except Exception:
            pass
    if sig["quality_parts"]:
        negatives = [lbl for lbl, pts in sig["quality_parts"] if pts < 0]
        if negatives:
            warnings.append("Let op: " + "; ".join(negatives))

    verdict = "VETO" if objections else "APPROVE"
    if verdict == "APPROVE":
        summary = "Akkoord: geen bezwaren" + (f"; let op: {warnings[0]}" if warnings else "")
    else:
        summary = "Afgewezen: " + "; ".join(objections)

    return {
        "name": NAME, "role": ROLE,
        "status": "ok" if verdict == "APPROVE" else "veto",
        "verdict": verdict,
        "objections": objections,
        "warnings": warnings,
        "summary": summary,
    }
