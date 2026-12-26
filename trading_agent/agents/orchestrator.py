"""SENTINEL - de orkestrator. Coördineert de vijf agentrollen tot één eindoordeel.

Eindoordeel SENTINEL: BUY / SELL / NO TRADE, met onderbouwde entry, SL, TP1,
TP2, handelsstijl en kwaliteitsscore. De markt bepaalt de stijl: alle vier de
stijlen (swing, intraday, scalp en pip-scalp) worden onderzocht en alleen een
complete, hoogwaardige setup haalt het. De Independent Reviewer heeft vetorecht.
"""
from .. import engine
from . import context
from . import entry_specialist
from . import market_analyst
from . import reviewer
from . import risk_manager
from . import trade_manager

STYLE_ORDER = {"SWING": 3, "INTRADAY": 2, "PIPSCALP": 1, "SCALP": 0}
STYLE_LABEL = entry_specialist.STYLE_LABEL


def _rows(analyst, entry_row, risk_row, review_row, tm_row):
    return [
        {"name": market_analyst.NAME, "role": market_analyst.ROLE,
         "status": analyst["status"], "summary": analyst["summary"]},
        {"name": entry_specialist.NAME, "role": entry_specialist.ROLE,
         "status": entry_row[0], "summary": entry_row[1]},
        {"name": risk_manager.NAME, "role": risk_manager.ROLE,
         "status": risk_row[0], "summary": risk_row[1]},
        {"name": reviewer.NAME, "role": reviewer.ROLE,
         "status": review_row[0], "summary": review_row[1]},
        {"name": trade_manager.NAME, "role": trade_manager.ROLE,
         "status": tm_row[0], "summary": tm_row[1]},
    ]


def analyze_symbol(inst, raw, cfg, now, news_info, account, risk_pct):
    ctx = context.build(inst, raw, now)
    analyst = market_analyst.analyze(ctx)
    ideas = [entry_specialist.evaluate(ctx, s, cfg) for s in entry_specialist.STYLES]
    min_q = int(cfg.get("min_quality_score", 70))

    out = {
        "symbol": inst["symbol"], "name": inst["name"], "kind": inst["kind"],
        "price": ctx["price"], "change_pct": ctx["change_pct"],
        "data_note": inst.get("data_note", ""),
        "trends": {k: {"dir": ctx["trends"][k][0], "detail": ctx["trends"][k][1]}
                   for k in ("1D", "4H")},
        "trends_extra": {"1H": {"dir": analyst["dirs"]["1H"]}, "30M": {"dir": analyst["dirs"]["30M"]},
                         "15M": {"dir": analyst["dirs"]["15M"]}, "5M": {"dir": analyst["dirs"]["5M"]}},
        "spark": [c["c"] for c in raw["1h"][-48:]],
        "news": engine._news_view(news_info),
        "bias": ("long" if ctx["trends"]["1D"][0] == "up"
                 else "short" if ctx["trends"]["1D"][0] == "down" else None),
        "signal": None, "verdict": "NO TRADE",
        "status": "NO TRADE", "status_kind": "wait",
        "notes": [], "reason": "", "note": "",
        "analyst": analyst, "regime": analyst["regime"],
        "ideas": ideas, "candidates": [], "agents": [],
        "quality": None, "style": None, "entry_tf": None,
    }

    complete = [i for i in ideas if i["ok"]]
    qualified = sorted([i for i in complete
                        if i["quality"] >= int(i.get("min_quality", min_q))],
                       key=lambda i: (-i["quality"], -STYLE_ORDER.get(i["type"], 0)))

    tm_idle = ("idle", "Geen open positie om te beheren.")

    def finish(best_for_checks):
        out["checks"] = best_for_checks["checks"] if best_for_checks else []
        out["best_setup"] = ({"type": best_for_checks["type"], "side": best_for_checks["side"],
                              "stage": best_for_checks["stage"], "rank": best_for_checks["rank"],
                              "reason": best_for_checks["reason"], "checks": best_for_checks["checks"],
                              "quality": best_for_checks["quality"]}
                             if best_for_checks else None)
        return out, ctx

    # Markt dicht: geen enkele trade
    if not ctx["sess"]["market_open"]:
        best = entry_specialist.best_idea(ideas)
        reason_lbl = ctx["sess"].get("closed_reason") or "gesloten"
        out.update(status="MARKT GESLOTEN", status_kind="closed", verdict="NO TRADE")
        out["notes"].append("markt is dicht (" + reason_lbl + ")")
        out["reason"] = "markt is dicht (" + reason_lbl + ")"
        out["entry_tf"] = best["entry_tf"]
        out["style"] = best["type"]
        out["agents"] = _rows(analyst, ("idle", "Markt gesloten: geen setups beoordeeld."),
                              ("idle", "Geen risicobeoordeling nodig."),
                              ("idle", "Geen signaal om te controleren."), tm_idle)
        return finish(best)

    chosen = None
    vetoes = []
    risk_fails = []

    for idea in qualified:
        risk = risk_manager.assess(ctx, idea, cfg)
        if not risk["ok"]:
            risk_fails.append((idea, risk))
            continue
        rev = reviewer.review(ctx, idea, risk, news_info, cfg)
        out["candidates"].append({
            "type": idea["type"], "side": idea["side"], "quality": idea["quality"],
            "verdict": rev["verdict"], "objections": rev["objections"],
        })
        if rev["verdict"] == "APPROVE":
            chosen = (idea, risk, rev)
            break
        vetoes.append((idea, risk, rev))

    if chosen:
        idea, risk, rev = chosen
        sig = dict(idea["signal"])
        sig["setup_type"] = idea["type"]
        sig["type"] = idea["type"]
        sig["tp1"] = risk["tp1"]
        sig["tp2"] = risk["tp2"]
        sig["tp"] = risk["tp1"]          # oud veld blijft bruikbaar
        sig["rr"] = risk["rr"]
        sig["rr_tp2"] = risk["rr_tp2"]
        for key in ("tp3", "tp4", "rr_tp3", "rr_tp4", "pip_size", "targets_pips"):
            if risk.get(key) is not None:
                sig[key] = risk[key]
        sig["min_quality"] = int(idea.get("min_quality", min_q))
        sig["quality"] = idea["quality"]
        sig["quality_parts"] = idea["quality_parts"]
        sig["plan"] = risk["plan"]
        sig["review_warnings"] = rev["warnings"]
        sig["review_summary"] = rev["summary"]
        verdict = "BUY" if sig["side"] == "long" else "SELL"
        out["signal"] = sig
        out["verdict"] = verdict
        out["status"] = f"{verdict} · {STYLE_LABEL[idea['type']]}"
        out["status_kind"] = "signal"
        out["quality"] = idea["quality"]
        out["style"] = idea["type"]
        out["entry_tf"] = idea["entry_tf"]
        out["reason"] = idea["reason"]
        out["agents"] = _rows(
            analyst,
            ("ok", idea["reason"]),
            (risk["status"], risk["summary"]),
            (rev["status"], rev["summary"]),
            ("ok", "Plan klaar: " + trade_manager.plan_text(risk["plan"])),
        )
        return finish(idea)

    # Geen goedgekeurd signaal: bepaal de eerlijkste reden (NO TRADE)
    if vetoes:
        idea, risk, rev = vetoes[0]
        out.update(status="NO TRADE", status_kind="blocked", verdict="NO TRADE")
        out["style"] = idea["type"]
        out["entry_tf"] = idea["entry_tf"]
        out["quality"] = idea["quality"]
        out["reason"] = "Independent Reviewer houdt het signaal tegen: " + "; ".join(rev["objections"])
        out["agents"] = _rows(
            analyst,
            ("ok", idea["reason"]),
            (risk["status"], risk["summary"]),
            (rev["status"], rev["summary"]),
            tm_idle,
        )
        return finish(idea)

    if risk_fails:
        idea, risk = risk_fails[0]
        failed = "; ".join(c["label"] for c in risk["checks"] if not c["ok"])
        out.update(status="NO TRADE", status_kind="blocked", verdict="NO TRADE")
        out["style"] = idea["type"]
        out["entry_tf"] = idea["entry_tf"]
        out["quality"] = idea["quality"]
        out["reason"] = "Risk-manager keurt af: " + failed
        out["agents"] = _rows(analyst, ("ok", idea["reason"]), (risk["status"], risk["summary"]),
                              ("idle", "Niet nodig: Risk-manager keurt al af."), tm_idle)
        return finish(idea)

    if complete:
        idea = max(complete, key=lambda i: (i["quality"], STYLE_ORDER.get(i["type"], 0)))
        idea_min_q = int(idea.get("min_quality", min_q))
        out.update(status="NO TRADE", status_kind="none", verdict="NO TRADE")
        out["style"] = idea["type"]
        out["entry_tf"] = idea["entry_tf"]
        out["quality"] = idea["quality"]
        out["reason"] = (f"Kwaliteitsscore {idea['quality']}/100 ligt onder de drempel {idea_min_q}: "
                         f"geen signaal")
        out["agents"] = _rows(
            analyst,
            ("warn", f"{STYLE_LABEL[idea['type']]}-setup compleet, maar kwaliteit "
                     f"{idea['quality']}/100 < drempel {idea_min_q}."),
            ("idle", "Geen signaal: kwaliteit te laag."),
            ("idle", "Geen signaal om te controleren."),
            tm_idle,
        )
        return finish(idea)

    best = entry_specialist.best_idea(ideas)
    out.update(status="NO TRADE", verdict="NO TRADE")
    out["status_kind"] = "wait" if best and best["stage"] not in ("trend", "session", "zone", "data") else "none"
    out["style"] = best["type"] if best else None
    out["entry_tf"] = best["entry_tf"] if best else None
    out["reason"] = best["reason"] if best else "Geen setups onderzocht"
    out["agents"] = _rows(
        analyst,
        ("idle", f"Geen complete setup. Beste kans: {STYLE_LABEL[best['type']]} — {best['reason']}"
         if best else "Geen setups onderzocht."),
        ("idle", "Geen signaal: wacht op een complete setup."),
        ("idle", "Geen signaal om te controleren."),
        tm_idle,
    )
    return finish(best)
