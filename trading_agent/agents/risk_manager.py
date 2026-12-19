"""Agent 3 - Risk Manager: SL, TP1, TP2, RR, positiegrootte en beheerplan.

TP1 ligt op 2R (deelwinst + stop naar winstlock), TP2 op 3R (runner met trailing).
De stop blijft voorbij de zone met buffer. Risico per trade is nooit meer dan
het ingestelde percentage van de rekening.
"""
from .. import engine
from .. import risk as risk_mod

NAME = "Risk-manager"
ROLE = "SL, TP1, TP2, RR, risico, beheerplan"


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
