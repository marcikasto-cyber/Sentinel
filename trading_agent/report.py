"""Rapportage: console-tekst, markdown-signalen en het HTML-dashboard."""
import html
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import reliability

NL = ZoneInfo("Europe/Amsterdam")
TYPE_LABEL = {"SWING": "Swing", "INTRADAY": "Intraday", "SCALP": "Scalp", "PIPSCALP": "Pip-scalp"}
SIDE_LABEL = {"long": "LONG", "short": "SHORT"}
STATUS_LABEL = {"WIN": "WINST", "LOSS": "VERLIES", "BE": "BREAK-EVEN", "OPEN": "OPEN",
                "EXPIRED": "VERLOPEN"}


def fmt(kind, symbol, x):
    if x is None:
        return "-"
    if kind == "forex" and not str(symbol).endswith("JPY"):
        return f"{x:.5f}"
    if str(symbol).endswith("JPY"):
        return f"{x:.3f}"
    if kind == "crypto":
        return f"{x:,.0f}" if abs(x) >= 1000 else f"{x:.2f}"
    return f"{x:,.2f}"


def nl_time(iso, fmt_str="%a %d %b %H:%M"):
    dt = datetime.fromisoformat(iso)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(NL).strftime(fmt_str)


def _pct(a, b):
    return f"\u2212{abs((a - b) / b * 100):.2f}%"


def _rr_num(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return "-"
    return f"{x:.0f}" if abs(x - round(x)) < 0.05 else f"{x:.1f}"


def _plan_txt(plan):
    if not plan:
        return ""
    if plan.get("text"):
        return plan["text"]
    if plan.get("mode") == "pips":
        tg = plan.get("targets") or []
        if tg:
            return ("pip-doelen " + " / ".join(str(t["pips"]) for t in tg)
                    + " pips: bij elk doel deelwinst en stop naar entry of het vorige doel; "
                    + f"geldig {plan.get('expiry_hours', 2)} uur")
    return (f"break-even bij +{plan.get('be_trigger_r', 1):g}R · "
            f"{plan.get('tp1_partial_pct', 50)}% deelwinst op TP1 ({plan.get('tp1_r', 2):g}R), "
            f"stop naar +{plan.get('tp1_lock_r', 0.5):g}R · daarna trailing "
            f"{plan.get('trail_atr', 1.5):g}×ATR tot TP2 ({plan.get('tp2_r', 3):g}R)")


# ---------- console ----------
def build_console(result):
    now = datetime.fromisoformat(result["generated_at"])
    s = result["session"]
    lines = [f"SENTINEL-team scan {now.strftime('%Y-%m-%d %H:%M')} UTC | sessies: "
             f"{', '.join(s['active']) or 'geen'} | markt: {'open' if s['market_open'] else 'gesloten'}"]
    for a in result["instruments"]:
        if not a.get("ok"):
            lines.append(f"  {a['symbol']:<7} GEEN DATA ({a.get('error', '')})")
            continue
        sig = a.get("signal")
        extra = ""
        if sig:
            q = f" kwaliteit {sig.get('quality')}/100" if sig.get("quality") is not None else ""
            tps = (f"TP1 {fmt(a['kind'], a['symbol'], sig.get('tp1', sig['tp']))} "
                   f"TP2 {fmt(a['kind'], a['symbol'], sig.get('tp2'))} ")
            for key, lab in (("tp3", "TP3"), ("tp4", "TP4")):
                if sig.get(key) is not None:
                    tps += f"{lab} {fmt(a['kind'], a['symbol'], sig[key])} "
            extra = (f" | {TYPE_LABEL.get(sig['type'], sig['type'])} entry {fmt(a['kind'], a['symbol'], sig['entry'])} "
                     f"SL {fmt(a['kind'], a['symbol'], sig['sl'])} "
                     f"{tps}"
                     f"| {sig['lot']} lot | risico ${sig['risk_usd']} |{q} "
                     f"verloopt {nl_time(sig['expires_at'], '%d %b %H:%M')} NL")
        else:
            extra = " | " + (a.get("note") or a.get("reason") or "")
        lines.append(f"  {a['symbol']:<7} {fmt(a['kind'], a['symbol'], a['price']):>10}  "
                     f"{a['status']:<16}{extra}")
    st = result["stats"]
    day = result.get("daily") or {}
    if day:
        lines.append(f"Dagresultaat: {day['r_today']:+.2f}R vandaag (stopt geen nieuwe signalen)")
    lines.append(f"Signalen: {st['open']} open | gesloten {st['closed']} | winrate {st['win_rate']} | break-even {st.get('be', 0)} | totaal R {st['total_r']}")
    without = st.get("without_unreliable")
    if without is not None:
        n_bad = (st.get("unreliable") or {}).get("closed", 0)
        wr = without["win_rate"] if without.get("win_rate") is not None else "-"
        avg = without["avg_r"] if without.get("avg_r") is not None else "-"
        lines.append(f"Zonder onbetrouwbare trades ({n_bad} van {st['closed']}): gesloten {without['closed']} "
                     f"| winrate {wr} | totaal R {without['total_r']:+.2f} | gem. R {avg}")
    return "\n".join(lines)


# ---------- markdown ----------
def build_markdown(result, cfg):
    now = datetime.fromisoformat(result["generated_at"])
    s = result["session"]
    out = [f"# SENTINEL-team-signalen — {now.strftime('%d-%m-%Y %H:%M')} UTC ({nl_time(result['generated_at'])} NL)", ""]
    out.append(f"- Sessies: {', '.join(s['active']) or 'geen'} | markt: {'open' if s['market_open'] else 'gesloten'}")
    out.append(f"- Rekening: ${result['account']:,.0f} | risico per trade: {result['risk_pct']}%")
    day = result.get("daily") or {}
    if day:
        out.append(f"- Dagresultaat: {day['r_today']:+.2f}R vandaag — stopt geen nieuwe signalen")
    out.append(f"- Nieuwsbron: {result['news']['source']}")
    out.append("")
    sigs = [a for a in result["instruments"] if a.get("signal")]
    out.append("## Actieve signalen")
    out.append("")
    if not sigs:
        out.append("Geen nieuw signaal op dit moment (NO TRADE). Zie hieronder waarom.")
        out.append("")
    for a in sigs:
        sig = a["signal"]
        kind, sym = a["kind"], a["symbol"]
        out.append(f"### {sym} ({a['name']}) — {sig.get('verdict', SIDE_LABEL[sig['side']])} · {TYPE_LABEL[sig['type']]}")
        out.append("")
        out.append(f"- **Entry:** {fmt(kind, sym, sig['entry'])}")
        out.append(f"- **Stop loss:** {fmt(kind, sym, sig['sl'])} (risico {fmt(kind, sym, sig['risk'])})")
        plan = sig.get("plan") or {}
        if plan.get("mode") == "pips" and plan.get("targets"):
            tg = plan["targets"]
            for i, t in enumerate(tg):
                role = "deelwinst" if i < len(tg) - 1 else "laatste doel"
                out.append(f"- **{t['label']}:** {fmt(kind, sym, t['price'])} (+{t['pips']} pips, "
                           f"1:{t['rr']:.2f}, {t['pct']}% {role})")
        else:
            out.append(f"- **TP1:** {fmt(kind, sym, sig['tp1'])} (1:{sig['rr']:.0f}, deelwinst)")
            out.append(f"- **TP2:** {fmt(kind, sym, sig['tp2'])} (1:{sig.get('rr_tp2', 3):.1f}, runner)")
        out.append(f"- **Kwaliteit:** {sig.get('quality')}/100")
        out.append(f"- **Positie:** {sig['lot']} lot | risico ${sig['risk_usd']} ({sig['risk_pct']}% van ${sig['account']:,.0f})")
        out.append(f"- **Sessie:** {sig['session']}" + (f" | killzone: {sig['killzone']}" if sig.get("killzone") else ""))
        out.append(f"- **Geldig tot:** {nl_time(sig['expires_at'])} NL (daarna verlopen)")
        out.append(f"- **Zone:** {fmt(kind, sym, sig['zone']['bottom'])} – {fmt(kind, sym, sig['zone']['top'])} "
                   f"({sig['zone']['touches']} reacties)")
        out.append(f"- **Afwijzing:** {', '.join(sig['patterns'])}")
        out.append(f"- **Trade management:** {_plan_txt(sig.get('plan'))}")
        out.append("")
    out.append("## Overige instrumenten")
    out.append("")
    for a in result["instruments"]:
        if a.get("signal"):
            continue
        if not a.get("ok"):
            out.append(f"- **{a['symbol']}** — GEEN DATA")
            continue
        reason = a.get("note") or a.get("reason") or ""
        out.append(f"- **{a['symbol']}** — {a['status']}" + (f": {reason}" if reason else ""))
    out.append("")
    st = result["stats"]
    out.append("## Resultaten tot nu toe (paper)")
    out.append("")
    out.append(f"- Open: {st['open']} | gesloten: {st['closed']} | winst: {st['wins']} | verlies: {st['losses']} "
               f"| break-even: {st.get('be', 0)} | verlopen: {st['expired']}")
    out.append(f"- Winrate: {st['win_rate'] if st['win_rate'] is not None else '-'}% | totaal R: {st['total_r']} "
               f"| gem. R: {st['avg_r'] if st['avg_r'] is not None else '-'}")
    without = st.get("without_unreliable")
    if without is not None:
        n_bad = (st.get("unreliable") or {}).get("closed", 0)
        out.append(f"- Onbetrouwbaar: {n_bad} gesloten trades (blijven in de historie staan)")
        out.append(f"- Zonder onbetrouwbare trades: gesloten {without['closed']} | winst {without['wins']} "
                   f"| verlies {without['losses']} | verlopen {without['expired']} | "
                   f"winrate {without['win_rate'] if without['win_rate'] is not None else '-'}% "
                   f"| totaal R: {without['total_r']} | gem. R: {without['avg_r'] if without['avg_r'] is not None else '-'}")
    out.append("")
    out.append("_Educatief. Geen financieel advies._")
    out.append("")
    return "\n".join(out)


# ---------- HTML ----------
def _esc(x):
    return html.escape(str(x))


SESSION_ZONES = [("Sydney", "Australia/Sydney"), ("Tokio", "Asia/Tokyo"),
                 ("Londen", "Europe/London"), ("New York", "America/New_York")]
TF_ORDER = ("1D", "4H", "1H", "30M", "15M", "5M")
STYLE_TF = {
    "SWING": {"trend": "1D", "zone": "1D", "entry": "4H", "align": ["4H"]},
    "INTRADAY": {"trend": "1D", "zone": "4H", "entry": "1H", "align": ["4H", "30M"]},
    "SCALP": {"trend": "4H", "zone": "15M", "entry": "5M", "align": ["1H", "30M"]},
    "PIPSCALP": {"trend": "1H", "zone": "15M", "entry": "5M", "align": ["4H", "30M"]},
}
STAGE_TXT = {
    "no_touch": "wacht: prijs nog niet in de zone",
    "no_rejection": "wacht: nog geen duidelijke afwijzing",
    "no_confirm": "wacht: nog geen bevestiging",
    "invalidated": "ongeldig geworden: wacht op nieuwe aflezing",
    "stale": "verlopen: wacht op nieuwe aflezing",
    "trend": "geen duidelijke trend",
    "zone": "geen zone gevonden",
    "data": "te weinig data",
    "session": "buiten de sessie",
    "disabled": "niet beschikbaar voor dit instrument",
}


def _session_clock(iso):
    dt = datetime.fromisoformat(iso)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return " · ".join(f"{name} {dt.astimezone(ZoneInfo(z)).strftime('%H:%M')}" for name, z in SESSION_ZONES)


def _trends_html(a):
    tr = dict(a.get("trends") or {})
    tr.update(a.get("trends_extra") or {})
    if not tr:
        return ""
    bits = []
    for label in TF_ORDER:
        d = (tr.get(label) or {}).get("dir")
        arrow = {"up": "\u2191", "down": "\u2193"}.get(d, "\u2013")
        cls = {"up": "up", "down": "down"}.get(d, "")
        bits.append(f'<span class="tfdir {cls}">{label} {arrow}</span>')
    return '<div class="tfrow"><span class="tfl">Trend:</span>' + "".join(bits) + '</div>'


def _styles_html(a, min_q):
    ideas = a.get("ideas") or []
    if not ideas:
        return ""
    sig = a.get("signal") or {}
    rows = []
    for idea in ideas:
        typ = idea.get("type", "")
        tfs = idea.get("timeframes") or STYLE_TF.get(typ, {})
        tf_txt = (f"trend {_esc(tfs.get('trend', '-'))} \u00b7 zone {_esc(tfs.get('zone', '-'))} "
                  f"\u00b7 entry {_esc(tfs.get('entry', '-'))}")
        q = idea.get("quality")
        thr = int(idea.get("min_quality", min_q))
        if idea.get("ok"):
            if q is not None and q >= thr:
                cls, txt = "ok", f"setup compleet \u00b7 kwaliteit {q}/100"
            else:
                cls, txt = "wait", (f"setup compleet, maar kwaliteit {q}/100 ligt onder de drempel {thr}")
            if sig and sig.get("type") == typ:
                txt += " \u00b7 gekozen als signaal"
        else:
            cls = "off" if idea.get("stage") in ("session", "trend", "data") else "wait"
            txt = idea.get("reason") or STAGE_TXT.get(idea.get("stage"), "wacht")
        rows.append(f'<div class="style-row {cls}"><span class="sn">{_esc(TYPE_LABEL.get(typ, typ))}</span>'
                    f'<span class="stf">{tf_txt}</span><span class="sst">{_esc(txt)}</span></div>')
    return ('<div class="styles"><div class="styles-h">Stijlen (alle vier onderzocht)</div>'
            + "".join(rows) + '</div>')


def _spark(values, color):
    if not values or len(values) < 2:
        return ""
    lo, hi = min(values), max(values)
    if hi == lo:
        hi = lo + 1
    pts = []
    n = len(values)
    for i, v in enumerate(values):
        x = 4 + i * (192.0 / (n - 1))
        y = 42 - (v - lo) / (hi - lo) * 36
        pts.append(f"{x:.1f},{y:.1f}")
    return (f'<svg class="spark" viewBox="0 0 200 46" preserveAspectRatio="none" aria-hidden="true">'
            f'<polyline fill="none" stroke="{color}" width="1.6" stroke-linejoin="round" '
            f'points="{" ".join(pts)}"/></svg>')


def _checks_html(checks):
    if not checks:
        return ""
    rows = []
    for c in checks:
        mark = "\u2713" if c["ok"] else "\u2717"
        rows.append(f'<li class="{"ok" if c["ok"] else "no"}"><span class="mark">{mark}</span>'
                    f'<span class="cl">{_esc(c["label"])}</span><span class="cd">{_esc(c["detail"])}</span></li>')
    return '<ul class="checks">' + "".join(rows) + "</ul>"


def _agents_html(agents):
    if not agents:
        return ""
    rows = []
    marks = {"ok": "\u2713", "warn": "!", "veto": "\u2717", "idle": "\u2013"}
    for ag in agents:
        st = ag.get("status", "idle")
        rows.append(f'<li class="{st}"><span class="mark">{marks.get(st, "–")}</span>'
                    f'<span class="an">{_esc(ag["name"])}</span>'
                    f'<span class="asum">{_esc(ag["summary"])}</span></li>')
    return '<div class="team-title">SENTINEL-team</div><ul class="agents">' + "".join(rows) + "</ul>"


def _levels_html(kind, sym, sig, extra_class="", is_open=False):
    stop_val = sig.get("current_sl") or sig["sl"] if is_open else sig["sl"]
    stop_lbl = "Stop nu" if is_open else "Stop loss"
    plan = sig.get("plan") or {}
    pips_map = {}
    if plan.get("mode") == "pips":
        for t in plan.get("targets") or []:
            pips_map[t.get("label")] = t.get("pips")
    out = [f'<div class="levels {extra_class}">',
           f'<div class="lv"><div class="k">Entry</div><div class="v">{_esc(fmt(kind, sym, sig["entry"]))}</div></div>',
           f'<div class="lv stop"><div class="k">{stop_lbl}</div><div class="v">{_esc(fmt(kind, sym, stop_val))}</div></div>']
    for key in ("tp1", "tp2", "tp3", "tp4"):
        val = sig.get("tp1", sig.get("tp")) if key == "tp1" else sig.get(key)
        if val is None:
            continue
        lab = key.upper()
        k = lab + (f" \u00b7 {pips_map[lab]} pips" if lab in pips_map else "")
        out.append(f'<div class="lv target"><div class="k">{_esc(k)}</div>'
                   f'<div class="v">{_esc(fmt(kind, sym, val))}</div></div>')
    rrs = [sig.get(k) for k in ("rr", "rr_tp2", "rr_tp3", "rr_tp4") if sig.get(k) is not None]
    rr_txt = " / ".join(f"1 : {_rr_num(x)}" for x in rrs)
    out.append(f'<div class="lv rr"><div class="k">Risk:reward</div><div class="v">{rr_txt}</div></div>')
    out.append('</div>')
    return "".join(out)


def _card(a, min_q=70):
    if not a.get("ok"):
        return (f'<article class="card"><div class="chead"><div><div class="sym">{_esc(a["symbol"])} '
                f'<span class="nm">{_esc(a.get("name", ""))}</span></div></div></div>'
                f'<div class="badge none">GEEN DATA</div><div class="note">{_esc(a.get("error", ""))}</div></article>')
    kind, sym = a["kind"], a["symbol"]
    sig = a.get("signal")
    open_sig = a.get("open_signal")
    chg = a["change_pct"]
    chg_cls = "up" if chg > 0 else ("down" if chg < 0 else "")
    chg_txt = ("+" if chg > 0 else "") + f"{chg:.2f}%".replace("-", "\u2212")
    bias = a.get("bias")
    bias_txt = {"long": "Dagtrend: stijgend", "short": "Dagtrend: dalend"}.get(bias, "Dagtrend: onduidelijk")
    bias_cls = {"long": "up", "short": "down"}.get(bias, "")
    spark_color = "#2ecc71" if chg >= 0 else "#ff5c5c"
    status = a["status"]
    sk = a["status_kind"]
    badge_cls = {"signal": "sig " + ("long" if sig and sig["side"] == "long" else "short"),
                 "wait": "wait", "none": "none", "blocked": "blocked", "closed": "none",
                 "open": "open"}.get(sk, "none")
    regime = a.get("regime")

    parts = [f'<article class="card {sk} {"is-long" if sig and sig["side"] == "long" else ("is-short" if sig else "")}">']
    parts.append(f'<div class="chead"><div><div class="sym">{_esc(sym)} <span class="nm">{_esc(a["name"])}</span></div>'
                 f'<div class="bias {bias_cls}">{bias_txt}'
                 + (f' · regime: {_esc(regime.lower())}' if regime else "") + '</div></div>'
                 f'<div class="px"><div class="price">{_esc(fmt(kind, sym, a["price"]))}</div>'
                 f'<div class="chg {chg_cls}">{chg_txt}</div></div></div>')
    parts.append(_spark(a.get("spark"), spark_color))
    parts.append(_trends_html(a))
    parts.append(f'<div class="badge {badge_cls}">{_esc(status)}</div>')
    if sig and sig.get("quality") is not None:
        q = sig["quality"]
        q_thr = int(sig.get("min_quality") or min_q)
        qcls = "q-high" if q >= 85 else ("q-mid" if q >= q_thr else "q-low")
        parts.append(f'<span class="tag {qcls}">kwaliteit {q}/100</span>')

    shown = sig or open_sig
    if shown:
        is_open = bool(open_sig and not sig)
        parts.append(_levels_html(kind, sym, shown, is_open=is_open))
        meta = []
        if is_open:
            meta.append('<span class="tag">lopend signaal</span>')
        meta.append(f'<span class="tag type">{_esc(TYPE_LABEL.get(shown["type"], shown["type"]))}</span>')
        meta.append(f'<span class="tag">{shown["lot"]} lot</span>')
        meta.append(f'<span class="tag">risico ${shown["risk_usd"]:.0f} ({shown["risk_pct"]:.1f}% van ${shown["account"]:,.0f})</span>')
        if shown.get("session"):
            meta.append(f'<span class="tag">sessie: {_esc(shown["session"])}</span>')
        if shown.get("hit_targets"):
            meta.append(f'<span class="tag q-high">{_esc(", ".join(shown["hit_targets"]))} '
                        'geraakt · stop verhoogd</span>')
        elif shown.get("tp1_hit"):
            meta.append('<span class="tag q-high">TP1 geraakt · winstlock actief</span>')
        parts.append('<div class="meta">' + "".join(meta) + "</div>")
        if is_open:
            mg = shown.get("management") or []
            for ev in mg[-3:]:
                parts.append(f'<div class="exp">Beheer {_esc(nl_time(ev["t"], "%d-%m %H:%M"))}: '
                             f'<b>{_esc(ev["action"])}</b> — {_esc(ev["detail"])}</div>')
            if not mg:
                parts.append(f'<div class="exp">Actief beheer: {_esc(_plan_txt(shown.get("plan")))}</div>')
        else:
            parts.append(f'<div class="exp">Geldig tot {_esc(nl_time(shown["expires_at"]))} NL · zone '
                         f'{_esc(fmt(kind, sym, shown["zone"]["bottom"]))} – {_esc(fmt(kind, sym, shown["zone"]["top"]))} '
                         f'({shown["zone"]["touches"]} reacties) · {_esc(_plan_txt(shown.get("plan")))}</div>')
        if sig and sig.get("review_warnings"):
            for w in sig["review_warnings"]:
                parts.append(f'<div class="exp">Let op: {_esc(w)}</div>')
    if a.get("note"):
        parts.append(f'<div class="note">{_esc(a["note"])}</div>')
    elif a.get("reason") and not sig:
        parts.append(f'<div class="reason">{_esc(a["reason"])}</div>')
    cand = a.get("candidate")
    if cand:
        parts.append(_levels_html(kind, sym, cand, "dim"))
        parts.append(f'<div class="exp">Kandidaat-setup ({_esc(TYPE_LABEL[cand["type"]])}), maar telt niet als signaal.</div>')
    parts.append(_styles_html(a, min_q))
    parts.append(_agents_html(a.get("agents") or []))
    parts.append(_checks_html(a.get("checks") or []))
    if a.get("data_note"):
        parts.append(f'<div class="foot">{_esc(a["data_note"])}</div>')
    parts.append("</article>")
    return "".join(parts)


def _top_signals(signals):
    open_sigs = [s for s in signals if s.get("status") == "OPEN"]
    closed_sigs = [s for s in signals if s.get("status") != "OPEN"]
    parts = ['<section class="topbox">']
    if open_sigs:
        title = "LOPEND SIGNAAL" if len(open_sigs) == 1 else "LOPENDE SIGNALEN"
        for s in reversed(open_sigs):
            bad, why = reliability.is_unreliable(s)
            unrel_html = (f'<div class="sig-top-ev"><span class="unrel" title="{_esc(why)}">onbetrouwbaar</span> '
                          f'{_esc(why)}</div>') if bad else ""
            side = s.get("side", "long")
            side_lbl = SIDE_LABEL.get(side, side)
            kind, sym = s.get("kind", "forex"), s["symbol"]
            q = s.get("quality")
            q_html = ""
            if q is not None:
                qcls = "q-high" if q >= 85 else ("q-mid" if q >= 70 else "q-low")
                q_html = f'<span class="tag {qcls}">kwaliteit {q}/100</span>'
            r_now = s.get("r_result")
            r_txt = f' \u00b7 nu <b>{r_now:+.2f}R</b>' if r_now is not None else ""
            stop_now = s.get("current_sl", s["sl"])
            tp1 = s.get("tp1", s.get("tp"))
            tp2 = s.get("tp2")
            last_ev = ""
            mg = s.get("management") or []
            if mg:
                ev = mg[-1]
                last_ev = (f'<div class="sig-top-ev">Laatste beheer {_esc(nl_time(ev["t"], "%d-%m %H:%M"))}: '
                           f'<b>{_esc(ev["action"])}</b> \u2014 {_esc(ev["detail"])}</div>')
            parts.append(
                f'<div class="sig-top open {side}">'
                f'<div class="sig-top-h"><span class="dot"></span>{title}</div>'
                f'<div class="sig-top-line"><b>{_esc(sym)}</b> <span class="side {side}">{side_lbl}</span> '
                f'<span class="tag type">{_esc(TYPE_LABEL.get(s.get("type"), s.get("type", "")))}</span> {q_html}</div>'
                f'<div class="sig-top-levels">'
                f'<span>Entry <b>{_esc(fmt(kind, sym, s["entry"]))}</b></span>'
                f'<span>Stop nu <b class="neg">{_esc(fmt(kind, sym, stop_now))}</b></span>'
                f'<span>TP1 <b class="pos">{_esc(fmt(kind, sym, tp1))}</b></span>'
                f'<span>TP2 <b class="pos">{_esc(fmt(kind, sym, tp2))}</b></span>'
                + (f'<span>TP3 <b class="pos">{_esc(fmt(kind, sym, s["tp3"]))}</b></span>'
                   if s.get("tp3") is not None else "")
                + (f'<span>TP4 <b class="pos">{_esc(fmt(kind, sym, s["tp4"]))}</b></span>'
                   if s.get("tp4") is not None else "")
                + f'</div>'
                f'<div class="sig-top-meta">geopend {_esc(nl_time(s["opened_at"], "%d-%m %H:%M"))} NL \u00b7 '
                f'{s.get("lot", "-")} lot \u00b7 risico ${s.get("risk_usd", 0):.0f}{r_txt}</div>'
                f'{last_ev}'
                f'{unrel_html}'
                f'</div>')
    else:
        parts.append('<div class="sig-top none-box"><div class="sig-top-h">GEEN LOPEND SIGNAAL</div>'
                     '<div class="sig-top-meta">De SENTINEL-team wacht op een setup die aan alle regels voldoet.</div></div>')
    if closed_sigs:
        recent = list(reversed(closed_sigs))[:3]
        rows = []
        for s in recent:
            res = s["status"]
            cls = {"WIN": "win", "LOSS": "loss", "EXPIRED": "exp", "BE": "be"}.get(res, "")
            r = f'{s["r_result"]:+.2f}R' if s.get("r_result") is not None else "-"
            bad, why = reliability.is_unreliable(s)
            unrel = f' <span class="unrel" title="{_esc(why)}">onbetrouwbaar</span>' if bad else ""
            rows.append(
                f'<div class="sig-hist-row"><span class="when">{_esc(nl_time(s["opened_at"], "%d-%m %H:%M"))}</span>'
                f'<span class="sym2">{_esc(s["symbol"])}</span>'
                f'<span class="side {s["side"]}">{SIDE_LABEL[s["side"]]}</span>'
                f'<span class="res {cls}">{STATUS_LABEL.get(res, res)}</span>'
                f'<span class="rr">{r}</span>{unrel}</div>')
        htitle = "LAATSTE SIGNAAL" if len(recent) == 1 else "LAATSTE SIGNALEN"
        parts.append(f'<div class="sig-hist"><div class="sig-top-h">{htitle} <span class="sig-hist-note">(afgerond)</span></div>'
                     + "".join(rows) + '</div>')
    parts.append('</section>')
    return "".join(parts)


def _signals_table(signals):
    if not signals:
        return '<div class="empty">Nog geen signalen. De agent plaatst pas een signaal als alle regels kloppen.</div>'
    rows = []
    recent = list(reversed(signals))[:15]
    has_ext = any(s.get("tp3") is not None or s.get("tp4") is not None for s in recent)
    for s in recent:
        res = s["status"]
        cls = {"WIN": "win", "LOSS": "loss", "OPEN": "open", "EXPIRED": "exp", "BE": "be"}.get(res, "")
        res_txt = STATUS_LABEL.get(res, res)
        r = f'{s["r_result"]:+.2f}R' if s.get("r_result") is not None else "-"
        bad, why = reliability.is_unreliable(s)
        if bad:
            r += f' <span class="unrel" title="{_esc(why)}">onbetrouwbaar</span>'
        stop_now = s.get("current_sl", s["sl"])
        tp1 = s.get("tp1", s.get("tp"))
        tp2 = s.get("tp2")
        ext = ""
        if has_ext:
            c3 = _esc(fmt(s["kind"], s["symbol"], s["tp3"])) if s.get("tp3") is not None else "-"
            c4 = _esc(fmt(s["kind"], s["symbol"], s["tp4"])) if s.get("tp4") is not None else "-"
            ext = f"<td>{c3}</td><td>{c4}</td>"
        rows.append(
            "<tr>"
            f'<td>{_esc(nl_time(s["opened_at"], "%d-%m %H:%M"))}</td>'
            f'<td class="b">{_esc(s["symbol"])}</td>'
            f'<td>{_esc(TYPE_LABEL.get(s["type"], s["type"]))}</td>'
            f'<td class="{s["side"]}">{SIDE_LABEL[s["side"]]}</td>'
            f'<td>{_esc(fmt(s["kind"], s["symbol"], s["entry"]))}</td>'
            f'<td>{_esc(fmt(s["kind"], s["symbol"], stop_now))}</td>'
            f'<td>{_esc(fmt(s["kind"], s["symbol"], tp1))}</td>'
            f'<td>{_esc(fmt(s["kind"], s["symbol"], tp2))}</td>'
            + ext +
            f'<td>{s["lot"]}</td>'
            f'<td>${s["risk_usd"]:.0f}</td>'
            f'<td class="{cls}">{res_txt}</td>'
            f'<td>{r}</td>'
            "</tr>")
    ext_head = "<th>TP3</th><th>TP4</th>" if has_ext else ""
    return ('<table><thead><tr><th>Tijd (NL)</th><th>Instrument</th><th>Stijl</th><th>Richting</th><th>Entry</th>'
            '<th>Stop nu</th><th>TP1</th><th>TP2</th>' + ext_head +
            '<th>Lot</th><th>Risico</th><th>Resultaat</th><th>R</th></tr></thead>'
            "<tbody>" + "".join(rows) + "</tbody></table>")


_AUTOSCAN_CSS = r"""
.asbar{display:inline-flex;flex-wrap:wrap;align-items:center;gap:6px;vertical-align:middle;margin:4px 0}
.asbtn{padding:4px 10px;border-radius:999px;border:1px solid var(--line);background:var(--panel);color:var(--mut);font:inherit;font-size:12px;cursor:pointer;touch-action:manipulation}
.asbtn.on{color:var(--green);border-color:#1f4a34}
.asbtn.old{color:var(--amber);border-color:#4a3a17}
.asmsg{font-size:11.5px;color:var(--mut)}
.asmsg.err{color:var(--red)}
#scanage{color:var(--mut)}
"""

_AUTOSCAN_JS = r"""
(function(){
  var b = document.getElementById("asbtn");
  if (!b) return;
  var msg = document.getElementById("asmsg");
  var ageEl = document.getElementById("scanage");
  var REPO = "marcikasto-cyber/Sentinel";
  var WF = "sentinel.yml";
  var KEY = "sentinel_gh_token";
  var LAST = "sentinel_gh_last";
  var MAXAGE = 90 * 1000;
  var WAIT = 75 * 1000;
  var REDAGE = 6 * 60 * 1000;
  var REFRESH = 30 * 1000;
  var SCROLL = "sentinel_scroll";
  var SCROLL_T = "sentinel_scroll_t";
  var scanMs = Date.parse(b.getAttribute("data-scan") || "");
  var age = isNaN(scanMs) ? null : Math.max(0, Date.now() - scanMs);
  function store(k, v) { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) {} }
  function load(k) { try { return localStorage.getItem(k) || ""; } catch (e) { return ""; } }
  function fmtAge(ms) {
    var m = Math.round(ms / 60000);
    if (m < 1) return "net";
    if (m < 60) return m + " min";
    var u = Math.floor(m / 60), r = m % 60;
    return u + " u" + (r ? " " + r + " min" : "");
  }
  function setMsg(t, err) { if (!msg) return; msg.textContent = t; msg.className = "asmsg" + (err ? " err" : ""); }
  if (ageEl && age !== null) {
    ageEl.textContent = " (scan is " + fmtAge(age) + " oud)";
    if (age > REDAGE) ageEl.style.color = "var(--red)";
    else if (age > MAXAGE) ageEl.style.color = "var(--amber)";
  }
  function refreshBtn(tok) {
    var old = age !== null && age > MAXAGE;
    b.className = "asbtn " + (tok ? (old ? "old" : "on") : "");
    b.textContent = tok ? (old ? "Auto-scan: aan (scan starten)" : "Auto-scan: aan") : "Auto-scan aanzetten";
  }
  function startScan(tok, manual) {
    var last = parseInt(load(LAST) || "0", 10);
    if (!manual && Date.now() - last < WAIT) return;
    store(LAST, String(Date.now()));
    setMsg("nieuwe scan gestart \u2014 over ongeveer 1 minuut staat hij er", false);
    fetch("https://api.github.com/repos/" + REPO + "/actions/workflows/" + WF + "/dispatches", {
      method: "POST",
      headers: {
        "Authorization": "Bearer " + tok,
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ref: "main"})
    }).then(function (r) {
      if (r.status === 204) {
        setMsg("nieuwe scan gestart \u2014 over ongeveer 1 minuut staat hij er", false);
      } else if (r.status === 401 || r.status === 403) {
        setMsg("de sleutel werkt niet of mist het recht Actions: Read and write. Tik op de knop om een nieuwe in te voeren.", true);
      } else if (r.status === 404) {
        setMsg("repo of workflow niet gevonden. Controleer de sleutel.", true);
      } else {
        setMsg("starten mislukt (fout " + r.status + "). Probeer het later opnieuw.", true);
      }
    }).catch(function () {
      setMsg("geen verbinding met GitHub. Probeer het opnieuw.", true);
    });
  }
  var tok = load(KEY);
  refreshBtn(tok);
  if (tok && age !== null && age > MAXAGE) startScan(tok, false);
  b.addEventListener("click", function () {
    var cur = load(KEY);
    var q = cur
      ? "Auto-scan staat aan.\n\nPlak een nieuwe sleutel om te vervangen, of laat leeg en tik OK om auto-scan uit te zetten."
      : "Auto-scan start elke 2 tot 3 minuten een nieuwe scan, zolang je deze pagina open hebt.\n\nPlak hier je fijne GitHub-sleutel (Fine-grained token) voor de repo Sentinel met het recht Actions: Read and write.";
    var v = window.prompt(q, "");
    if (v === null) return;
    v = v.trim();
    if (!v) {
      if (cur) { store(KEY, null); store(LAST, null); refreshBtn(""); setMsg("Auto-scan staat uit.", false); }
      return;
    }
    if (!/^(github_pat_|ghp_)/.test(v)) { setMsg("Dat lijkt geen GitHub-sleutel. Hij begint met github_pat_.", true); return; }
    store(KEY, v);
    refreshBtn(v);
    startScan(v, true);
  });
  try {
    var sy = sessionStorage.getItem(SCROLL);
    var st = parseInt(sessionStorage.getItem(SCROLL_T) || "0", 10);
    if (sy !== null && Date.now() - st < 10 * 60 * 1000) {
      var y = parseInt(sy, 10) || 0;
      sessionStorage.removeItem(SCROLL);
      sessionStorage.removeItem(SCROLL_T);
      if (y > 0) {
        window.scrollTo(0, y);
        setTimeout(function () { window.scrollTo(0, y); }, 200);
      }
    }
  } catch (e) {}
  setTimeout(function () {
    try {
      sessionStorage.setItem(SCROLL, String(window.pageYOffset || document.documentElement.scrollTop || 0));
      sessionStorage.setItem(SCROLL_T, String(Date.now()));
    } catch (e) {}
    location.replace(location.pathname + "?_t=" + Date.now());
  }, REFRESH);
})();
"""


# Favicon (klein icoon in het tabblad) en icoon voor het beginscherm van de iPhone.
# Ingebouwd als data-URL, dus er hoeft geen apart bestand te worden geupload.
_ICON_TAGS = (
    '<link rel="icon" type="image/png" sizes="32x32" href="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAABsUlEQVR42s2XPUsDQRCG8xMsrQKKCMKh2AThQCKKJFhYKNjZCZb2SWNjJ0hKP7CxE7RVsLez9BeoP8DC0pUnMMfmsnu3m724dzAk7M2+887Mux/XaNTxueql1y+Dja/Px+7v99OOCjEwwAKzNPD5ydrB2+3Wj0x+v9tWzxftIAND8MAmhjW4ZHx/tq7S1pKamZ2rxMACUypiJCGZnx63KgucN7ClEmM9l8ynFVxMKjGiCUTCoE/Zm/MLqttOhsZ/n3YQi5gZAfqCWFyCUkZdWLpgeedCBl9iZgQAQLFFk472V9XHQ0eZVohOCB98i7CYg68zAREPdtNPVZIsjvkwxjvxKxKzFwGykczod1l5D3dXskrZKuFMgH4KWFlwfF8vN4e+kBDSJk04E5DSU1rX4PwyJu0wtcKZgIjL1HOMqux1lkeCS8bMEbFORAAgG4C+oYjpwfMJ5MedCJCdrTLyTjcqYcs0r5+pEDCJNIiATwtsZ0hQC1xFaFuewSL0WYYmq2QZ+mxEJo0Eb0STbMX4VLYV1+Iw+pfjOPqFJPqVLPqlNPq1vBYfJtE/zWrxcRrj+QMLaVWBv60swgAAAABJRU5ErkJggg==">'
    '<link rel="icon" type="image/png" sizes="64x64" href="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAADGUlEQVR42u1bPUsEMRC9n2BppSgiCIcg4skpyoEgnraCnZ0o2GlhY6GI2ghaiQh2goWojYV2NmJnaWOrteAPcOUdLIS57F6ymTG7bhaCeLeXzHuZj5dstlIJV7isrtOticObw+nX57OZr++HhSgPDbbAJtgmAnp/fbz3am/q6fOu+ZMX0EkNNsJW2Mw240UAriPC2SPujxrvSQO8Xc5GjyeN6HijHu2u1bw0jA0bYEuSncDABv7jdq416GRtKOrq7stVg02wDTY6k6ADf30wHVWrg7kDThtshK2ZSUDc0B9vLo/mHjhtsJni6JgTkDlpwisi+CQSgC21OqB8ULcvKvi40XAAxkQC1NlHMilCzJvkBDUxAqNR7COjFh183IClYy6AlFRvkip1Pf0DUbNRbbW4nsf/4zupEqliA9Y2AlRtD2EhUaNfzmc6KjjcI6E1VLEErG0EqEZAXXEMujQ/bAQ6jQz0wWELMKl9pxLgGv9IPHRAl4a+XBMyzQOpBCAusw60sjiilaPqrF5sT7bpenyW5i3oE31ntQtjiBNAB1FzCr4zmUXcg3uTFjhctrEToAOPWXPxJvxW500c9rESANfUuTpHJkcfutCwDQcxAqjSisFz1HT0DaD1sXYSbJWqGAE023OBx8zHxOKvjgSbci1CAGo0nRUut6deBU/QfW6qE0QIoDPikvDSwKvuToHABi8EUH3NIZ+TwFOvoiXSxOvYCaDKynX2TcHrwJgoV3YCqPvbSlXEdKwCd1ZrxuDj6mAbBqwEIMtnicO0um6bTGkfnSoPKwFYu6v3Q8ebEsABHg1jqr+DTd4IMI1/nWKkDeGQJav/KQG0M1MCkhZLHH3Z2hwIyGsImC5yvIaAVBK0qSZek6BEGbRdPnstg9xCyHZt710ISUhhl80NL1JYYjGUZY/f22JIajlsC8TbclhyQ8Rmxeh1Q0RyS0xXeXK3JSa9KZoGPjeboqXfFg8PRsKjsX/4cLT0j8dLeUCi9EdkSn9IqvTH5Ep/UDIclQ2HpcNx+fDCRHhlJrw0FV6bCy9Ohldnw1Wu6xf63iZsAKx9nAAAAABJRU5ErkJggg==">'
    '<link rel="apple-touch-icon" sizes="180x180" href="data:image/png;base64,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">'
)


def build_html(result, cfg):
    now = datetime.fromisoformat(result["generated_at"])
    sess = result["session"]
    today = [s for s in result["signals"]
             if datetime.fromisoformat(s["opened_at"]).date() == now.date()]
    st = result["stats"]
    news_txt, news_cls = "Nieuws: kalender geladen", "ok"
    blocked = [a for a in result["instruments"] if a.get("ok") and a.get("news", {}).get("blocked")]
    nexts = [(a["news"]["next"]["time"], a["news"]["next"]) for a in result["instruments"]
             if a.get("ok") and a.get("news", {}).get("next")]
    if not result["news"]["available"]:
        news_txt, news_cls = "Nieuws: kalender NIET beschikbaar \u2014 geen nieuwe signalen", "bad"
    elif blocked:
        nb = blocked[0]["news"]["blocked_by"]
        news_txt, news_cls = (f"Nieuwsblokkade: {nb['currency']} {nb['title']} ({nl_time(nb['time'], '%H:%M')} NL) "
                              f"\u2014 geen nieuwe entries", "bad")
    elif nexts:
        nexts.sort(key=lambda x: x[0])
        e = nexts[0][1]
        mins = max(0, int((datetime.fromisoformat(e["time"]) - now).total_seconds() // 60))
        news_txt = (f"Nieuws: geen blokkade \u00b7 eerstvolgend hoog-impact: {e['currency']} {e['title']} "
                    f"({nl_time(e['time'], '%H:%M')} NL, over {mins} min)")
        news_cls = "warn" if mins <= 90 else "ok"

    sess_pills = "".join(f'<span class="pill sess">{_esc(s)}</span>' for s in sess["active"]) or \
        '<span class="pill">geen sessie open</span>'
    if sess["killzone"]:
        sess_pills += f'<span class="pill kz">Killzone: {_esc(sess["killzone"])}</span>'
    market_pill = (f'<span class="pill {"ok" if sess["market_open"] else "bad"}">Markt: '
                   f'{"open" if sess["market_open"] else "gesloten"}</span>')
    if not sess["market_open"] and sess.get("closed_reason"):
        market_pill += f'<span class="pill bad">{_esc(sess["closed_reason"])}</span>'
    if sess["weekend"]:
        market_pill += '<span class="pill">Weekend: BTC handelt 24/7 (ook intraday en scalp) \u00b7 forex, goud en indices gesloten</span>'

    def card_key(a):
        has_sig = bool(a.get("signal") or a.get("open_signal"))
        open_mkt = bool(a.get("ok")) and (a.get("kind") == "crypto" or sess["market_open"])
        return (0 if has_sig else 1, 0 if open_mkt else (1 if a.get("ok") else 2))

    min_q = int(cfg.get("min_quality_score", 70))
    pip_q = int((cfg.get("pipscalp") or {}).get("min_quality_score", 90))
    cards = "".join(_card(a, min_q) for a in sorted(result["instruments"], key=card_key))
    stats = [
        ("Signalen vandaag", str(len(today))),
        ("Lopende signalen", str(st["open"])),
        ("Gesloten (paper)", str(st["closed"])),
        ("Winrate", (f'{st["win_rate"]:.0f}%' if st["win_rate"] is not None else "\u2013")),
        ("Totaal R", f'{st["total_r"]:+.2f}R'),
        ("Break-even", str(st.get("be", 0))),
    ]
    without = st.get("without_unreliable") or {}
    n_bad = (st.get("unreliable") or {}).get("closed", 0)
    stats.extend([
        ("Onbetrouwbaar", str(n_bad)),
        ("Winrate zonder onbetrouwbaar",
         (f'{without["win_rate"]:.0f}%' if without.get("win_rate") is not None else "\u2013")),
        ("Totaal R zonder onbetrouwbaar", f'{without.get("total_r", 0):+.2f}R'),
    ])
    stats_html = "".join(f'<div class="stat"><div class="k">{k}</div><div class="v">{v}</div></div>' for k, v in stats)

    return f"""<!doctype html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="90">
<title>Sentinel \u00b7 SENTINEL-team {now.strftime('%d-%m %H:%M')} UTC</title>
{_ICON_TAGS}
<style>
:root{{--bg:#080c11;--panel:#101821;--panel2:#0c131b;--line:#1d2b3a;--txt:#e7eef6;--mut:#8fa3b8;--gold:#f2b84b;--green:#2ecc71;--red:#ff5c5c;--amber:#f5a623;--blue:#5aa9ff}}
*{{box-sizing:border-box}}
body{{margin:0;background:radial-gradient(1200px 600px at 80% -10%,#16202c 0,var(--bg) 60%);color:var(--txt);font:14px/1.45 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}}
.wrap{{max-width:1280px;margin:0 auto;padding:22px 20px 40px}}
header.top{{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:10px;margin-bottom:14px}}
.brand{{font-size:24px;font-weight:800;letter-spacing:.14em;color:var(--gold)}}
.brand span{{color:var(--txt);font-weight:500;letter-spacing:.02em;font-size:13px;margin-left:10px}}
.clock{{color:var(--mut);font-size:12.5px;text-align:right}}
.clock b{{color:var(--txt);font-weight:600}}
.banner{{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px}}
.pill{{padding:5px 11px;border-radius:999px;border:1px solid var(--line);background:var(--panel);font-size:12.5px;color:var(--mut)}}
.pill.sess{{color:var(--txt);border-color:#2a3b4d}}
.pill.kz{{color:#1a1205;background:var(--gold);border-color:var(--gold);font-weight:700}}
.pill.ok{{color:var(--green);border-color:#1f4a34}}
.pill.warn{{color:var(--amber);border-color:#4a3a17}}
.pill.bad{{color:var(--red);border-color:#4a2222}}
.stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:18px}}
.stat{{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:10px 14px}}
.stat .k{{color:var(--mut);font-size:11.5px;text-transform:uppercase;letter-spacing:.08em}}
.stat .v{{font-size:22px;font-weight:700;margin-top:2px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:14px}}
.card{{background:linear-gradient(180deg,var(--panel) 0,var(--panel2) 100%);border:1px solid var(--line);border-radius:14px;padding:14px 14px 12px;position:relative}}
.card.signal.is-long{{border-color:#1f6b45;box-shadow:0 0 0 1px #1f6b4533,0 10px 30px -18px #2ecc71}}
.card.signal.is-short{{border-color:#7a2c2c;box-shadow:0 0 0 1px #7a2c2c33,0 10px 30px -18px #ff5c5c}}
.chead{{display:flex;justify-content:space-between;align-items:flex-start;gap:10px}}
.sym{{font-size:17px;font-weight:800;letter-spacing:.02em}}
.sym .nm{{font-size:12px;font-weight:500;color:var(--mut);letter-spacing:0;margin-left:4px}}
.bias{{font-size:12px;color:var(--mut);margin-top:2px}}
.bias.up{{color:var(--green)}} .bias.down{{color:var(--red)}}
.px{{text-align:right}}
.price{{font-size:18px;font-weight:700;font-variant-numeric:tabular-nums}}
.chg{{font-size:12px;color:var(--mut);font-variant-numeric:tabular-nums}}
.chg.up{{color:var(--green)}} .chg.down{{color:var(--red)}}
.spark{{width:100%;height:44px;margin:8px 0 6px;display:block}}
.badge{{display:inline-block;font-size:12px;font-weight:800;letter-spacing:.06em;padding:4px 10px;border-radius:8px;margin:2px 0 8px;text-transform:uppercase}}
.badge.sig.long{{background:#113524;color:var(--green);border:1px solid #1f6b45}}
.badge.sig.short{{background:#3a1717;color:var(--red);border:1px solid #7a2c2c}}
.badge.wait{{background:#18222d;color:#b8c7d9}}
.badge.none{{background:#18222d;color:var(--mut)}}
.badge.blocked{{background:#2c1a1a;color:#ff8a8a}}
.badge.open{{background:#12263d;color:var(--blue)}}
.levels{{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:2px 0 8px}}
.levels .lv.rr{{grid-column:span 4;display:flex;justify-content:space-between;align-items:center}}
.levels .lv.rr .v{{font-size:12.5px}}
.levels.dim{{opacity:.55}}
.lv{{background:#0b1219;border:1px solid var(--line);border-radius:9px;padding:6px 8px}}
.lv .k{{font-size:10.5px;color:var(--mut);text-transform:uppercase;letter-spacing:.06em}}
.lv .v{{font-size:13.5px;font-weight:700;font-variant-numeric:tabular-nums;margin-top:1px;white-space:nowrap}}
.lv.stop .v{{color:var(--red)}} .lv.target .v{{color:var(--green)}}
.meta{{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 6px}}
.tag{{font-size:11.5px;padding:2px 8px;border-radius:6px;background:#152131;color:#b8c7d9}}
.tag.type{{background:#2a2212;color:var(--gold);font-weight:700}}
.tag.q-high{{background:#113524;color:var(--green)}}
.tag.q-mid{{background:#2a2212;color:var(--gold)}}
.tag.q-low{{background:#152131;color:var(--mut)}}
.unrel{{display:inline-block;font-size:10.5px;font-weight:700;color:var(--amber);border:1px solid #4a3a17;border-radius:5px;padding:1px 5px;margin-left:4px;white-space:nowrap}}
.exp{{font-size:11.5px;color:var(--mut);margin-bottom:5px}}
.note{{font-size:12.5px;color:#ffb3b3;background:#2a1717;border:1px solid #4a2222;border-radius:8px;padding:6px 9px;margin:6px 0}}
.reason{{font-size:12.5px;color:#c8d5e3;background:#101a26;border:1px solid var(--line);border-radius:8px;padding:6px 9px;margin:6px 0}}
.team-title{{font-size:11px;color:var(--mut);text-transform:uppercase;letter-spacing:.08em;margin:10px 0 4px;border-top:1px solid var(--line);padding-top:8px}}
.agents{{list-style:none;margin:0;padding:0}}
.agents li{{display:grid;grid-template-columns:16px 112px 1fr;gap:6px;font-size:11.5px;padding:2px 0;align-items:start}}
.agents .mark{{font-weight:800}}
.agents li.ok .mark{{color:var(--green)}} .agents li.veto .mark{{color:var(--red)}}
.agents li.warn .mark{{color:var(--amber)}} .agents li.idle .mark{{color:#5f7389}}
.agents .an{{color:#c8d5e3}} .agents li.idle .an{{color:var(--mut)}}
.agents .asum{{color:var(--mut)}}
.agents li.ok .asum{{color:#b8c7d9}}
.checks{{list-style:none;margin:8px 0 0;padding:0;border-top:1px solid var(--line);padding-top:8px}}
.checks li{{display:grid;grid-template-columns:16px 118px 1fr;gap:6px;font-size:12px;padding:2.5px 0;align-items:start}}
.checks .mark{{font-weight:800}}
.checks li.ok .mark{{color:var(--green)}} .checks li.no .mark{{color:var(--red)}}
.checks .cl{{color:#c8d5e3}} .checks li.no .cl{{color:var(--mut)}}
.checks .cd{{color:var(--mut)}}
.foot{{font-size:11px;color:#5f7389;margin-top:8px}}
.tfrow{{display:flex;flex-wrap:wrap;gap:5px;align-items:center;margin:2px 0 6px;font-size:11.5px}}
.tfl{{color:var(--mut)}}
.tfdir{{padding:1px 6px;border-radius:5px;background:#0b1219;border:1px solid var(--line);color:var(--mut);font-variant-numeric:tabular-nums}}
.tfdir.up{{color:var(--green)}} .tfdir.down{{color:var(--red)}}
.styles{{border-top:1px solid var(--line);margin-top:8px;padding-top:7px}}
.styles-h{{font-size:10.5px;color:var(--mut);text-transform:uppercase;letter-spacing:.08em;margin-bottom:3px}}
.style-row{{display:grid;grid-template-columns:56px 1fr;gap:1px 8px;font-size:11.5px;padding:3px 0}}
.style-row .sn{{font-weight:700;color:#c8d5e3}}
.style-row .stf{{color:var(--mut)}}
.style-row .sst{{grid-column:2;color:var(--mut)}}
.style-row.ok .sn{{color:var(--green)}} .style-row.ok .sst{{color:#b8c7d9}}
.style-row.wait .sn{{color:var(--amber)}}
.style-row.off .sn{{color:#5f7389}}
h2{{font-size:15px;letter-spacing:.06em;text-transform:uppercase;color:var(--mut);margin:26px 0 10px;font-weight:600}}
.tblwrap{{overflow-x:auto;border:1px solid var(--line);border-radius:12px;background:var(--panel)}}
table{{width:100%;border-collapse:collapse;font-size:12.5px;min-width:960px}}
th{{text-align:left;color:var(--mut);font-weight:600;padding:9px 10px;border-bottom:1px solid var(--line);white-space:nowrap}}
td{{padding:8px 10px;border-bottom:1px solid #16212e;white-space:nowrap;font-variant-numeric:tabular-nums}}
tr:last-child td{{border-bottom:none}}
td.b{{font-weight:700}} td.long{{color:var(--green);font-weight:700}} td.short{{color:var(--red);font-weight:700}}
td.win{{color:var(--green);font-weight:700}} td.loss{{color:var(--red);font-weight:700}} td.open{{color:var(--blue);font-weight:700}} td.exp{{color:var(--mut)}} td.be{{color:var(--amber);font-weight:700}}
.empty{{padding:16px;color:var(--mut);font-size:13px}}
.topbox{{margin-bottom:18px;display:grid;gap:10px}}
.sig-top{{border-radius:14px;padding:12px 14px;border:1px solid var(--line);background:var(--panel)}}
.sig-top.open.long{{border-color:#1f6b45;background:linear-gradient(180deg,#0f2a1e 0,#0c1a15 100%);box-shadow:0 0 0 1px #1f6b4533,0 10px 30px -18px #2ecc71}}
.sig-top.open.short{{border-color:#7a2c2c;background:linear-gradient(180deg,#2e1414 0,#1b0f0f 100%);box-shadow:0 0 0 1px #7a2c2c33,0 10px 30px -18px #ff5c5c}}
.sig-top.none-box{{background:var(--panel2)}}
.sig-top-h{{font-size:11.5px;font-weight:800;letter-spacing:.1em;color:var(--mut);display:flex;align-items:center;gap:8px;text-transform:uppercase}}
.sig-top.open .sig-top-h{{color:var(--txt)}}
.sig-top-h .dot{{width:9px;height:9px;border-radius:50%;background:var(--amber);box-shadow:0 0 0 4px #f2b84b22;animation:pulse 1.6s infinite}}
@keyframes pulse{{50%{{opacity:.35}}}}
.sig-top-line{{font-size:19px;font-weight:800;margin:6px 0 8px;display:flex;flex-wrap:wrap;align-items:center;gap:6px}}
.sig-top-line b{{font-size:20px;letter-spacing:.02em}}
.sig-top-line .side{{font-size:13px;font-weight:800;padding:2px 8px;border-radius:6px}}
.sig-top-line .side.long{{background:#113524;color:var(--green)}} .sig-top-line .side.short{{background:#3a1717;color:var(--red)}}
.sig-top-levels{{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-bottom:8px}}
.sig-top-levels span{{background:#0b1219;border:1px solid var(--line);border-radius:9px;padding:6px 8px;font-size:10.5px;color:var(--mut);text-transform:uppercase;letter-spacing:.05em}}
.sig-top-levels b{{display:block;font-size:13.5px;color:var(--txt);font-variant-numeric:tabular-nums;letter-spacing:0;margin-top:1px;white-space:nowrap}}
.sig-top-levels b.neg{{color:var(--red)}} .sig-top-levels b.pos{{color:var(--green)}}
.sig-top-meta{{font-size:12px;color:var(--mut)}}
.sig-top-meta b{{color:var(--txt)}}
.sig-top-ev{{font-size:12px;color:var(--mut);margin-top:5px}}
.sig-hist{{background:var(--panel2);border:1px solid var(--line);border-radius:12px;padding:10px 12px}}
.sig-hist-note{{text-transform:none;letter-spacing:0;font-weight:500;color:#5f7389}}
.sig-hist-row{{display:flex;flex-wrap:wrap;align-items:center;gap:8px;font-size:12.5px;padding:5px 0;border-top:1px solid #16212e;margin-top:4px}}
.sig-hist-row .when{{color:var(--mut)}}
.sig-hist-row .sym2{{font-weight:800}}
.sig-hist-row .side{{font-weight:800;font-size:11.5px}}
.sig-hist-row .side.long{{color:var(--green)}} .sig-hist-row .side.short{{color:var(--red)}}
.sig-hist-row .res{{font-weight:800;font-size:11.5px;padding:1px 7px;border-radius:5px;background:#18222d}}
.sig-hist-row .res.win{{color:var(--green)}} .sig-hist-row .res.loss{{color:var(--red)}} .sig-hist-row .res.be{{color:var(--amber)}} .sig-hist-row .res.exp{{color:var(--mut)}}
.sig-hist-row .rr{{margin-left:auto;font-variant-numeric:tabular-nums;font-weight:700}}
.totop{{position:fixed;right:16px;bottom:calc(18px + env(safe-area-inset-bottom));width:48px;height:48px;border-radius:50%;border:1px solid #2a3b4d;background:rgba(16,24,33,.95);color:var(--gold);font-size:22px;font-weight:800;line-height:1;display:none;align-items:center;justify-content:center;cursor:pointer;z-index:60;box-shadow:0 8px 22px -8px #000;touch-action:manipulation;-webkit-tap-highlight-color:transparent}}
.totop.show{{display:flex}}
footer{{margin-top:26px;color:#5f7389;font-size:11.5px;line-height:1.6}}
@media(max-width:520px){{.levels{{grid-template-columns:repeat(2,1fr)}}.levels .lv.rr{{grid-column:span 2}}.sig-top-levels{{grid-template-columns:repeat(2,1fr)}}.checks li{{grid-template-columns:16px 100px 1fr}}.agents li{{grid-template-columns:16px 96px 1fr}}}}
{_AUTOSCAN_CSS}
</style>
</head>
<body>
<div class="wrap">
<header class="top">
  <div class="brand">SENTINEL<span>SENTINEL-team \u00b7 XAUUSD \u00b7 BTCUSD \u00b7 forex \u00b7 indices</span></div>
  <div class="clock">scan: <b>{now.strftime('%a %d %b %Y %H:%M')} UTC</b> \u00b7 {nl_time(result['generated_at'])} NL \u00b7 {_session_clock(result['generated_at'])} \u00b7 pagina ververst elke 30 s<span id="scanage"></span><br><span class="asbar"><button class="asbtn" id="asbtn" type="button" data-scan="{_esc(result['generated_at'])}">Auto-scan</button><span class="asmsg" id="asmsg"></span></span><a href="/wachtwoord" style="color:var(--mut)">Wachtwoord wijzigen</a> \u00b7 <a href="/uitloggen" style="color:var(--mut)">Uitloggen</a></div>
</header>
<div class="banner">{sess_pills}{market_pill}<span class="pill {news_cls}">{_esc(news_txt)}</span></div>
{_top_signals(result['signals'])}
<div class="stats">{stats_html}</div>
<div class="grid">{cards}</div>
<h2>Recente signalen (paper-tracking)</h2>
<div class="tblwrap">{_signals_table(result['signals'])}</div>
<footer>
Werking: de SENTINEL-orkestrator co\u00f6rdineert 5 agentrollen: Marktanalist (D1/4H/1H/30M/15M/5M), Entry-specialist (zone, afwijzing, bevestiging, timing), Risk-manager (SL, TP1, TP2, RR, risico), Independent Reviewer (tegenargumenten, vetorecht) en Trade-manager (open posities).<br>
Alle vier de stijlen worden bij elke scan onderzocht: Swing (D1-zone, 4H-entry), Intraday (4H-zone, 1H-entry, trend 1D/4H/30M), Scalp (15M-zone, 5M-entry, bevestiging 1H/30M; alleen in een killzone) en Pip-scalp (15M-zone, 5M-entry, trend 1H, bevestiging 4H/30M; alleen in een killzone, alleen XAUUSD/EURUSD/GBPUSD/USDJPY; doelen 20/40/60 pips en 100 pips alleen als uitzondering bij extra ruimte; geldig 2 uur; kwaliteit \u2265 {pip_q}/100). De markt bepaalt welke stijl doorkomt. Geen complete setup met kwaliteit \u2265 {int(cfg.get('min_quality_score', 70))}/100 (pip-scalp \u2265 {pip_q}/100) = NO TRADE. Risk:reward swing/intraday/scalp TP1 1:2, TP2 1:3 \u00b7 pip-scalp: vaste pip-doelen \u00b7 risico {result['risk_pct']}% per trade · geen dagstop · per instrument meer stijlen naast elkaar · nieuwsblokkade \u00b1{cfg['news']['blackout_minutes']} min.<br>
Geen martingale, geen grid, geen averaging down: \u00e9\u00e9n positie per instrument, vaste risicogrootte per trade en de stop gaat nooit omlaag.<br>
Trade management: break-even bij +{cfg['management']['be_trigger_r']:g}R, {cfg['management']['tp1_partial_pct']}% deelwinst op TP1 ({cfg['management']['tp1_r']:g}R) met stop naar +{cfg['management']['tp1_lock_r']:g}R, daarna trailing {cfg['management']['trail_atr']:g}\u00d7ATR en structuur tot TP2 ({cfg['management']['tp2_r']:g}R).<br>
Pip-scalp-beheer: deelwinst op elk pip-doel; na TP1 gaat de stop naar entry en daarna naar het vorige doel; het laatste doel sluit de rest; maximaal 2 uur geldig.<br>
Koersen: biquote.io (goud als spot XAUUSD, forex, crypto en indices), BTC via Binance; Yahoo Finance alleen als terugvaloptie. Nieuws: {_esc(result['news']['source'])}. Educatief. Geen financieel advies. Resultaten zijn papieren signalen, geen uitgevoerde trades.
</footer>
</div>
<button class="totop" id="totop" type="button" aria-label="Terug naar boven" title="Terug naar boven">&#8593;</button>
<script>
(function(){{
  var b = document.getElementById("totop");
  if (!b) return;
  function upd() {{ var y = window.pageYOffset || document.documentElement.scrollTop || 0; if (y > 260) b.classList.add("show"); else b.classList.remove("show"); }}
  window.addEventListener("scroll", upd, {{passive: true}});
  b.addEventListener("click", function() {{ try {{ window.scrollTo({{top: 0, behavior: "smooth"}}); }} catch (e) {{ window.scrollTo(0, 0); }} }});
  upd();
}})();
</script>
<script>{_AUTOSCAN_JS}</script>
</body>
</html>
"""
