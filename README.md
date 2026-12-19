# SENTINEL — multi-agent handelssignalen met het SENTINEL-team

SENTINEL is een regelgebaseerd handelssignaal-systeem voor XAUUSD (goud), BTCUSD en
major forexparen. Vijf gespecialiseerde agentrollen analyseren de markt onder leiding
van de SENTINEL-orkestrator. Het eindoordeel is **BUY**, **SELL** of **NO TRADE**, altijd
met onderbouwde entry, stop-loss, TP1, TP2, handelsstijl en kwaliteitsscore.

Geen broker-koppeling: signalen worden als paper-trades gevolgd.
Kwaliteit boven kwantiteit. Geen winstgarantie. Educatief, geen financieel advies.

## Het SENTINEL-team

| Rol | Verantwoordelijkheid |
|---|---|
| **SENTINEL — orkestrator** | Coördineert de analyses en bepaalt het eindoordeel |
| **Agent 1 — Marktanalist** | Trend, structuur en marktregime op D1/H4/H1/M15/M5 |
| **Agent 2 — Entry-specialist** | Entryzones, prijsactie, afwijzing, bevestiging en timing per stijl |
| **Agent 3 — Risk-manager** | SL, TP1, TP2, risk:reward, positiegrootte en beheerplan |
| **Agent 4 — Independent Reviewer** | Zoekt fouten en tegenargumenten; **kan een signaal tegenhouden** |
| **Agent 5 — Trade-manager** | Bewaakt open posities: break-even, winstbescherming en trailing |

De markt bepaalt de handelsstijl. Elke scan onderzoekt swing, intraday én scalp:

- **Swing:** dagtrend, daily zone, 4H entry — geldig tot 120 uur.
- **Intraday:** dagtrend, 4H zone, 1H entry — alleen in Londen/New York, 24 uur geldig.
- **Scalp:** 4H trend met 1H-filter, 15M zone, 5M entry — alleen in de killzone, 4 uur geldig.

Een setup moet compleet zijn (trend, zone, afwijzing, bevestiging, stop voorbij de
zone, niet te ver weggelopen) én een kwaliteitsscore van minimaal
`min_quality_score` (standaard 65/100) halen. Anders: **NO TRADE**.

De kwaliteitsscore telt op: setup compleet (50), trendbevestiging op hogere
tijdframes (+10 per timeframe), Fibonacci-confluentie 50–61,8% (+10), zone met
3+ reacties (+5), sterk afwijkingspatroon (+5), actieve sessie/killzone (+5), met
een kleine aftrek als de prijs al deels van de zone is weggelopen.

De **Independent Reviewer** controleert onder meer: hoog-impact nieuws, versheid
van data, rekenkundige juistheid van prijzen/SL/TP/RR, dagtrendconflict,
overextensie (afstand tot 20-EMA in ATR), sessie en kwaliteitsdrempel. Eén
gegrond bezwaar is genoeg voor een veto — ook als de andere agents positief zijn.

## Dynamische stop-loss (Trade-manager)

De stop wordt niet verplaatst bij een vast aantal pips, maar op adaptieve
beschermingsniveaus (R = initiële stopafstand, ATR = volatiliteitsmaat):

1. **Break-even** bij +1,0R winst: stop naar entry.
2. **Structuurbeveiliging** vanaf +0,5R: stop naar de laatste swingbodem/-top
   plus 0,5×ATR buffer, maar alleen als dat winst vastlegt.
3. **TP1 op 2R:** 50% deelwinst en stop naar entry +0,5R (winstlock).
4. **Trailing na TP1:** stop volgt prijs en structuur met 1,5×ATR afstand,
   op weg naar **TP2 op 3R**.
5. De stop gaat **nooit terug**. Bij elke stap wordt het besluit gelogd.

## Draaien

### Optie A — gratis in de cloud (aanbevolen, geen laptop nodig)

Zie [HOSTING-GRATIS.md](HOSTING-GRATIS.md): GitHub Actions start elke 15 minuten
een scan; het beveiligde dashboard staat op GitHub Pages (versleuteld met je
wachtwoord). Kosten: € 0. Je hebt een gratis GitHub-account nodig.

### Optie B — oude laptop of eigen computer

Zie [HANDLEIDING-LAPTOP.md](HANDLEIDING-LAPTOP.md). Start met
`Start-Sentinel-Windows.bat` of `start-sentinel-mac-linux.command`.
Dashboard: http://localhost:3000, login `markas82` (aan te passen via
"Wachtwoord wijzigen").

### Handmatig (ontwikkelaars)

Alleen Python 3 (standaardbibliotheek, geen pip-pakketten, geen API-sleutels):

```
python3 -m trading_agent.main scan            # eenmalige scan
python3 -m trading_agent.main scan --at 2026-12-16T09:00:00Z   # replay
python3 -m trading_agent.main watch --interval 300 --notify    # blijven scannen
python3 -m trading_agent.serve                # dashboard met login op poort 3000
```

Optioneel Telegram: omgevingsvariabelen `TELEGRAM_BOT_TOKEN` en `TELEGRAM_CHAT_ID`.

## Configuratie (`trading_agent/config.json`)

- `account_size_usd` (10.000), `risk_per_trade_pct` (1,0), `max_signals_per_symbol_per_day` (2),
  `max_total_open_risk_pct` (3,0)
- `min_quality_score` (65), `min_rr` (2,0)
- `management`: `be_trigger_r` (1,0), `structure_trigger_r` (0,5), `tp1_r` (2,0),
  `tp2_r` (3,0), `tp1_partial_pct` (50), `tp1_lock_r` (0,5), `trail_atr` (1,5),
  `swing_buffer_atr` (0,5)
- `reviewer`: `max_ema_atr` (3,0) en `stale_minutes` per timeframe
- `news`: zwarte lijst rond hoog-impact nieuws (±30 min), strikt als de kalender ontbreekt
- `instruments`: symbolen met zones, lookbacks en databron

## Bestanden

- `trading_agent/agents/` — SENTINEL-team: `context.py`, `market_analyst.py`,
  `entry_specialist.py`, `risk_manager.py`, `reviewer.py`, `trade_manager.py`,
  `orchestrator.py`
- `trading_agent/main.py` — scan, watch, gates, paper-tracking, Telegram
- `trading_agent/report.py` — console, markdown en HTML-dashboard
- `trading_agent/data.py` — Yahoo Finance (goud/forex) en Binance (BTC), D1/1H/15M/5M
- `trading_agent/indicators.py` — resample, ATR, EMA, swings, trend, zones, Fibonacci
- `trading_agent/news.py`, `sessions.py`, `risk.py`, `engine.py`
- `trading_agent/serve.py` + `login.json` — lokaal dashboard met login (niet in de cloud-zip)
- `tools/build_site.py` — bouwt het versleutelde statische dashboard (`site/index.html`)
- `.github/workflows/sentinel.yml` — gratis cron-schema (elke 15 min) + Pages-publicatie
- `HANDLEIDING-LAPTOP.md`, `HOSTING-GRATIS.md`
