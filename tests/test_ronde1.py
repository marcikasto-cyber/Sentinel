"""Tests voor ronde 1: markt- en datapoorten, kerst/weekend, stop tussen scans,
live entryprijs en betrouwbaarheidsmarkering.

Elke test hieronder faalt op de oude main (vóór deze wijzigingen) en slaagt na
de wijzigingen. Draaien: python3 -m unittest discover -s tests -v
"""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

UTC = timezone.utc


def utc(*args):
    return datetime(*args, tzinfo=UTC)


def bar(t, o, h, l, c):
    return {"t": t, "o": o, "h": h, "l": l, "c": c}


def simple_raw(latest_t, price=1.0):
    return {
        "1d": [bar(latest_t - timedelta(days=1), price, price, price, price)],
        "1h": [bar(latest_t, price, price, price, price)],
        "15m": [bar(latest_t, price, price, price, price)],
        "5m": [bar(latest_t, price, price, price, price)],
    }


def series(end, minutes, count, price):
    out = []
    for i in range(count):
        t = end - timedelta(minutes=minutes * (count - 1 - i))
        out.append(bar(t, price, price + 0.001, price - 0.001, price))
    return out


def open_trade(now, **over):
    sig = {
        "id": "EURUSD-test-open", "symbol": "EURUSD", "name": "EUR/USD", "kind": "forex",
        "side": "long", "type": "INTRADAY", "verdict": "BUY",
        "entry": 1.0, "sl": 0.99, "tp": 1.02, "tp1": 1.02, "tp2": 1.03,
        "risk": 0.01, "rr": 2.0, "rr_tp2": 3.0,
        "current_sl": 0.99, "tp1_hit": False, "management": [],
        "lot": 0.5, "risk_usd": 50.0, "risk_pct": 0.5, "account": 10000.0,
        "opened_at": (now - timedelta(hours=3)).isoformat(),
        "expires_at": (now - timedelta(hours=1)).isoformat(),
        "status": "OPEN", "close_price": None, "closed_at": None, "r_result": None,
        "patterns": ["test"], "zone": {"top": 1.01, "bottom": 0.99, "touches": 2},
        "plan": {}, "session": "", "killzone": None, "news_next": None,
    }
    sig.update(over)
    return sig


def closed_trade(sid, status, r_result, opened_at, closed_at, expires_at=None, kind="forex", symbol="EURUSD"):
    return {
        "id": sid, "symbol": symbol, "name": symbol, "kind": kind, "side": "long",
        "type": "INTRADAY", "entry": 100.0, "sl": 95.0, "tp": 110.0, "tp1": 110.0,
        "tp2": 115.0, "risk": 5.0, "current_sl": 95.0, "tp1_hit": False,
        "management": [], "lot": 0.1, "risk_usd": 50.0, "account": 10000.0,
        "opened_at": opened_at, "closed_at": closed_at,
        "expires_at": expires_at or (datetime.fromisoformat(closed_at) + timedelta(hours=1)).isoformat(),
        "status": status, "r_result": r_result, "close_price": 100.0,
        "patterns": ["test"], "zone": {"top": 101.0, "bottom": 99.0, "touches": 2}, "plan": {},
    }


def load_cfg():
    path = os.path.join(os.path.dirname(__file__), "..", "trading_agent", "config.json")
    with open(path) as fh:
        return json.load(fh)


def _run_fake_scan(tmp, now, raw, symbol, state):
    """Draait main.run_scan met nepdata en een nep-orkestrator die altijd een signaal geeft."""
    from trading_agent import main
    state_path = os.path.join(tmp, "state.json")
    with open(state_path, "w") as fh:
        json.dump(state, fh)
    out_dir = os.path.join(tmp, "out")
    files_dir = os.path.join(tmp, "files")
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(files_dir, exist_ok=True)
    cfg = main.load_cfg()
    fake_fetch = {}
    for inst in cfg["instruments"]:
        if inst["symbol"] == symbol:
            fake_fetch[inst["symbol"]] = {"ok": True, "raw": raw}
        else:
            fake_fetch[inst["symbol"]] = {"ok": False, "error": "test"}

    def fake_analyze(inst, raw_, cfg_, now_, ns, account, risk_pct):
        sig = {
            "side": "long", "type": "INTRADAY", "entry": 1.0, "sl": 0.999,
            "tp1": 1.002, "tp2": 1.003, "tp": 1.002, "risk": 0.001, "rr": 2.0,
            "rr_tp2": 3.0, "patterns": ["test"],
            "zone": {"top": 1.01, "bottom": 0.99, "touches": 2},
            "quality": 80, "plan": {}, "min_quality": 70,
        }
        a = {
            "symbol": inst["symbol"], "name": inst["name"], "kind": inst["kind"],
            "ok": True, "price": 1.0, "change_pct": 0.0, "spark": [], "setups": [],
            "checks": [], "agents": [], "signal": sig, "verdict": "BUY",
            "status": "BUY · Intraday", "status_kind": "signal", "quality": 80,
            "style": "INTRADAY", "entry_tf": "1H", "notes": [], "reason": "", "note": "",
            "_ns": {"available": True, "blocked": False, "blocked_by": None, "next": None, "minutes_to_next": None},
            "_sess": {"active": [], "killzone": None},
        }
        ctx = {
            "tf": {"1H": {"candles": [], "atr": 0.001}, "4H": {"candles": [], "atr": 0.001}},
            "price": 1.0, "sess": {"market_open": True, "active": [], "killzone": None},
            "raw": raw_,
        }
        return a, ctx

    news_stub = {"available": True, "blocked": False, "blocked_by": None, "next": None, "minutes_to_next": None}
    with patch.object(main, "STATE_PATH", state_path), \
            patch.object(main, "OUT_DIR", out_dir), \
            patch.object(main, "FILES_DIR", files_dir), \
            patch.object(main.data_mod, "fetch_all", lambda instruments: fake_fetch), \
            patch.object(main.news_mod, "load_calendar", lambda cfg_: ([], "test")), \
            patch.object(main.news_mod, "news_status", lambda *a, **k: news_stub), \
            patch.object(main.orchestrator, "analyze_symbol", fake_analyze), \
            patch.object(main.report, "build_console", lambda r: ""), \
            patch.object(main.report, "build_markdown", lambda r, c: "md"), \
            patch.object(main.report, "build_html", lambda r, c: "html"):
        result = main.run_scan(cfg, now=now, notify=False, quiet=True)
    with open(state_path) as fh:
        new_state = json.load(fh)
    return result, new_state


class MarktEnFeestdagenTest(unittest.TestCase):
    def test_kerst_25_december_markt_dicht(self):
        from trading_agent import sessions
        s = sessions.session_info(utc(2026, 12, 25, 13, 18), "forex")
        self.assertFalse(s["market_open"])
        self.assertIn("Eerste Kerstdag", s.get("closed_reason") or "")
        # Crypto handelt 24/7.
        self.assertTrue(sessions.session_info(utc(2026, 12, 25, 13, 18), "crypto")["market_open"])

    def test_kerstavond_vroege_sluiting(self):
        from trading_agent import sessions
        before = sessions.session_info(utc(2026, 12, 24, 21, 30), "forex")
        after = sessions.session_info(utc(2026, 12, 24, 22, 30), "forex")
        self.assertTrue(before["market_open"])
        self.assertFalse(after["market_open"])
        self.assertIn("vroege sluiting", after.get("closed_reason") or "")

    def test_weekend_markt_dicht_en_zondagavond_open(self):
        from trading_agent import sessions
        self.assertFalse(sessions.session_info(utc(2026, 12, 26, 12, 0), "forex")["market_open"])
        self.assertFalse(sessions.session_info(utc(2026, 12, 27, 12, 0), "forex")["market_open"])
        self.assertTrue(sessions.session_info(utc(2026, 12, 27, 22, 30), "forex")["market_open"])


class PoortInScanTest(unittest.TestCase):
    def test_geen_updates_en_geen_nieuw_signaal_kerst(self):
        now = utc(2026, 12, 25, 13, 18)
        state = {"signals": [open_trade(now)]}
        with tempfile.TemporaryDirectory() as tmp:
            result, new_state = _run_fake_scan(tmp, now, simple_raw(utc(2026, 12, 24, 21, 55)), "EURUSD", state)
        self.assertEqual(len(new_state["signals"]), 1)
        self.assertEqual(result["new_signals"], [])
        self.assertEqual(new_state["signals"][0]["status"], "OPEN")
        self.assertIsNone(new_state["signals"][0]["closed_at"])

    def test_geen_updates_en_geen_nieuw_signaal_weekend(self):
        now = utc(2026, 12, 26, 12, 0)
        state = {"signals": [open_trade(now)]}
        with tempfile.TemporaryDirectory() as tmp:
            result, new_state = _run_fake_scan(tmp, now, simple_raw(now - timedelta(minutes=5)), "EURUSD", state)
        self.assertEqual(len(new_state["signals"]), 1)
        self.assertEqual(result["new_signals"], [])
        self.assertEqual(new_state["signals"][0]["status"], "OPEN")

    def test_geen_updates_en_geen_nieuw_signaal_oude_data(self):
        now = utc(2026, 12, 28, 10, 0)  # maandag, markt open
        state = {"signals": [open_trade(now)]}
        old_raw = simple_raw(utc(2026, 12, 24, 21, 55))
        with tempfile.TemporaryDirectory() as tmp:
            result, new_state = _run_fake_scan(tmp, now, old_raw, "EURUSD", state)
        self.assertEqual(len(new_state["signals"]), 1)
        self.assertEqual(result["new_signals"], [])
        self.assertEqual(new_state["signals"][0]["status"], "OPEN")

    def test_verse_data_open_markt_maakt_wel_signaal(self):
        now = utc(2026, 12, 28, 10, 0)
        state = {"signals": []}
        fresh_raw = simple_raw(now - timedelta(minutes=5))
        with tempfile.TemporaryDirectory() as tmp:
            result, new_state = _run_fake_scan(tmp, now, fresh_raw, "EURUSD", state)
        self.assertEqual(len(new_state["signals"]), 1)
        self.assertEqual(len(result["new_signals"]), 1)

    def test_krypto_mag_in_weekend_bij_verse_data(self):
        now = utc(2026, 12, 27, 12, 0)  # zondag
        state = {"signals": []}
        fresh_raw = simple_raw(now - timedelta(minutes=5), price=50000.0)
        with tempfile.TemporaryDirectory() as tmp:
            result, new_state = _run_fake_scan(tmp, now, fresh_raw, "BTCUSD", state)
        self.assertEqual(len(new_state["signals"]), 1)

    def test_zondag_expiry_niet_op_oude_koers(self):
        # XAUUSD SWING verloopt zondag 27-12 08:01 UTC; dan is de markt dicht.
        sunday_morning = utc(2026, 12, 27, 8, 5)
        sig = open_trade(sunday_morning, symbol="XAUUSD", name="Goud", kind="metal",
                         type="SWING", entry=1.0, sl=0.99, tp=1.02, tp1=1.02, tp2=1.03,
                         risk=0.01, current_sl=0.99,
                         opened_at="2026-12-22T08:01:28+00:00",
                         expires_at="2026-12-27T08:01:28+00:00")
        state = {"signals": [sig]}
        stale_raw = simple_raw(utc(2026, 12, 24, 21, 55))
        with tempfile.TemporaryDirectory() as tmp:
            _, after_morning = _run_fake_scan(tmp, sunday_morning, stale_raw, "XAUUSD", state)
        self.assertEqual(after_morning["signals"][0]["status"], "OPEN")
        # Zondagavond 22:30 UTC (17:30 New York) is de markt weer open met verse data.
        sunday_evening = utc(2026, 12, 27, 22, 30)
        fresh_raw = simple_raw(sunday_evening - timedelta(minutes=5))
        with tempfile.TemporaryDirectory() as tmp:
            _, after_evening = _run_fake_scan(tmp, sunday_evening, fresh_raw, "XAUUSD", after_morning)
        closed = after_evening["signals"][0]
        self.assertEqual(closed["status"], "EXPIRED")
        self.assertEqual(closed["close_price"], 1.0)  # verse prijs, niet de oude
        self.assertEqual(closed["closed_at"], sunday_evening.isoformat())


class ReviewerVersheidTest(unittest.TestCase):
    def _review(self, style, entry_tf, age_minutes):
        from trading_agent import sessions
        from trading_agent.agents import reviewer
        now = utc(2026, 12, 22, 12, 0)
        inst = {"symbol": "EURUSD", "kind": "forex"}
        tf = {
            "1H": {"last_t": now - timedelta(minutes=age_minutes if entry_tf == "1H" else 10),
                   "ema20": 1.099, "atr": 0.002},
            "4H": {"last_t": now - timedelta(minutes=age_minutes if entry_tf == "4H" else 10),
                   "ema20": 1.099, "atr": 0.002},
        }
        ctx = {"inst": inst, "now": now, "price": 1.1, "sess": sessions.session_info(now, "forex"),
               "trends": {"1D": ("up", "")}, "tf": tf}
        sig = {"side": "long", "entry": 1.1, "sl": 1.095, "risk": 0.005, "quality": 85, "quality_parts": []}
        idea = {"type": style, "entry_tf": entry_tf, "quality": 85, "min_quality": 70, "signal": sig}
        risk = {"ok": True, "checks": [{"ok": True, "label": "stop"}], "rr": 2.0,
                "tp1": 1.11, "tp2": 1.115, "rr_tp2": 3.0, "plan": {}}
        news_info = {"blocked": False, "blocked_by": None, "next": None}
        return reviewer.review(ctx, idea, risk, news_info, load_cfg())

    def test_reviewer_verwerpt_1h_data_ouder_dan_3_uur(self):
        res = self._review("INTRADAY", "1H", 210)
        self.assertEqual(res["verdict"], "VETO")
        self.assertTrue(any("verouderd" in o for o in res["objections"]))

    def test_reviewer_verwerpt_4h_data_ouder_dan_9_uur(self):
        res = self._review("SWING", "4H", 565)
        self.assertEqual(res["verdict"], "VETO")
        self.assertTrue(any("verouderd" in o for o in res["objections"]))


class LiveEntryPrijsTest(unittest.TestCase):
    def test_entry_is_nieuwste_5m_koers(self):
        from trading_agent.agents import context
        now = utc(2026, 12, 22, 21, 58)
        inst = {"symbol": "EURUSD", "kind": "forex", "zones": {}}
        raw = {
            "1d": [bar(utc(2026, 12, 21, 0, 0), 1.07, 1.08, 1.06, 1.07)],
            "1h": [bar(utc(2026, 12, 22, 19, 0), 1.07, 1.0705, 1.0695, 1.0700),
                   bar(utc(2026, 12, 22, 21, 0), 1.07, 1.0702, 1.0698, 1.0700)],
            "15m": [bar(utc(2026, 12, 22, 21, 45), 1.0705, 1.0715, 1.0705, 1.0710)],
            "5m": [bar(utc(2026, 12, 22, 21, 50), 1.0710, 1.0715, 1.0708, 1.0711),
                   bar(utc(2026, 12, 22, 21, 55), 1.0711, 1.0715, 1.0710, 1.0712)],
        }
        ctx = context.build(inst, raw, now)
        self.assertEqual(ctx["price"], 1.0712)

    def test_engine_entry_is_nieuwste_5m_koers(self):
        from trading_agent import engine
        now = utc(2026, 12, 22, 21, 58)
        inst = {
            "symbol": "EURUSD", "name": "EUR/USD", "kind": "forex",
            "zones": {k: {"tol_pct": 0.1, "max_width_pct": 0.4} for k in ("1D", "4H", "1H", "15M")},
            "lookback": {"4H": 8, "1H": 10, "15M": 16, "5M": 24},
        }
        raw = {
            "1d": series(utc(2026, 12, 21, 0, 0), 1440, 40, 1.07),
            "1h": series(utc(2026, 12, 22, 21, 0), 60, 80, 1.0700),
            "15m": series(utc(2026, 12, 22, 21, 45), 15, 60, 1.07),
            "5m": [bar(utc(2026, 12, 22, 21, 45), 1.07, 1.0715, 1.07, 1.0712),
                   bar(utc(2026, 12, 22, 21, 55), 1.0712, 1.0715, 1.071, 1.0712)],
        }
        news = {"available": True, "blocked": False, "blocked_by": None, "next": None, "minutes_to_next": None}
        res = engine.analyze(inst, raw, load_cfg(), now, news, 10000.0, 0.5)
        self.assertEqual(res["price"], 1.0712)


class StopTussenScansTest(unittest.TestCase):
    def _ctx(self, closed4h, raw, price, atr=1.0):
        return {"EURUSD": {"tf": {"4H": {"candles": closed4h, "atr": atr},
                                  "1H": {"candles": [], "atr": atr}},
                           "price": price, "raw": raw}}

    def test_stop_tussen_twee_scans_swing(self):
        from trading_agent import main
        now = utc(2026, 12, 22, 20, 20)
        sig = open_trade(now, type="SWING", side="long", entry=100.0, sl=95.0, risk=5.0,
                         tp=110.0, tp1=110.0, tp2=115.0, current_sl=95.0,
                         opened_at=(now - timedelta(hours=6)).isoformat(),
                         last_checked_at=utc(2026, 12, 22, 20, 5).isoformat(),
                         expires_at=(now + timedelta(days=2)).isoformat())
        closed4h = [bar(utc(2026, 12, 22, 12, 0), 100, 105, 99, 101),
                    bar(utc(2026, 12, 22, 16, 0), 100, 105, 99, 101)]
        # 5M-candle om 20:10 zakt onder de stop (95) en sluit terug boven de stop.
        raw5 = []
        t = utc(2026, 12, 22, 19, 0)
        while t <= now:
            if t == utc(2026, 12, 22, 20, 10):
                raw5.append(bar(t, 101, 102, 94, 96))
            else:
                raw5.append(bar(t, 101, 102, 100, 101))
            t += timedelta(minutes=5)
        state = {"signals": [sig]}
        main.update_open_signals(state, self._ctx(closed4h, {"5m": raw5}, 101.0), load_cfg(), now)
        self.assertEqual(state["signals"][0]["status"], "LOSS")
        self.assertAlmostEqual(state["signals"][0]["close_price"], 95.0)

    def test_stop_gap_vult_op_open_prijs(self):
        from trading_agent import main
        now = utc(2026, 12, 22, 20, 20)
        sig = open_trade(now, type="SWING", side="long", entry=100.0, sl=95.0, risk=5.0,
                         tp=110.0, tp1=110.0, tp2=115.0, current_sl=95.0,
                         opened_at=(now - timedelta(hours=6)).isoformat(),
                         last_checked_at=utc(2026, 12, 22, 16, 5).isoformat(),
                         expires_at=(now + timedelta(days=2)).isoformat())
        closed4h = [bar(utc(2026, 12, 22, 12, 0), 100, 105, 99, 101),
                    bar(utc(2026, 12, 22, 16, 0), 100, 105, 90, 101)]
        raw5 = []
        t = utc(2026, 12, 22, 16, 0)
        while t <= now:
            if t == utc(2026, 12, 22, 18, 0):
                raw5.append(bar(t, 93, 94, 92, 93))   # gap onder de stop (95)
            elif t < utc(2026, 12, 22, 18, 0):
                raw5.append(bar(t, 100, 101, 99, 100))
            else:
                raw5.append(bar(t, 100, 101, 99, 100))
            t += timedelta(minutes=5)
        state = {"signals": [sig]}
        main.update_open_signals(state, self._ctx(closed4h, {"5m": raw5}, 101.0), load_cfg(), now)
        closed = state["signals"][0]
        self.assertEqual(closed["status"], "LOSS")
        self.assertAlmostEqual(closed["close_price"], 93.0)
        self.assertLess(closed["r_result"], -1.0)

    def test_koers_voor_entry_telt_niet_mee(self):
        # Entry om 20:12:30 valt in de lopende 5M-candle van 20:10-20:15.
        # De extreme high (120) en low (90) van die candle liggen vóór de entry
        # en mogen nooit stop (95) of TP2 (115) raken.
        from trading_agent import main
        now = utc(2026, 12, 22, 20, 20)
        opened = utc(2026, 12, 22, 20, 12, 30)
        sig = open_trade(now, type="INTRADAY", side="long", entry=100.0, sl=95.0, risk=5.0,
                         tp=110.0, tp1=110.0, tp2=115.0, current_sl=95.0,
                         opened_at=opened.isoformat(),
                         expires_at=(now + timedelta(days=1)).isoformat())
        sig.pop("last_checked_at", None)
        closed1h = [bar(utc(2026, 12, 22, 19, 0), 100, 101, 99, 100)]  # sloot vóór entry
        raw5 = [
            bar(utc(2026, 12, 22, 20, 0), 100, 101, 99, 100),
            bar(utc(2026, 12, 22, 20, 5), 100, 101, 99, 100),
            bar(utc(2026, 12, 22, 20, 10), 100, 120, 90, 101),  # entry-candle: vóór 20:12:30
            bar(utc(2026, 12, 22, 20, 15), 101, 102, 100, 101),
            bar(utc(2026, 12, 22, 20, 20), 101, 102, 100, 101),
        ]
        ctx = {"EURUSD": {"tf": {"1H": {"candles": closed1h, "atr": 1.0},
                                  "4H": {"candles": [], "atr": 1.0}},
                           "price": 101.0, "raw": {"5m": raw5}}}
        state = {"signals": [sig]}
        main.update_open_signals(state, ctx, load_cfg(), now)
        s = state["signals"][0]
        self.assertEqual(s["status"], "OPEN")
        self.assertFalse(s["tp1_hit"])
        self.assertEqual(s.get("management") or [], [])
        self.assertEqual(s["last_checked_at"], now.isoformat())

    def test_stop_na_kerstvakantie_met_oude_last_checked(self):
        from trading_agent import main
        now = utc(2026, 12, 28, 22, 5)  # maandag, markt weer open
        sig = open_trade(now, type="INTRADAY", side="long", entry=100.0, sl=95.0, risk=5.0,
                         tp=110.0, tp1=110.0, tp2=115.0, current_sl=95.0,
                         opened_at=utc(2026, 12, 24, 20, 0).isoformat(),
                         last_checked_at=utc(2026, 12, 25, 13, 18).isoformat(),
                         expires_at=utc(2026, 12, 29, 12, 0).isoformat())
        bars15 = []
        t = utc(2026, 12, 24, 12, 0)
        while t <= utc(2026, 12, 24, 21, 45):
            if t == utc(2026, 12, 24, 21, 30):
                bars15.append(bar(t, 100, 101, 94, 96))  # stop geraakt voor vroege sluiting
            else:
                bars15.append(bar(t, 100, 101, 99, 100))
            t += timedelta(minutes=15)
        t = utc(2026, 12, 28, 21, 0)
        while t <= utc(2026, 12, 28, 22, 0):
            bars15.append(bar(t, 101, 102, 100, 101))
            t += timedelta(minutes=15)
        state = {"signals": [sig]}
        ctx = {"EURUSD": {"tf": {"1H": {"candles": [], "atr": 1.0}},
                          "price": 101.0, "raw": {"15m": bars15}}}
        main.update_open_signals(state, ctx, load_cfg(), now)
        closed = state["signals"][0]
        self.assertEqual(closed["status"], "LOSS")
        self.assertAlmostEqual(closed["close_price"], 95.0)


class BetrouwbaarheidEnStatsTest(unittest.TestCase):
    def _state(self):
        return {"signals": [
            closed_trade("R1", "WIN", 1.0, "2026-12-22T10:00:00+00:00", "2026-12-22T11:00:00+00:00"),
            closed_trade("R2", "LOSS", -1.0, "2026-12-22T12:00:00+00:00", "2026-12-22T13:00:00+00:00"),
            # oude entryprijs (legacy) — 10 min na geldigheid afgesloten
            closed_trade("EURUSD-1798146880", "EXPIRED", 0.5, "2026-12-24T21:14:40+00:00",
                         "2026-12-24T21:30:00+00:00", expires_at="2026-12-24T21:20:00+00:00"),
            # verlopen, maar pas 3u11 later afgesloten
            closed_trade("S4", "EXPIRED", -0.41, "2026-12-20T23:12:59+00:00",
                         "2026-12-22T02:23:37+00:00", expires_at="2026-12-21T23:12:59+00:00"),
            # geopend op Eerste Kerstdag
            closed_trade("S5", "EXPIRED", 0.2, "2026-12-25T01:25:20+00:00",
                         "2026-12-25T02:00:00+00:00", expires_at="2026-12-25T03:00:00+00:00"),
        ]}

    def test_stats_met_en_zonder_onbetrouwbaar(self):
        from trading_agent import main
        st = main.stats_of(self._state())
        self.assertEqual(st["closed"], 5)
        self.assertAlmostEqual(st["total_r"], 0.29)
        self.assertEqual(st["unreliable"]["closed"], 3)
        rel = st["without_unreliable"]
        self.assertEqual(rel["closed"], 2)
        self.assertAlmostEqual(rel["total_r"], 0.0)
        self.assertEqual(rel["win_rate"], 50.0)
        self.assertEqual(rel["avg_r"], 0.0)

    def test_trades_gemarkeerd_en_historie_blijft(self):
        from trading_agent import main, reliability
        state = self._state()
        before = len(state["signals"])
        reliability.annotate(state)
        self.assertEqual(len(state["signals"]), before)
        flags = {s["id"]: s.get("unreliable", False) for s in state["signals"]}
        self.assertFalse(flags["R1"])
        self.assertFalse(flags["R2"])
        self.assertTrue(flags["EURUSD-1798146880"])
        self.assertTrue(flags["S4"])
        self.assertTrue(flags["S5"])
        bad, why = reliability.is_unreliable(state["signals"][3])
        self.assertTrue(bad)
        self.assertIn("later afgesloten", why)

    def test_rapport_toont_met_en_zonder_onbetrouwbaar(self):
        from trading_agent import main, report
        state = self._state()
        main.reliability.annotate(state)
        now = utc(2026, 12, 25, 14, 0)
        result = {
            "generated_at": now.isoformat(),
            "session": {"active": ["Londen"], "market_open": True, "weekend": False,
                        "closed_reason": None, "killzone": None},
            "news": {"source": "test", "available": True},
            "account": 10000.0, "risk_pct": 0.5, "daily": {"r_today": 0.0},
            "instruments": [], "signals": state["signals"],
            "stats": main.stats_of(state), "new_signals": [],
        }
        cfg = load_cfg()
        md = report.build_markdown(result, cfg)
        self.assertIn("Onbetrouwbaar", md)
        self.assertIn("Zonder onbetrouwbare trades", md)
        html = report.build_html(result, cfg)
        self.assertIn("Onbetrouwbaar", html)
        self.assertIn("onbetrouwbaar", html)
        self.assertIn("Totaal R zonder onbetrouwbaar", html)


if __name__ == "__main__":
    unittest.main()
