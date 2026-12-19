"""Candles, swings, trend, ATR en zones."""
from datetime import datetime, timezone


# ---------- candles ----------
def resample(candles, hours):
    """1H candles samenvoegen tot 4H candles (UTC-blokken)."""
    step = hours * 3600
    out = []
    cur = None
    for c in candles:
        ts = c["t"].timestamp()
        bucket = int(ts // step) * step
        if cur is None or cur["bucket"] != bucket:
            if cur is not None:
                out.append(cur["candle"])
            cur = {"bucket": bucket,
                   "candle": {"t": datetime.fromtimestamp(bucket, timezone.utc),
                              "o": c["o"], "h": c["h"], "l": c["l"], "c": c["c"]}}
        else:
            k = cur["candle"]
            k["h"] = max(k["h"], c["h"])
            k["l"] = min(k["l"], c["l"])
            k["c"] = c["c"]
    if cur is not None:
        out.append(cur["candle"])
    return out


def closed_candles(candles, tf_seconds, now):
    """Laat de nog lopende candle weg."""
    out = [c for c in candles if c["t"].timestamp() + tf_seconds <= now.timestamp()]
    return out


# ---------- ATR ----------
def atr(candles, n=14):
    if len(candles) < n + 1:
        return None
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = candles[i]["h"], candles[i]["l"], candles[i - 1]["c"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    a = sum(trs[:n]) / n
    for tr in trs[n:]:
        a = (a * (n - 1) + tr) / n
    return a


# ---------- EMA ----------
def ema(candles, n):
    """Exponentieel voortschrijdend gemiddelde van de slotkoersen (laatste waarde)."""
    if len(candles) < n:
        return None
    k = 2.0 / (n + 1.0)
    v = sum(c["c"] for c in candles[:n]) / n
    for c in candles[n:]:
        v = c["c"] * k + v * (1.0 - k)
    return v


# ---------- swings & trend ----------
def find_swings(candles, k=2):
    highs, lows = [], []
    n = len(candles)
    for i in range(k, n - k):
        h, l = candles[i]["h"], candles[i]["l"]
        if (all(h >= candles[j]["h"] for j in range(i - k, i))
                and all(h > candles[j]["h"] for j in range(i + 1, i + k + 1))):
            highs.append({"i": i, "price": h, "t": candles[i]["t"]})
        if (all(l <= candles[j]["l"] for j in range(i - k, i))
                and all(l < candles[j]["l"] for j in range(i + 1, i + k + 1))):
            lows.append({"i": i, "price": l, "t": candles[i]["t"]})
    return highs, lows


def swing_trend(candles, k=2):
    """up = hogere toppen en hogere bodems; down = lagere toppen en lagere bodems."""
    highs, lows = find_swings(candles, k)
    if len(highs) < 2 or len(lows) < 2:
        return None, "te weinig swingpunten"
    h1, h2 = highs[-2]["price"], highs[-1]["price"]
    l1, l2 = lows[-2]["price"], lows[-1]["price"]
    last = candles[-1]["c"]
    if h2 > h1 and l2 > l1:
        if last <= l2:
            return None, "prijs is onder de laatste swing-bodem gezakt: trend niet meer bevestigd"
        return "up", "hogere toppen en hogere bodems"
    if h2 < h1 and l2 < l1:
        if last >= h2:
            return None, "prijs is boven de laatste swing-top gestegen: trend niet meer bevestigd"
        return "down", "lagere toppen en lagere bodems"
    return None, "geen duidelijke hogere/lagere toppen en bodems"


# ---------- zones ----------
def build_zones(candles, tol_pct, max_width_pct, k=2, max_zones=4):
    """Zoekt zones rond swing-toppen (weerstand) en swing-bodems (steun).

    Een zone loopt van de candle-bodies tot de uiteinden van de lonten.
    Minimaal 2 reacties. De rol (steun/weerstand/inside) volgt uit de laatste prijs.
    """
    if len(candles) < 30:
        return []
    highs, lows = find_swings(candles, k)
    n = len(candles)
    price = candles[-1]["c"]
    tol = price * tol_pct / 100.0
    max_w = price * max_width_pct / 100.0
    zones = []
    for kind, swings in (("resistance", highs), ("support", lows)):
        pts = []
        for s in swings:
            c = candles[s["i"]]
            body = max(c["o"], c["c"]) if kind == "resistance" else min(c["o"], c["c"])
            pts.append({"p": s["price"], "body": body, "i": s["i"], "t": s["t"]})
        pts.sort(key=lambda x: x["p"])
        clusters = []
        for p in pts:
            if clusters and p["p"] - clusters[-1][-1]["p"] <= tol:
                clusters[-1].append(p)
            else:
                clusters.append([p])
        for cl in clusters:
            if len(cl) < 2:
                continue
            if kind == "resistance":
                top = max(x["p"] for x in cl)
                bottom = min(x["body"] for x in cl)
                if top - bottom < tol * 0.4:
                    bottom = top - tol * 0.5
                if top - bottom > max_w:
                    bottom = top - max_w
            else:
                bottom = min(x["p"] for x in cl)
                top = max(x["body"] for x in cl)
                if top - bottom < tol * 0.4:
                    top = bottom + tol * 0.5
                if top - bottom > max_w:
                    top = bottom + max_w
            swing_idx = [x["i"] for x in cl]
            # extra reacties: candles die de zone raken en er weer uit sluiten
            extra, last_i = 0, max(swing_idx)
            for i, c in enumerate(candles):
                if any(abs(i - x) <= k for x in swing_idx):
                    continue
                if kind == "resistance":
                    if c["l"] <= top and c["h"] >= bottom and c["c"] < bottom:
                        if i - last_i > 2:
                            extra += 1
                        last_i = max(last_i, i)
                else:
                    if c["h"] >= bottom and c["l"] <= top and c["c"] > top:
                        if i - last_i > 2:
                            extra += 1
                        last_i = max(last_i, i)
            touches = min(len(cl) + extra, 8)
            age = n - 1 - last_i
            if price > top:
                role = "support"
            elif price < bottom:
                role = "resistance"
            else:
                role = "inside"
            zones.append({
                "kind": kind, "top": top, "bottom": bottom,
                "touches": touches, "role": role,
                "last_t": candles[last_i]["t"],
                "score": touches * 10 - age * 0.2,
            })
    zones.sort(key=lambda z: z["score"], reverse=True)
    # hooguit max_zones boven de prijs (kandidaat-weerstand) en max_zones eronder (kandidaat-steun)
    above = [z for z in zones if z["top"] >= price][:max_zones]
    below = [z for z in zones if z["bottom"] <= price][:max_zones]
    keep, seen = [], set()
    for z in above + below:
        key = (z["kind"], round(z["top"], 8), round(z["bottom"], 8))
        if key not in seen:
            seen.add(key)
            keep.append(z)
    return keep


def pick_zone(zones, side, price):
    """Dichtstbijzijnde zone die past bij de richting: short = zone boven prijs."""
    cands = []
    for z in zones:
        if side == "short":
            if z["top"] < price:
                continue
            dist = max(0.0, z["bottom"] - price)
        else:
            if z["bottom"] > price:
                continue
            dist = max(0.0, price - z["top"])
        cands.append((dist, -z["score"], z))
    if not cands:
        return None
    cands.sort(key=lambda x: (x[0], x[1]))
    return cands[0][2]


def fib_zone(candles, side, lookback=60):
    """50-61,8% herstelzone van de laatste swing (alleen als hulpmiddel)."""
    seg = candles[-lookback:]
    if len(seg) < 10:
        return None
    hi_i = max(range(len(seg)), key=lambda i: seg[i]["h"])
    lo_i = min(range(len(seg)), key=lambda i: seg[i]["l"])
    if side == "short" and hi_i < lo_i:
        rng = seg[hi_i]["h"] - seg[lo_i]["l"]
        if rng <= 0:
            return None
        lo = seg[lo_i]["l"]
        return lo + 0.50 * rng, lo + 0.618 * rng
    if side == "long" and lo_i < hi_i:
        rng = seg[hi_i]["h"] - seg[lo_i]["l"]
        if rng <= 0:
            return None
        hi = seg[hi_i]["h"]
        return hi - 0.618 * rng, hi - 0.50 * rng
    return None
