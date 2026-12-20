"""Risicobeheer: lotgrootte en minimaal startkapitaal."""
import math


def value_per_unit(inst, price):
    """Waarde in USD van $1 prijsbeweging per 0,01 lot."""
    v = inst["value_per_unit_per_001lot"]
    if inst.get("invert_value"):
        return v / price
    return v


def position_size(inst, price, stop_distance, account, risk_pct):
    """Grootste lotgrootte (stap 0,01) waarbij het verlies <= risicopct is."""
    risk_amount = account * risk_pct / 100.0
    per_001 = stop_distance * value_per_unit(inst, price)
    if per_001 <= 0:
        return None
    units = int(math.floor(risk_amount / per_001 + 1e-9))  # aantal 0,01 lots
    lots = units / 100.0
    actual_risk = units * per_001
    min_account = per_001 / (risk_pct / 100.0)
    return {
        "lots": round(lots, 2),
        "units_001": units,
        "risk_usd": round(actual_risk, 2),
        "risk_amount_usd": round(risk_amount, 2),
        "risk_per_001lot_usd": round(per_001, 4),
        "ok": units >= 1,
        "min_account_usd": round(min_account, 2),
    }


def pip_size(inst):
    """Pipgrootte in prijs-eenheden voor pip-scalp (forex en goud)."""
    sym = inst.get("symbol", "")
    if inst.get("kind") == "forex":
        return 0.01 if sym.endswith("JPY") else 0.0001
    if inst.get("kind") == "metal":
        return 0.10
    return None
