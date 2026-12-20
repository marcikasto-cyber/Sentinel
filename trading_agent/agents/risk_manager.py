"""Agent 3 - Risk Manager: SL, TP1, TP2, RR, positiegrootte en beheerplan.

Standaard: TP1 op 2R (deelwinst + stop naar winstlock), TP2 op 3R (runner met
trailing). Pip-scalp: vaste pip-doelen (20/40/60, 100 als uitzondering) binnen
de verwachte beweging van 2 uur; de stop blijft achter de zone met minimaal
1× ATR(5M) buffer. Risico per trade is nooit meer dan het ingestelde percentage
van de rekening.
"""
import math

from .. import engine
from .. import risk as risk_mod

NAME = "Risk-manager"
ROLE = "SL, TP1, TP2, RR, risico, beheerplan"


def _split_pcts(n):
    """Verdeel de positie over n doelen; percentages tellen op tot 100."""
    base = 100 // n
    pcts = [base] * n
    pcts[-1] += 100 - base * n
    return pcts


def assess(ctx, idea, cfg):
    inst = ctx["inst"]
    sig = idea["signal"]
    side = sig["side"]
    entry = sig["entry"]
    sl = sig["sl"]
    risk = sig["risk"]
    account = float(cfg["account_size_usd"])
    risk_pct = float(cfg["risk_per_trade_pct"])
    mgmt = cfg["management"]
    min_rr = float(cfg.get("min_rr", 2.0))

    checks = []
    ok = True

    def chk(label, cond, detail):
        nonlocal ok
        checks.append({"label": label, "ok": bool(cond), "detail": detail})
        if not cond:
            ok = False

    chk("Stop aan de juiste kant van de entry",
        (side == "long" and sl < entry) or (side == "short" and sl > entry),
        f"entry {engine.fmt_price(entry, inst)}, stop {engine.fmt_price(sl, inst)}")
    chk("Risico (entry–stop) positief", risk > 0,
        f"afstand {engine.fmt_price(risk, inst)}")

    # ---------- pip-scalp: vaste doelen in pips, maximaal 2 uur geldig ----------
    if idea["type"] == "PIPSCALP":
        pc = cfg.get("pipscalp") or {}
        pip = risk_mod.pip_size(inst)
        if pip is None:
            chk("Pip-maat beschikbaar", False, f"geen pip-maat voor {inst['symbol']}")

        atr15 = ctx["tf"]["15M"].get("atr")
        room_pips = (atr15 * math.sqrt(8) / pip) if (atr15 and pip) else None
        min_room = float(pc.get("min_room_pips", 40))
        chk("Ruimte in 2 uur",
            room_pips is not None and room_pips >= min_room - 1e-9,
            (f"verwachte beweging ±{room_pips:.0f} pips (ATR 15M × √8); "
             f"minimaal {min_room:g} pips nodig")
            if room_pips is not None else "geen ATR-data op 15M")

        step_pips = [float(x) for x in (pc.get("targets_pips") or [20, 40, 60])]
        exc_pips = float(pc.get("exception_target_pips", 100))
        exc_room = float(pc.get("exception_room_pips", 125))
        d4 = ctx["trends"].get("4H", (None, ""))[0]
        want_dir = "up" if side == "long" else "down"
        trend_ok = d4 == want_dir
        chosen = []
        if room_pips is not None:
            chosen = sorted(p for p in step_pips if p <= room_pips + 1e-9)
            if (room_pips >= exc_room - 1e-9 and trend_ok
                    and all(abs(exc_pips - p) > 1e-9 for p in chosen)):
                chosen.append(exc_pips)
                chosen.sort()
        if len(chosen) >= 2:
            detail = ("gekozen: " + " / ".join(f"{p:g}" for p in chosen) + " pips"
                      + (f" (inclusief uitzondering {exc_pips:g} pips: extra ruimte en "
                         f"4H-trend bevestigt)" if exc_pips in chosen else ""))
        else:
            detail = "te weinig ruimte voor 2 doelen"
        chk("Doelen binnen de verwachte beweging", len(chosen) >= 2, detail)

        risk_pips = (risk / pip) if (pip and risk > 0) else 0.0
        targets = []
        if pip and risk_pips > 0 and len(chosen) >= 2:
            pcts = _split_pcts(len(chosen))
            for i, p in enumerate(chosen):
                price = entry + p * pip if side == "long" else entry - p * pip
                rr_i = p / risk_pips
                targets.append({
                    "label": f"TP{i + 1}",
                    "pips": int(p) if float(p).is_integer() else p,
                    "price": price,
                    "pct": pcts[i],
                    "rr": round(rr_i, 2),
                    "rr_raw": rr_i,
                })

        min_last = float(pc.get("min_last_rr", 1.0))
        if targets:
            last = targets[-1]
            chk(f"Laatste doel geeft minstens 1:{min_last:g}",
                last["rr_raw"] >= min_last - 1e-9,
                f"{last['label']} {engine.fmt_price(last['price'], inst)} = {last['pips']} pips "
                f"= 1:{last['rr_raw']:.2f} bij een stop van {risk_pips:.1f} pips")
            prices = [t["price"] for t in targets]
            strict = (all(prices[i] < prices[i + 1] for i in range(len(prices) - 1))
                      if side == "long"
                      else all(prices[i] > prices[i + 1] for i in range(len(prices) - 1)))
            chk("Doelen kloppen ten opzichte van de entry", strict,
                f"stop {engine.fmt_price(sl, inst)} ({risk_pips:.1f} pips) · "
                + " / ".join(f"{t['label']} {engine.fmt_price(t['price'], inst)}" for t in targets))
        else:
            chk("Laatste doel geeft minstens 1:1", False, "geen geldige doelen")

        sizing = risk_mod.position_size(inst, entry, risk, account, risk_pct) if risk > 0 else None
        if sizing:
            chk("Positiegrootte past binnen het risicolimiet", sizing["ok"],
                f"{sizing['lots']} lot, risico ${sizing['risk_usd']:.0f} "
                f"({risk_pct:.1f}% van ${account:,.0f})")
        else:
            chk("Positiegrootte past binnen het risicolimiet", False, "grootte niet te berekenen")

        plan_targets = [{"label": t["label"], "pips": t["pips"], "price": t["price"],
                         "pct": t["pct"], "rr": t["rr"]} for t in targets]
        plan = {
            "mode": "pips",
            "targets": plan_targets,
            "expiry_hours": int(pc.get("expiry_hours", 2)),
            "stop_atr_mult": float(pc.get("stop_atr_mult", 1.0)),
            "min_quality_score": int(pc.get("min_quality_score", 90)),
        }
        if plan_targets:
            plan["text"] = ("Pip-doelen " + " / ".join(str(t["pips"]) for t in plan_targets)
                            + " pips: bij elk doel deelwinst en stop naar entry of het vorige "
                            + f"doel; geldig {plan['expiry_hours']} uur.")
        else:
            plan["text"] = "Pip-scalp: geen doelen binnen de verwachte beweging."

        tp_list = [t["price"] for t in plan_targets]
        rr_list = [t["rr"] for t in plan_targets]
        if sizing:
            summary = (f"Stop {engine.fmt_price(sl, inst)} ({risk_pips:.1f} pips), "
                       + ", ".join(f"{t['label']} {engine.fmt_price(t['price'], inst)} "
                                   f"(+{t['pips']} pips, 1:{t['rr']:.2f})" for t in plan_targets)
                       + f", risico {risk_pct:.1f}% (${sizing['risk_usd']:.0f} bij "
                       + f"{sizing['lots']} lot).")
        else:
            summary = "Risico niet te berekenen."

        return {
            "name": NAME, "role": ROLE,
            "status": "ok" if ok else "veto",
            "ok": ok,
            "tp1": tp_list[0] if len(tp_list) > 0 else None,
            "tp2": tp_list[1] if len(tp_list) > 1 else None,
            "tp3": tp_list[2] if len(tp_list) > 2 else None,
            "tp4": tp_list[3] if len(tp_list) > 3 else None,
            "rr": rr_list[0] if len(rr_list) > 0 else 0.0,
            "rr_tp2": rr_list[1] if len(rr_list) > 1 else None,
            "rr_tp3": rr_list[2] if len(rr_list) > 2 else None,
            "rr_tp4": rr_list[3] if len(rr_list) > 3 else None,
            "last_rr": round(rr_list[-1], 2) if rr_list else 0.0,
            "pip_size": pip,
            "targets_pips": [t["pips"] for t in plan_targets],
            "targets": plan_targets,
            "sizing": sizing,
            "plan": plan,
            "checks": checks,
            "summary": summary,
        }

    # ---------- swing / intraday / scalp: vaste R-doelen ----------
    tp1_r = float(mgmt["tp1_r"])
    tp2_r = float(mgmt["tp2_r"])
    tp1 = entry + tp1_r * risk if side == "long" else entry - tp1_r * risk
    tp2 = entry + tp2_r * risk if side == "long" else entry - tp2_r * risk
    rr1 = abs(tp1 - entry) / risk if risk > 0 else 0.0
    rr2 = abs(tp2 - entry) / risk if risk > 0 else 0.0

    chk(f"Risk:reward TP1 ≥ 1:{min_rr:g}", rr1 >= min_rr - 1e-9,
        f"TP1 {engine.fmt_price(tp1, inst)} = {rr1:.1f}R; TP2 {engine.fmt_price(tp2, inst)} = {rr2:.1f}R")

    sizing = risk_mod.position_size(inst, entry, risk, account, risk_pct)
    if sizing:
        chk("Positiegrootte past binnen het risicolimiet", sizing["ok"],
            f"{sizing['lots']} lot, risico ${sizing['risk_usd']:.0f} "
            f"({risk_pct:.1f}% van ${account:,.0f})")
    else:
        chk("Positiegrootte past binnen het risicolimiet", False, "grootte niet te berekenen")

    plan = {
        "be_trigger_r": float(mgmt["be_trigger_r"]),
        "structure_trigger_r": float(mgmt["structure_trigger_r"]),
        "tp1_r": tp1_r,
        "tp2_r": tp2_r,
        "tp1_partial_pct": int(mgmt["tp1_partial_pct"]),
        "tp1_lock_r": float(mgmt["tp1_lock_r"]),
        "trail_atr": float(mgmt["trail_atr"]),
        "swing_buffer_atr": float(mgmt["swing_buffer_atr"]),
    }

    summary = (
        f"Stop {engine.fmt_price(sl, inst)}, TP1 {engine.fmt_price(tp1, inst)} (1:{rr1:.0f}), "
        f"TP2 {engine.fmt_price(tp2, inst)} (1:{rr2:.1f}), risico {risk_pct:.1f}% "
        f"(${sizing['risk_usd']:.0f} bij {sizing['lots']} lot)."
        if sizing else "Risico niet te berekenen."
    )

    return {
        "name": NAME, "role": ROLE,
        "status": "ok" if ok else "veto",
        "ok": ok,
        "tp1": tp1, "tp2": tp2,
        "rr": round(rr1, 2), "rr_tp2": round(rr2, 2),
        "sizing": sizing,
        "plan": plan,
        "checks": checks,
        "summary": summary,
    }
