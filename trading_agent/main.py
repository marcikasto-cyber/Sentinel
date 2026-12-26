"""Sentinel - startpunt. Commando's: scan, watch."""
import argparse
import json
import os
import shutil
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from . import data as data_mod
from . import engine
from . import gates
from . import news as news_mod
from . import reliability
from . import report
from . import risk as risk_mod
from . import sessions as sess_mod
from .agents import orchestrator
from .agents import trade_manager

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "out")
FILES_DIR = os.path.join(ROOT, "files")
STATE_PATH = os.environ.get("SENTINEL_STATE") or os.path.join(OUT_DIR, "state.json")
SETUP_HOURS = {"SWING": 120, "INTRADAY": 24, "SCALP": 4, "PIPSCALP": 2}
ENTRY_TF = {"SWING": "4H", "INTRADAY": "1H", "SCALP": "5M", "PIPSCALP": "5M"}


def load_cfg():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")) as fh:
        return json.load(fh)


def load_state():
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH) as fh:
                return json.load(fh)
        except Exception:
            pass
    return {"signals": []}


def save_state(state):
    os.makedirs(os.path.dirname(STATE_PATH) or OUT_DIR, exist_ok=True)
    state["signals"] = state["signals"][-300:]
    with open(STATE_PATH, "w") as fh:
        json.dump(state, fh, indent=1, ensure_ascii=False)


def parse_at(value):
    if not value:
        return datetime.now(timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def update_open_signals(state, ctx_by_symbol, cfg, now):
    """Trade Manager (Agent 5): bewaakt elke open paper-positie."""
    for sig in state["signals"]:
        if sig.get("status") != "OPEN":
            continue
        ctx = ctx_by_symbol.get(sig["symbol"])
        if not ctx:
            continue
        tfn = ENTRY_TF.get(sig.get("type"), "1H")
        candles = ctx["tf"][tfn]["candles"]
        atr_val = ctx["tf"][tfn]["atr"]
        trade_manager.update_signal(sig, ctx["price"], now, candles, atr_val, cfg, raw=ctx.get("raw"))


def _stats_block(closed):
    wins = sum(1 for s in closed if s["status"] == "WIN")
    losses = sum(1 for s in closed if s["status"] == "LOSS")
    be = sum(1 for s in closed if s["status"] == "BE")
    expires = sum(1 for s in closed if s["status"] == "EXPIRED")
    total_r = round(sum(s.get("r_result") or 0 for s in closed), 2)
    decided = wins + losses
    return {
        "closed": len(closed), "wins": wins, "losses": losses, "be": be, "expired": expires,
        "win_rate": round(100.0 * wins / decided, 1) if decided else None,
        "total_r": total_r,
        "avg_r": round(total_r / len(closed), 2) if closed else None,
    }


def stats_of(state):
    """Statistieken: alles (historie blijft) én zonder onbetrouwbare trades."""
    closed = [s for s in state["signals"] if s["status"] in ("WIN", "LOSS", "BE", "EXPIRED")]
    reliable_closed = []
    unreliable_closed = []
    for s in closed:
        bad, _ = reliability.is_unreliable(s)
        (unreliable_closed if bad else reliable_closed).append(s)
    all_stats = _stats_block(closed)
    rel_stats = _stats_block(reliable_closed)
    all_stats["open"] = sum(1 for s in state["signals"] if s["status"] == "OPEN")
    all_stats["unreliable"] = {
        "closed": len(unreliable_closed),
        "total_r": round(sum(s.get("r_result") or 0 for s in unreliable_closed), 2),
    }
    all_stats["without_unreliable"] = rel_stats
    return all_stats


def daily_r(state, now):
    """Som van de resultaten (in R) van signalen die vandaag (UTC) zijn gesloten."""
    total = 0.0
    for s in state["signals"]:
        if s.get("status") not in ("WIN", "LOSS", "BE", "EXPIRED"):
            continue
        closed = s.get("closed_at")
        if not closed:
            continue
        try:
            closed_date = datetime.fromisoformat(closed).astimezone(timezone.utc).date()
        except (TypeError, ValueError):
            continue
        if closed_date == now.date():
            total += float(s.get("r_result") or 0.0)
    return round(total, 2)


def open_same_style(state, symbol, style):
    """Open signaal op hetzelfde instrument met dezelfde stijl, of None."""
    return next((s for s in state["signals"] if s["symbol"] == symbol
                 and s["status"] == "OPEN" and s.get("type") == style), None)


def _notify_telegram(text):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        return
    try:
        body = json.dumps({"chat_id": chat, "text": text}).encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body,
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as exc:
        print(f"[telegram] verzenden mislukt: {exc}", file=sys.stderr)


def run_scan(cfg, now=None, notify=False, quiet=False):
    now = now or datetime.now(timezone.utc)
    os.makedirs(OUT_DIR, exist_ok=True)
    account = float(cfg["account_size_usd"])
    risk_pct = float(cfg["risk_per_trade_pct"])

    cal_events, cal_src = news_mod.load_calendar(cfg)
    cal_ok = bool(cal_events)
    fetched = data_mod.fetch_all(cfg["instruments"])

    state = load_state()
    reliability.annotate(state)

    analyses = []
    ctx_by_symbol = {}
    gate_by_symbol = {}
    for inst in cfg["instruments"]:
        sym = inst["symbol"]
        f = fetched[sym]
        if not f["ok"] or not f["raw"]["1h"] or not f["raw"]["1d"]:
            analyses.append({"symbol": sym, "name": inst["name"], "kind": inst["kind"], "ok": False,
                             "error": f.get("error", "geen data"), "status": "GEEN DATA",
                             "verdict": "NO TRADE", "status_kind": "none",
                             "checks": [], "agents": [], "signal": None})
            continue
        allowed, gate_reason, gate_info = gates.trading_allowed(inst, f["raw"], now, cfg)
        gate_by_symbol[sym] = (allowed, gate_reason, gate_info)
        ns = news_mod.news_status(cal_events, inst["currencies"], now,
                                  int(cfg["news"]["blackout_minutes"]),
                                  bool(cfg["news"]["strict_if_unavailable"]),
                                  cal_src if cal_ok else "")
        a, ctx = orchestrator.analyze_symbol(inst, f["raw"], cfg, now, ns, account, risk_pct)
        a["ok"] = True
        a["_ns"] = ns
        a["_sess"] = ctx["sess"]
        a["gate"] = {
            "allowed": allowed, "reason": gate_reason,
            "data_age_min": round(gate_info["age_min"], 1) if gate_info.get("age_min") is not None else None,
            "price_tf": gate_info.get("price_tf"),
        }
        ctx_by_symbol[sym] = ctx
        analyses.append(a)

    # 1. Open posities bijwerken (Trade Manager): alleen bij open markt en verse data.
    updatable = {sym: ctx for sym, ctx in ctx_by_symbol.items()
                 if gate_by_symbol.get(sym, (False, "", {}))[0]}
    update_open_signals(state, updatable, cfg, now)

    # 1b. Dagresultaat is alleen informatie: het stopt geen nieuwe signalen.
    day_r = daily_r(state, now)

    # 2. Poorten en nieuwe signalen
    new_signals = []
    for a in analyses:
        if not a.get("ok"):
            continue
        sym = a["symbol"]
        inst = next(i for i in cfg["instruments"] if i["symbol"] == sym)
        ns = a.pop("_ns")
        sess = a.pop("_sess")
        a["generated_at"] = now.isoformat()

        open_sig = next((s for s in state["signals"] if s["symbol"] == sym and s["status"] == "OPEN"), None)
        if open_sig is not None:
            a["open_signal"] = open_sig

        # Poort: geen nieuwe signalen bij gesloten markt of oude koersdata.
        allowed, gate_reason, gate_info = gate_by_symbol.get(sym, (True, "", {}))
        if not allowed:
            if a.get("signal") or a.get("status_kind") == "signal":
                a["signal"] = None
                a["verdict"] = "NO TRADE"
                if gate_info.get("sess") and not gate_info["sess"]["market_open"]:
                    a["status"] = "MARKT GESLOTEN"
                    a["status_kind"] = "closed"
                else:
                    a["status"] = "GEEN TRADE: DATA TE OUD"
                    a["status_kind"] = "blocked"
                a["note"] = gate_reason
                a["reason"] = gate_reason
            elif gate_info.get("sess") and not gate_info["sess"]["market_open"]:
                if not a.get("reason"):
                    a["reason"] = gate_reason
            else:
                a["status"] = "DATA TE OUD"
                a["status_kind"] = "blocked"
                a["verdict"] = "NO TRADE"
                a["reason"] = gate_reason
                a["note"] = a.get("note") or gate_reason
            continue

        if a.get("signal") and a["status_kind"] == "signal":
            sig = a["signal"]
            # Een tweede signaal op hetzelfde instrument mag, maar alleen in een andere stijl.
            same_style = open_same_style(state, sym, sig["type"])
            sizing = risk_mod.position_size(inst, sig["entry"], sig["risk"], account, risk_pct)
            a["sizing"] = sizing
            if same_style is not None:
                a["signal"] = None
                a["status"], a["status_kind"], a["verdict"] = "LOOPT AL (ZELFDE STIJL)", "open", "NO TRADE"
                a["note"] = (f"Er loopt al een {sig['type']}-signaal op dit instrument. "
                             f"Een tweede signaal mag, maar dan in een andere stijl.")
            elif not sizing["ok"]:
                a["candidate"] = sig
                a["signal"] = None
                a["status"], a["status_kind"], a["verdict"] = "GEEN SIGNAAL: REKENING TE KLEIN", "blocked", "NO TRADE"
                a["note"] = (f"Bij een stop van {engine.fmt_price(sig['risk'], inst)} is minimaal "
                             f"${sizing['min_account_usd']:,.0f} nodig voor {risk_pct}% risico met 0,01 lot.")
            else:
                rec = {
                    "id": f"{sym}-{int(now.timestamp())}",
                    "symbol": sym, "name": inst["name"], "kind": inst["kind"],
                    "side": sig["side"], "type": sig["type"],
                    "verdict": a["verdict"],
                    "entry": sig["entry"], "sl": sig["sl"], "tp": sig["tp1"],
                    "tp1": sig["tp1"], "tp2": sig["tp2"],
                    "tp3": sig.get("tp3"), "tp4": sig.get("tp4"),
                    "risk": sig["risk"], "rr": sig["rr"], "rr_tp2": sig.get("rr_tp2"),
                    "rr_tp3": sig.get("rr_tp3"), "rr_tp4": sig.get("rr_tp4"),
                    "targets_pips": sig.get("targets_pips"), "pip_size": sig.get("pip_size"),
                    "min_quality": sig.get("min_quality"),
                    "quality": sig.get("quality"),
                    "current_sl": sig["sl"], "tp1_hit": False, "management": [],
                    "plan": sig.get("plan"), "review_warnings": sig.get("review_warnings", []),
                    "lot": sizing["lots"], "risk_usd": sizing["risk_usd"],
                    "risk_pct": risk_pct, "account": account,
                    "opened_at": now.isoformat(),
                    "data_age_min": (round(gate_info["age_min"], 1)
                                     if gate_info.get("age_min") is not None else None),
                    "price_time": (gate_info["price_t"].isoformat()
                                   if gate_info.get("price_t") else None),
                    "expires_at": (now + timedelta(hours=float(
                        (cfg.get("pipscalp") or {}).get("expiry_hours", SETUP_HOURS[sig["type"]])
                        if sig["type"] == "PIPSCALP" else SETUP_HOURS[sig["type"]]))).isoformat(),
                    "status": "OPEN", "close_price": None, "closed_at": None, "r_result": None,
                    "patterns": sig["patterns"],
                    "zone": {"top": sig["zone"]["top"], "bottom": sig["zone"]["bottom"],
                             "touches": sig["zone"]["touches"]},
                    "fib_confluence": sig.get("fib_confluence"),
                    "session": ", ".join(sess["active"]) or "geen",
                    "killzone": sess["killzone"],
                    "news_next": ns["next"]["time"].isoformat() if ns.get("next") else None,
                }
                state["signals"].append(rec)
                new_signals.append(rec)
                a["signal"] = rec

    stats = stats_of(state)
    save_state(state)

    result = {
        "generated_at": now.isoformat(),
        "session": sess_mod.session_info(now, "forex"),
        "news": {"source": cal_src, "available": cal_ok},
        "account": account, "risk_pct": risk_pct,
        "daily": {"r_today": day_r},
        "instruments": analyses, "signals": state["signals"], "stats": stats,
        "new_signals": [s["id"] for s in new_signals],
    }
    with open(os.path.join(OUT_DIR, "latest.json"), "w") as fh:
        json.dump(result, fh, indent=1, ensure_ascii=False, default=str)

    md = report.build_markdown(result, cfg)
    with open(os.path.join(OUT_DIR, "signalen.md"), "w") as fh:
        fh.write(md)
    html = report.build_html(result, cfg)
    with open(os.path.join(OUT_DIR, "dashboard.html"), "w") as fh:
        fh.write(html)

    # kopieen voor de chat (files/ is zichtbaar voor de gebruiker)
    os.makedirs(FILES_DIR, exist_ok=True)
    shutil.copyfile(os.path.join(OUT_DIR, "dashboard.html"), os.path.join(FILES_DIR, "signalen-dashboard.html"))
    shutil.copyfile(os.path.join(OUT_DIR, "signalen.md"), os.path.join(FILES_DIR, "signalen.md"))

    if notify and new_signals:
        lines = []
        for s in new_signals:
            tps = f"TP1 {s['tp1']:.5g} | TP2 {s['tp2']:.5g}"
            if s.get("tp3") is not None:
                tps += f" | TP3 {s['tp3']:.5g}"
            if s.get("tp4") is not None:
                tps += f" | TP4 {s['tp4']:.5g}"
            lines.append(f"SIGNAAL {s['symbol']} {s.get('verdict', s['side'].upper())} ({s['type']}) | "
                         f"entry {s['entry']:.5g} | SL {s['sl']:.5g} | {tps} | "
                         f"kwaliteit {s.get('quality')}/100 | "
                         f"{s['lot']} lot | risico ${s['risk_usd']}")
        _notify_telegram("\n".join(lines))

    if not quiet:
        print(report.build_console(result))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog="sentinel", description="Sentinel handelsagent")
    sub = parser.add_subparsers(dest="cmd")
    sc = sub.add_parser("scan", help="eenmalige scan en signaalcheck")
    sc.add_argument("--at", help="tijdstip in UTC, bv. 2026-12-17T08:30:00Z (replay)")
    sc.add_argument("--notify", action="store_true", help="nieuwe signalen naar Telegram sturen")
    wa = sub.add_parser("watch", help="blijf scannen, bv. elke 5 minuten")
    wa.add_argument("--interval", type=int, default=300, help="seconden tussen scans")
    wa.add_argument("--notify", action="store_true")
    args = parser.parse_args(argv)
    cfg = load_cfg()
    if args.cmd == "watch":
        while True:
            try:
                run_scan(cfg, notify=args.notify)
            except Exception as exc:
                print(f"[watch] fout: {exc}", file=sys.stderr)
            time.sleep(max(30, args.interval))
        return 0
    run_scan(cfg, now=parse_at(getattr(args, "at", None)), notify=getattr(args, "notify", False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
