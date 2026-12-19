"""Marktdata ophalen: biquote.io als hoofd bron, Binance voor BTC,
Yahoo Finance alleen als terugvaloptie.

biquote.io is gratis, zonder API-sleutel en zonder registratie. Het levert
goud als spot XAUUSD (geen futures-proxy), forex en crypto, met candles van
1 dag tot 5 minuten (ook 30 minuten). Bij een fout of 429 schakelt de agent
over op Yahoo. Een oude schijfcache dient als laatste vangnet.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(ROOT, "data_cache")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/125.0 Safari/537.36")
HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]
BIQUOTE = "https://biquote.io/api/{symbol}/ohlc?interval={interval}&limit={limit}"


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8")


def _cache_path(name):
    os.makedirs(CACHE_DIR, exist_ok=True)
    return os.path.join(CACHE_DIR, name)


def _read_cache(name, ttl, allow_stale=False):
    path = _cache_path(name)
    if not os.path.exists(path):
        return None
    if not allow_stale and time.time() - os.path.getmtime(path) >= ttl:
        return None
    try:
        with open(path) as fh:
            return json.load(fh)
    except Exception:
        return None


def _write_cache(name, data):
    with open(_cache_path(name), "w") as fh:
        json.dump(data, fh)


def _request_json(url, tries=2):
    """GET met korte backoff bij 429/5xx."""
    err = None
    for attempt in range(tries):
        try:
            return json.loads(_get(url))
        except urllib.error.HTTPError as exc:
            err = exc
            if exc.code in (429, 500, 502, 503):
                time.sleep(3 + attempt * 5)
                continue
            raise
        except Exception as exc:
            err = exc
            time.sleep(1.5)
    raise err


def fetch_biquote(symbol, interval, limit=1000, ttl=120):
    """OHLC-candles van biquote.io (nieuwste eerst in de reactie)."""
    name = f"biquote_{symbol}_{interval}_{limit}.json"
    env = _read_cache(name, ttl)
    if env is None:
        url = BIQUOTE.format(symbol=urllib.parse.quote(symbol), interval=interval, limit=limit)
        try:
            env = _request_json(url)
            _write_cache(name, env)
        except Exception:
            env = _read_cache(name, ttl, allow_stale=True)
            if env is None:
                raise
    out = []
    for b in env.get("bars") or []:
        try:
            t = datetime.fromisoformat(str(b["openTime"]).replace("Z", "+00:00")).astimezone(timezone.utc)
            o, h, l, c = float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"])
        except (KeyError, TypeError, ValueError):
            continue
        out.append({"t": t, "o": o, "h": h, "l": l, "c": c})
    out.sort(key=lambda x: x["t"])
    return out


def fetch_raw(yahoo, interval, range_, ttl=300):
    """Yahoo chart-endpoint met schijfcache en vangnet voor oude cache."""
    safe = "".join(ch if ch.isalnum() else "_" for ch in yahoo)
    name = f"{safe}_{interval}_{range_}.json"
    fresh = _read_cache(name, ttl)
    if fresh is not None:
        return fresh
    last = None
    for host in HOSTS:
        url = (f"https://{host}/v8/finance/chart/" + urllib.parse.quote(yahoo, safe="")
               + f"?interval={interval}&range={range_}")
        try:
            data = _request_json(url)
            _write_cache(name, data)
            return data
        except Exception as exc:
            last = exc
    stale = _read_cache(name, ttl, allow_stale=True)
    if stale is not None:
        return stale
    raise last


def parse_candles(data):
    res = (data.get("chart") or {}).get("result")
    if not res:
        return []
    res = res[0]
    ts = res.get("timestamp") or []
    quote = (res.get("indicators") or {}).get("quote") or [{}]
    q = quote[0]
    out = []
    for i, t in enumerate(ts):
        try:
            o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        except (KeyError, IndexError):
            continue
        if None in (o, h, l, c):
            continue
        out.append({"t": datetime.fromtimestamp(t, timezone.utc),
                    "o": float(o), "h": float(h), "l": float(l), "c": float(c)})
    out.sort(key=lambda x: x["t"])
    dedup = []
    for c in out:
        if dedup and dedup[-1]["t"] == c["t"]:
            dedup[-1] = c
        else:
            dedup.append(c)
    return dedup


def fetch_binance(symbol, interval, limit, ttl=120):
    """Spot candles van Binance (openbaar, geen sleutel)."""
    name = f"binance_{symbol}_{interval}_{limit}.json"
    raw = _read_cache(name, ttl)
    if raw is None:
        url = (f"https://data-api.binance.vision/api/v3/klines?symbol={symbol}"
               f"&interval={interval}&limit={limit}")
        try:
            raw = _request_json(url)
            _write_cache(name, raw)
        except Exception:
            raw = _read_cache(name, ttl, allow_stale=True)
            if raw is None:
                raise
    out = []
    for r in raw:
        out.append({"t": datetime.fromtimestamp(r[0] / 1000, timezone.utc),
                    "o": float(r[1]), "h": float(r[2]), "l": float(r[3]), "c": float(r[4])})
    out.sort(key=lambda x: x["t"])
    return out


RANGES = {"1d": "1y", "1h": "90d", "30m": "60d", "15m": "30d", "5m": "5d"}
BINANCE_LIMITS = {"1d": 400, "1h": 1000, "30m": 1000, "15m": 1000, "5m": 1000}
BIQUOTE_LIMIT = 1000
KEYS = ("1d", "1h", "30m", "15m", "5m")
OPTIONAL_KEYS = ("30m", "5m")


def fetch_instrument(inst, ttl=120):
    """Daily, 1H, 30M, 15M en 5M candles (4H wordt uit 1H gemaakt)."""
    # 1. BTC: Binance spot
    if inst.get("binance"):
        try:
            raw = {}
            for key in KEYS:
                try:
                    raw[key] = fetch_binance(inst["binance"], key, BINANCE_LIMITS[key], ttl=ttl)
                except Exception:
                    if key in OPTIONAL_KEYS:
                        raw[key] = []
                    else:
                        raise
            if raw["1h"] and raw["1d"] and raw["15m"]:
                return raw
        except Exception:
            pass
    # 2. biquote.io (goud als spot XAUUSD, forex en crypto)
    try:
        bq_symbol = inst.get("biquote") or inst["symbol"]
        raw = {}
        for key in KEYS:
            try:
                raw[key] = fetch_biquote(bq_symbol, key, BIQUOTE_LIMIT, ttl=ttl)
            except Exception:
                if key in OPTIONAL_KEYS:
                    raw[key] = []
                else:
                    raise
        if raw["1h"] and raw["1d"] and raw["15m"]:
            return raw
    except Exception:
        pass
    # 3. Yahoo Finance als terugvaloptie
    raw = {}
    for key in KEYS:
        try:
            raw[key] = parse_candles(fetch_raw(inst["yahoo"], key, RANGES[key], ttl=ttl))
        except Exception:
            if key in OPTIONAL_KEYS:
                raw[key] = []  # 30M/5M zijn timing-timeframes; de rest blijft bruikbaar
            else:
                raise
        time.sleep(0.4)  # vriendelijk voor de limiet van Yahoo
    return raw


def fetch_all(instruments, ttl=120):
    """Maximaal 3 tegelijk ophalen; geeft per symbool candles of een fout terug."""
    result = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        futs = {pool.submit(fetch_instrument, inst, ttl): inst["symbol"] for inst in instruments}
        for fut, sym in futs.items():
            try:
                result[sym] = {"ok": True, "raw": fut.result()}
            except Exception as exc:
                result[sym] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    return result
