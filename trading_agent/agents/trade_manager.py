"""Agent 5 - Trade Manager: bewaakt open posities en verplaatst de stop-loss.

Beschermingsniveaus zijn adaptief (geen vaste pips), op basis van R, ATR en
marktstructuur:
  1. Break-even: bij +1,0R winst gaat de stop naar de entry.
  2. Structuurbeveiliging: vanaf +0,5R mag de stop naar de laatste swingbodem
     of -top plus 0,5×ATR buffer, maar alleen als dat winst vastlegt.
  3. TP1 op 2R: 50% deelwinst en de stop naar entry +0,5R.
  4. Trailing na TP1: stop volgt prijs en structuur met 1,5×ATR afstand,
     op weg naar TP2 op 3R.
Pip-scalp: vaste pip-doelen (20/40/60, 100 als uitzondering) met deelwinsten;
na het eerste doel gaat de stop naar entry, daarna naar het vorige doel.
Ook hier gaat de stop nooit terug. Rekenkundige uitvoering zit in code.
"""
from datetime import datetime, timedelta, timezone

from .. import indicators as ind
from .. import sessions as sess_mod

NAME = "Trade-manager"
ROLE = "Open posities, break-even, winstbescherming, trailing"

DEFAULT_PLAN = {
    "be_trigger_r": 1.0,
    "structure_trigger_r": 0.5,
    "tp1_r": 2.0,
    "tp2_r": 3.0,
    "tp1_partial_pct": 50,
    "tp1_lock_r": 0.5,
    "trail_atr": 1.5,
    "swing_buffer_atr": 0.5,
}


def plan_text(plan=None):
    p = dict(plan or {})
    if p.get("text"):
        return p["text"]
    if p.get("mode") == "pips":
        tg = p.get("targets") or []
        if tg:
            return ("Pip-doelen " + " / ".join(str(t["pips"]) for t in tg)
                    + " pips: bij elk doel deelwinst en stop naar entry of het vorige doel; "
                    + f"geldig {p.get('expiry_hours', 2)} uur.")
    q = dict(DEFAULT_PLAN)
    q.update(p)
    return (f"Break-even bij +{q['be_trigger_r']:g}R · {q['tp1_partial_pct']}% deelwinst op TP1 "
            f"({q['tp1_r']:g}R) met stop naar +{q['tp1_lock_r']:g}R · daarna trailing "
            f"{q['trail_atr']:g}×ATR tot TP2 ({q['tp2_r']:g}R)")


def r_multiple(sig, price):
    risk = sig["risk"]
    if not risk:
        return 0.0
    return (price - sig["entry"]) / risk if sig["side"] == "long" else (sig["entry"] - price) / risk


def _utc(value):
    """Zet een tijdstip om naar een tijdzone-bewuste datetime in UTC."""
    dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _range_since(candles, since, price, strict=False):
    """Laagste low en hoogste high sinds de vorige controle, plus de huidige prijs.

    Zo wordt een stop of doel ook gezien als de prijs er tussen twee scans door
    schoot en terugkwam (een 'wick'). Zonder nieuwe candles is het bereik gelijk
    aan de prijs. Bij de eerste controle (`strict`) tellen alleen candles die na
    het openen van het signaal zijn begonnen.
    """
    low = high = None
    if candles and since is not None:
        step = timedelta(0)
        if len(candles) >= 2 and candles[-1].get("t") and candles[-2].get("t"):
            step = candles[-1]["t"] - candles[-2]["t"]
        for c in candles:
            t = c.get("t")
            if t is None:
                continue
            if strict:
                if t < since:
                    continue
            elif t + step < since:
                continue
            low = c["l"] if low is None else min(low, c["l"])
            high = c["h"] if high is None else max(high, c["h"])
    if low is None:
        return price, price
    return min(low, price), max(high, price)


def _bars_since(candles, since, strict=False):
    """Candles die (deels) na `since` liggen, op tijd gesorteerd."""
    if not candles or since is None:
        return []
    step = timedelta(0)
    if len(candles) >= 2 and candles[-1].get("t") and candles[-2].get("t"):
        step = candles[-1]["t"] - candles[-2]["t"]
        if step <= timedelta(0):
            step = timedelta(0)
    earliest = datetime.min.replace(tzinfo=timezone.utc)
    out = []
    for c in sorted(candles, key=lambda x: x.get("t") or earliest):
        t = c.get("t")
        if t is None:
            continue
        if strict:
            if t < since:
                continue
        elif step:
            if t + step <= since:
                continue
        elif t < since:
            continue
        out.append(c)
    return out


def _pick_range_candles(raw, since):
    """Kies de fijnste ruwe timeframe (5M/15M/30M/1H) die sinds `since` teruggaat."""
    if not raw or since is None:
        return []
    for key in ("5m", "15m", "30m", "1h"):
        bars = raw.get(key) or []
        if not bars:
            continue
        try:
            first_t = _utc(bars[0].get("t"))
        except (TypeError, ValueError):
            continue
        if first_t <= since:
            return bars
    for key in ("1h", "30m", "15m", "5m"):
        bars = raw.get(key) or []
        if bars:
            return bars
    return []


def _last_open_since(stamp, kind, lookback_hours=4):
    """Tijdstip in gesloten markt: schuif terug naar de laatste open minuut.

    Oude scans werkten `last_checked_at` bij terwijl de markt dicht was. Zo'n
    tijdstip ligt na de laatste echte controle. We kijken daarom terug tot de
    laatste open minuut, met een marge van enkele uren.
    """
    if kind == "crypto":
        return stamp
    try:
        if sess_mod.session_info(stamp, kind)["market_open"]:
            return stamp
    except Exception:
        return stamp
    t = stamp
    for _ in range(7 * 24 * 4):  # stappen van 15 minuten, maximaal 7 dagen terug
        t -= timedelta(minutes=15)
        if sess_mod.session_info(t, kind)["market_open"]:
            return t - timedelta(hours=lookback_hours)
    return stamp


def _stop_fill(bars, side, sl, price):
    """Vulprijs van de eerste stop-aanraking, of None.

    Bij een gap door de stop vullen we op de openingsprijs van de candle
    (slechter dan de stop), niet op de stop zelf.
    """
    for b in bars or []:
        if side == "long" and b["l"] <= sl:
            return b["o"] if b["o"] < sl else sl
        if side == "short" and b["h"] >= sl:
            return b["o"] if b["o"] > sl else sl
    if side == "long" and price <= sl:
        return price if price < sl else sl
    if side == "short" and price >= sl:
        return price if price > sl else sl
    return None


def _first_exit(bars, side, sl, tp2, price):
    """Eerst geraakte uitstap in tijdsvolgorde: ('sl', vulprijs) of ('tp2', tp2)."""
    for b in bars or []:
        if side == "long":
            if b["l"] <= sl:
                return "sl", (b["o"] if b["o"] < sl else sl)
            if b["h"] >= tp2:
                return "tp2", tp2
        else:
            if b["h"] >= sl:
                return "sl", (b["o"] if b["o"] > sl else sl)
            if b["l"] <= tp2:
                return "tp2", tp2
    if side == "long":
        if price <= sl:
            return "sl", (price if price < sl else sl)
        if price >= tp2:
            return "tp2", tp2
    else:
        if price >= sl:
            return "sl", (price if price > sl else sl)
        if price <= tp2:
            return "tp2", tp2
    return None


def _log(sig, now, action, detail):
    sig.setdefault("management", []).append({
        "t": now.isoformat(), "action": action, "detail": detail, "sl": sig.get("current_sl"),
    })


def _swing_level(candles, side, atr_val, buffer_atr):
    highs, lows = ind.find_swings(candles, 2)
    if side == "long" and lows:
        return lows[-1]["price"] - buffer_atr * atr_val
    if side == "short" and highs:
        return highs[-1]["price"] + buffer_atr * atr_val
    return None


def _exit(sig, price, now, reason, plan):
    side = sig["side"]
    r_exit = r_multiple(sig, price)
    part = float(plan.get("tp1_partial_pct", 50)) / 100.0
    tp1_r = float(plan.get("tp1_r", 2.0))
    if sig.get("tp1_hit"):
        realized = part * tp1_r + (1.0 - part) * r_exit
        label = f"deelwinst op TP1 + rest op {price:.6g} ({r_exit:+.2f}R)"
    else:
        realized = r_exit
        label = f"op {price:.6g} ({r_exit:+.2f}R)"

    if reason == "tp2":
        status = "WIN"
        exit_note = "TP2 geraakt"
    elif reason == "sl":
        if realized > 0.05:
            status = "WIN"
            exit_note = "Stop geraakt met winstbescherming"
        elif realized < -0.05:
            status = "LOSS"
            exit_note = "Stop geraakt"
        else:
            status = "BE"
            exit_note = "Break-even stop geraakt"
    else:
        status = "EXPIRED"
        exit_note = "Tijd verstreken"

    sig["status"] = status
    sig["close_price"] = price
    sig["closed_at"] = now.isoformat()
    sig["r_result"] = round(realized, 2)
    sig["exit_reason"] = exit_note
    _log(sig, now, "Gesloten: " + exit_note, f"Resultaat {realized:+.2f}R — {label}")
    return sig


def _exit_pips(sig, price, now, reason, plan):
    """Sluit een pip-scalp-positie af en berekent het gewogen resultaat in R."""
    targets = plan.get("targets") or []
    hit = sig.setdefault("hit_targets", [])
    partials = sig.setdefault("partials", [])
    r_exit = r_multiple(sig, price)

    if reason == "target":
        last = targets[-1]
        for tgt in targets:
            if tgt["label"] not in hit:
                hit.append(tgt["label"])
                partials.append({"label": tgt["label"], "pips": tgt["pips"],
                                 "price": tgt["price"], "pct": tgt["pct"],
                                 "rr": tgt["rr"], "t": now.isoformat()})
        realized = sum(float(t["pct"]) / 100.0 * float(t["rr"]) for t in targets)
        status = "WIN"
        exit_note = f"{last['label']} geraakt (laatste doel, +{last['pips']} pips)"
        label = "laatste doel"
    else:
        pct_done = sum(float(t["pct"]) for t in targets if t["label"] in hit) / 100.0
        part_r = sum(float(t["pct"]) / 100.0 * float(t["rr"]) for t in targets if t["label"] in hit)
        realized = part_r + (1.0 - pct_done) * r_exit
        if reason == "sl":
            if realized > 0.05:
                status, exit_note = "WIN", "Stop geraakt met winstbescherming"
            elif realized < -0.05:
                status, exit_note = "LOSS", "Stop geraakt"
            else:
                status, exit_note = "BE", "Break-even stop geraakt"
        else:
            status, exit_note = "EXPIRED", "Tijd verstreken"
        label = f"op {price:.6g} ({r_exit:+.2f}R)"

    sig["tp1_hit"] = bool(hit)
    sig["status"] = status
    sig["close_price"] = price
    sig["closed_at"] = now.isoformat()
    sig["r_result"] = round(realized, 2)
    sig["exit_reason"] = exit_note
    _log(sig, now, "Gesloten: " + exit_note, f"Resultaat {realized:+.2f}R — {label}")
    return sig


def _update_pips(sig, price, now, plan, bars=None):
    """Trade Manager voor pip-scalp: deelwinsten op de pip-doelen, stop schuift mee."""
    if sig.get("status") != "OPEN":
        return sig
    bars = bars or []
    if bars:
        low = min(min(b["l"] for b in bars), price)
        high = max(max(b["h"] for b in bars), price)
    else:
        low = high = price
    side = sig["side"]
    entry = sig["entry"]
    targets = plan.get("targets") or []
    if not targets:
        return sig
    sig.setdefault("current_sl", sig["sl"])
    sig.setdefault("tp1_hit", False)
    sig.setdefault("hit_targets", [])
    sig.setdefault("partials", [])
    sig.setdefault("management", [])

    sl = sig["current_sl"]
    final = targets[-1]
    stop_px = _stop_fill(bars, side, sl, price)
    final_hit = high >= final["price"] if side == "long" else low <= final["price"]

    # 1. Beschermende stop of laatste doel
    if stop_px is not None:
        return _exit_pips(sig, stop_px, now, "sl", plan)
    if final_hit:
        return _exit_pips(sig, final["price"], now, "target", plan)

    # 2. Deelwinsten op de tussenliggende doelen; stop schuift mee
    for i, tgt in enumerate(targets[:-1]):
        lbl = tgt["label"]
        if lbl in sig["hit_targets"]:
            continue
        reached = high >= tgt["price"] if side == "long" else low <= tgt["price"]
        if not reached:
            break
        sig["hit_targets"].append(lbl)
        sig["tp1_hit"] = True
        sig["partials"].append({"label": lbl, "pips": tgt["pips"], "price": tgt["price"],
                                "pct": tgt["pct"], "rr": tgt["rr"], "t": now.isoformat()})
        if i == 0:
            new_sl = entry
            note = f"stop naar entry (break-even) {new_sl:.6g}"
        else:
            new_sl = targets[i - 1]["price"]
            note = f"stop naar {targets[i - 1]['label']} {new_sl:.6g}"
        if ((side == "long" and new_sl > sig["current_sl"])
                or (side == "short" and new_sl < sig["current_sl"])):
            sig["current_sl"] = new_sl
        _log(sig, now, f"Deelwinst op {lbl}",
             f"{tgt['pct']}% verkocht op {lbl} (+{tgt['pips']} pips, {tgt['price']:.6g}, "
             f"1:{tgt['rr']:.2f}); {note}")

    # 3. Geldigheid verlopen (maximaal 2 uur)
    expires = datetime.fromisoformat(sig["expires_at"])
    if now >= expires:
        return _exit_pips(sig, price, now, "expiry", plan)
    return sig


def update_signal(sig, price, now, candles, atr_val, cfg=None, raw=None):
    """Werkt een open paper-signaal bij met de Trade Manager-regels.

    `raw` (optioneel) is de volledige ruwe koersdata; daarmee kijken we met de
    fijnste candles (5M/15M/30M/1H) sinds de vorige controle, ook binnen een
    lopende candle.
    """
    if sig.get("status") != "OPEN":
        return sig
    side = sig["side"]
    entry = sig["entry"]
    risk = sig["risk"]
    plan = dict(DEFAULT_PLAN)
    plan.update(sig.get("plan") or {})
    if cfg and cfg.get("management"):
        for k, v in cfg["management"].items():
            plan.setdefault(k, v)

    # Bereik sinds de vorige controle: vangt ook een stop of doel dat tussen
    # twee scans werd geraakt en daarna terugkwam. Gebruik de fijnste ruwe
    # candles, zodat een beweging binnen een lopende candle niet wordt gemist.
    stamp = sig.get("last_checked_at") or sig.get("opened_at")
    since = None
    if stamp:
        try:
            since = _utc(stamp)
        except (TypeError, ValueError):
            since = None
    first_check = not sig.get("last_checked_at")
    if since is not None and not first_check:
        since = _last_open_since(since, sig.get("kind", "forex"))
    range_src = _pick_range_candles(raw, since) if raw else candles
    if not range_src:
        range_src = candles
    bars = _bars_since(range_src, since, strict=first_check)
    if bars:
        low = min(min(b["l"] for b in bars), price)
        high = max(max(b["h"] for b in bars), price)
    else:
        low = high = price
    sig["last_checked_at"] = now.isoformat()

    if plan.get("mode") == "pips":
        return _update_pips(sig, price, now, plan, bars)

    if "tp1" not in sig:
        sig["tp1"] = sig.get("tp", entry + plan["tp1_r"] * risk if side == "long"
                             else entry - plan["tp1_r"] * risk)
    if "tp2" not in sig:
        sig["tp2"] = (entry + plan["tp2_r"] * risk if side == "long"
                      else entry - plan["tp2_r"] * risk)
    sig.setdefault("current_sl", sig["sl"])
    sig.setdefault("tp1_hit", False)
    sig.setdefault("management", [])

    sl = sig["current_sl"]
    tp1, tp2 = sig["tp1"], sig["tp2"]

    # 1. Uitstappen: beschermende stop of TP2, in tijdsvolgorde.
    #    Een gap door de stop vult op de openingsprijs van de candle (slechter).
    hit = _first_exit(bars, side, sl, tp2, price)
    if hit is not None:
        reason, fill = hit
        return _exit(sig, fill, now, reason, plan)

    # 2. Deelwinst op TP1 + winstlock
    hit_tp1 = high >= tp1 if side == "long" else low <= tp1
    if not sig["tp1_hit"] and hit_tp1:
        sig["tp1_hit"] = True
        sig["tp1_at"] = now.isoformat()
        lock = (entry + plan["tp1_lock_r"] * risk if side == "long"
                else entry - plan["tp1_lock_r"] * risk)
        if (side == "long" and lock > sl) or (side == "short" and lock < sl):
            sig["current_sl"] = lock
            sl = lock
        _log(sig, now, "Deelwinst op TP1",
             f"{plan['tp1_partial_pct']}% verkocht op TP1 ({plan['tp1_r']:g}R); stop naar "
             f"winstlock +{plan['tp1_lock_r']:g}R ({lock:.6g})")

    r_now = r_multiple(sig, price)

    # 3. Bescherming vóór TP1: break-even en structuur
    if not sig["tp1_hit"]:
        if r_now >= plan["be_trigger_r"]:
            be = entry
            if (side == "long" and be > sl) or (side == "short" and be < sl):
                sig["current_sl"] = be
                sl = be
                _log(sig, now, "Break-even",
                     f"Winst {r_now:+.2f}R ≥ {plan['be_trigger_r']:g}R; stop naar entry {be:.6g}")
        if r_now >= plan["structure_trigger_r"] and candles and atr_val:
            lvl = _swing_level(candles, side, atr_val, plan["swing_buffer_atr"])
            if lvl is not None:
                if side == "long" and entry < lvl < price - 0.25 * atr_val and lvl > sl:
                    sig["current_sl"] = lvl
                    sl = lvl
                    _log(sig, now, "Structuurbeveiliging",
                         f"Stop naar laatste swingbodem {lvl:.6g} "
                         f"({plan['swing_buffer_atr']:g}×ATR buffer)")
                elif side == "short" and price + 0.25 * atr_val < lvl < entry and lvl < sl:
                    sig["current_sl"] = lvl
                    sl = lvl
                    _log(sig, now, "Structuurbeveiliging",
                         f"Stop naar laatste swingtop {lvl:.6g} "
                         f"({plan['swing_buffer_atr']:g}×ATR buffer)")

    # 4. Trailing na TP1: ATR en structuur, nooit omlaag
    if sig["tp1_hit"] and candles and atr_val:
        cands = []
        if side == "long":
            cands.append(price - plan["trail_atr"] * atr_val)
        else:
            cands.append(price + plan["trail_atr"] * atr_val)
        lvl = _swing_level(candles, side, atr_val, plan["swing_buffer_atr"])
        if lvl is not None:
            cands.append(lvl)
        new_sl = sl
        for c in cands:
            if side == "long" and price - 0.5 * atr_val > c > new_sl:
                new_sl = c
            if side == "short" and price + 0.5 * atr_val < c < new_sl:
                new_sl = c
        if new_sl != sl:
            sig["current_sl"] = new_sl
            sl = new_sl
            _log(sig, now, "Trailing",
                 f"Stop naar {new_sl:.6g} ({plan['trail_atr']:g}×ATR / structuur, "
                 f"prijs {price:.6g})")

    # 5. Geldigheid verlopen
    expires = datetime.fromisoformat(sig["expires_at"])
    if now >= expires:
        return _exit(sig, price, now, "expiry", plan)

    return sig
