"""Bouwt de beveiligde statische site (site/index.html) voor gratis hosting.

De dashboardpagina wordt versleuteld met het wachtwoord uit de omgevingsvariabele
SENTINEL_PASSWORD (of een lokaal wachtwoordbestand). Alleen met het juiste
wachtwoord kan de browser de pagina ontsleutelen. Zonder wachtwoord is er niets
dan onleesbare data op de site.

Alleen Python-standaardbibliotheek; geen extra pakketten nodig.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_HTML = os.path.join(ROOT, "out", "dashboard.html")
SITE_DIR = os.path.join(ROOT, "site")
SITE_HTML = os.path.join(SITE_DIR, "index.html")
ITERATIONS = 200_000


def b64e(data):
    return base64.b64encode(data).decode("ascii")


def derive(password, salt, iterations=ITERATIONS):
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, dklen=64)
    return dk[:32], dk[32:]


def keystream(enc_key, nonce, length):
    out = bytearray()
    counter = 0
    while len(out) < length:
        out.extend(hmac.new(enc_key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest())
        counter += 1
    return bytes(out[:length])


def encrypt(plaintext, password):
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    enc_key, mac_key = derive(password, salt)
    ks = keystream(enc_key, nonce, len(plaintext))
    ct = bytes(a ^ b for a, b in zip(plaintext, ks))
    tag = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    return {"v": 1, "iter": ITERATIONS, "salt": b64e(salt), "nonce": b64e(nonce),
            "ct": b64e(ct), "tag": b64e(tag)}


def decrypt(bundle, password):
    salt = base64.b64decode(bundle["salt"])
    nonce = base64.b64decode(bundle["nonce"])
    ct = base64.b64decode(bundle["ct"])
    tag = base64.b64decode(bundle["tag"])
    enc_key, mac_key = derive(password, salt, bundle.get("iter", ITERATIONS))
    want = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(want, tag):
        raise ValueError("verkeerd wachtwoord of beschadigde data")
    ks = keystream(enc_key, nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks))


# Favicon (klein icoon in het tabblad) en icoon voor het beginscherm van de iPhone.
# Ingebouwd als data-URL, dus er hoeft geen apart bestand te worden geupload.
ICON_TAGS = (
    '<link rel="icon" type="image/png" sizes="32x32" href="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAABsUlEQVR42s2XPUsDQRCG8xMsrQKKCMKh2AThQCKKJFhYKNjZCZb2SWNjJ0hKP7CxE7RVsLez9BeoP8DC0pUnMMfmsnu3m724dzAk7M2+887Mux/XaNTxueql1y+Dja/Px+7v99OOCjEwwAKzNPD5ydrB2+3Wj0x+v9tWzxftIAND8MAmhjW4ZHx/tq7S1pKamZ2rxMACUypiJCGZnx63KgucN7ClEmM9l8ynFVxMKjGiCUTCoE/Zm/MLqttOhsZ/n3YQi5gZAfqCWFyCUkZdWLpgeedCBl9iZgQAQLFFk472V9XHQ0eZVohOCB98i7CYg68zAREPdtNPVZIsjvkwxjvxKxKzFwGykczod1l5D3dXskrZKuFMgH4KWFlwfF8vN4e+kBDSJk04E5DSU1rX4PwyJu0wtcKZgIjL1HOMqux1lkeCS8bMEbFORAAgG4C+oYjpwfMJ5MedCJCdrTLyTjcqYcs0r5+pEDCJNIiATwtsZ0hQC1xFaFuewSL0WYYmq2QZ+mxEJo0Eb0STbMX4VLYV1+Iw+pfjOPqFJPqVLPqlNPq1vBYfJtE/zWrxcRrj+QMLaVWBv60swgAAAABJRU5ErkJggg==">'
    '<link rel="icon" type="image/png" sizes="64x64" href="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAADGUlEQVR42u1bPUsEMRC9n2BppSgiCIcg4skpyoEgnraCnZ0o2GlhY6GI2ghaiQh2goWojYV2NmJnaWOrteAPcOUdLIS57F6ymTG7bhaCeLeXzHuZj5dstlIJV7isrtOticObw+nX57OZr++HhSgPDbbAJtgmAnp/fbz3am/q6fOu+ZMX0EkNNsJW2Mw240UAriPC2SPujxrvSQO8Xc5GjyeN6HijHu2u1bw0jA0bYEuSncDABv7jdq416GRtKOrq7stVg02wDTY6k6ADf30wHVWrg7kDThtshK2ZSUDc0B9vLo/mHjhtsJni6JgTkDlpwisi+CQSgC21OqB8ULcvKvi40XAAxkQC1NlHMilCzJvkBDUxAqNR7COjFh183IClYy6AlFRvkip1Pf0DUbNRbbW4nsf/4zupEqliA9Y2AlRtD2EhUaNfzmc6KjjcI6E1VLEErG0EqEZAXXEMujQ/bAQ6jQz0wWELMKl9pxLgGv9IPHRAl4a+XBMyzQOpBCAusw60sjiilaPqrF5sT7bpenyW5i3oE31ntQtjiBNAB1FzCr4zmUXcg3uTFjhctrEToAOPWXPxJvxW500c9rESANfUuTpHJkcfutCwDQcxAqjSisFz1HT0DaD1sXYSbJWqGAE023OBx8zHxOKvjgSbci1CAGo0nRUut6deBU/QfW6qE0QIoDPikvDSwKvuToHABi8EUH3NIZ+TwFOvoiXSxOvYCaDKynX2TcHrwJgoV3YCqPvbSlXEdKwCd1ZrxuDj6mAbBqwEIMtnicO0um6bTGkfnSoPKwFYu6v3Q8ebEsABHg1jqr+DTd4IMI1/nWKkDeGQJav/KQG0M1MCkhZLHH3Z2hwIyGsImC5yvIaAVBK0qSZek6BEGbRdPnstg9xCyHZt710ISUhhl80NL1JYYjGUZY/f22JIajlsC8TbclhyQ8Rmxeh1Q0RyS0xXeXK3JSa9KZoGPjeboqXfFg8PRsKjsX/4cLT0j8dLeUCi9EdkSn9IqvTH5Ep/UDIclQ2HpcNx+fDCRHhlJrw0FV6bCy9Ohldnw1Wu6xf63iZsAKx9nAAAAABJRU5ErkJggg==">'
    '<link rel="apple-touch-icon" sizes="180x180" href="data:image/png;base64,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">'
)


LOGIN_PAGE = """<!doctype html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sentinel · inloggen</title>
__ICON_TAGS__
<style>
*{box-sizing:border-box}
body{margin:0;background:#080c11;color:#e7eef6;font:15px/1.5 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
main{max-width:420px;margin:8vh auto;padding:0 18px}
h1{font-size:22px;color:#f2b84b;letter-spacing:.06em;margin:0 0 4px}
p.sub{color:#8fa3b8;font-size:13px;margin:0 0 18px}
form{background:#101821;border:1px solid #1d2b3a;border-radius:14px;padding:18px}
label{display:block;font-size:12.5px;color:#8fa3b8;margin:12px 0 4px}
input{width:100%;padding:10px 12px;border-radius:9px;border:1px solid #22344a;background:#0b1219;color:#e7eef6;font-size:15px}
button{margin-top:18px;width:100%;padding:11px 14px;border-radius:9px;border:0;background:#f2b84b;color:#1a1205;font-weight:700;font-size:15px;cursor:pointer}
.err{background:#2a1717;border:1px solid #4a2222;color:#ffb3b3;border-radius:9px;padding:8px 11px;font-size:13px;margin-bottom:12px}
.hint{color:#5f7389;font-size:11.5px;margin-top:14px;text-align:center}
</style>
</head>
<body>
<main id="m" hidden>
<h1>SENTINEL</h1>
<p class="sub">Log in om het dashboard te openen.</p>
<div id="msg"></div>
<form id="f">
  <label for="u">Gebruikersnaam</label>
  <input id="u" name="username" autocomplete="username" required>
  <label for="p">Wachtwoord</label>
  <input id="p" name="password" type="password" autocomplete="current-password" required>
  <button type="submit">Inloggen</button>
</form>
<p class="hint">Beveiligde pagina · inhoud is versleuteld</p>
</main>
<script>
const B = __BUNDLE__;
const b64d = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const cat = (...a) => { const n = a.reduce((s, x) => s + x.length, 0); const o = new Uint8Array(n); let k = 0; for (const x of a) { o.set(x, k); k += x.length; } return o; };
const u32 = i => new Uint8Array([(i >>> 24) & 255, (i >>> 16) & 255, (i >>> 8) & 255, i & 255]);
const hex = buf => Array.from(new Uint8Array(buf)).map(b => b.toString(16).padStart(2, "0")).join("");
async function sha256hex(s) { return hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s))); }
async function derive(pw, salt, iter) {
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pw), "PBKDF2", false, ["deriveBits"]);
  const bits = new Uint8Array(await crypto.subtle.deriveBits({name: "PBKDF2", salt, iterations: iter, hash: "SHA-256"}, base, 512));
  const encKey = await crypto.subtle.importKey("raw", bits.slice(0, 32), {name: "HMAC", hash: "SHA-256"}, false, ["sign"]);
  const macKey = await crypto.subtle.importKey("raw", bits.slice(32), {name: "HMAC", hash: "SHA-256"}, false, ["sign"]);
  return {encKey, macKey};
}
async function hmac(key, data) { return new Uint8Array(await crypto.subtle.sign("HMAC", key, data)); }
async function decrypt(pw) {
  const salt = b64d(B.salt), nonce = b64d(B.nonce), ct = b64d(B.ct), tag = b64d(B.tag);
  const {encKey, macKey} = await derive(pw, salt, B.iter);
  const want = await hmac(macKey, cat(nonce, ct));
  if (want.length !== tag.length) throw new Error("auth");
  let diff = 0;
  for (let i = 0; i < tag.length; i++) diff |= want[i] ^ tag[i];
  if (diff !== 0) throw new Error("auth");
  const chunks = [];
  let have = 0, counter = 0;
  while (have < ct.length) { const blk = await hmac(encKey, cat(nonce, u32(counter++))); chunks.push(blk); have += blk.length; }
  const stream = cat(...chunks);
  const pt = new Uint8Array(ct.length);
  for (let i = 0; i < ct.length; i++) pt[i] = ct[i] ^ stream[i];
  return new TextDecoder().decode(pt);
}
async function openDashboard(pw) {
  const html = await decrypt(pw);
  document.open();
  document.write(html);
  document.close();
}
const f = document.getElementById("f");
const msg = document.getElementById("msg");
const m = document.getElementById("m");
function showError(t) { msg.innerHTML = '<div class="err">' + t + "</div>"; }
async function trySaved() {
  const saved = sessionStorage.getItem("sentinel_pw");
  const savedUser = sessionStorage.getItem("sentinel_user");
  if (!saved || !savedUser || !window.crypto || !crypto.subtle) return false;
  try {
    if (await sha256hex(savedUser) !== B.user) return false;
    await openDashboard(saved);
    return true;
  } catch (e) {
    sessionStorage.removeItem("sentinel_pw");
    return false;
  }
}
(async () => {
  document.getElementById("u").value = sessionStorage.getItem("sentinel_user") || "";
  if (await trySaved()) return;
  m.hidden = false;
  f.addEventListener("submit", async ev => {
    ev.preventDefault();
    msg.innerHTML = "";
    const u = document.getElementById("u").value.trim();
    const p = document.getElementById("p").value;
    if (!window.crypto || !crypto.subtle) { showError("Deze browser ondersteunt geen beveiligde login. Gebruik een recente browser via https."); return; }
    try {
      if (await sha256hex(u) !== B.user) throw new Error("auth");
      const html = await decrypt(p);
      sessionStorage.setItem("sentinel_user", u);
      sessionStorage.setItem("sentinel_pw", p);
      document.open(); document.write(html); document.close();
    } catch (e) {
      showError("Onjuiste gebruikersnaam of wachtwoord.");
    }
  });
})();
</script>
</body>
</html>
"""


def strip_local_links(html_text):
    """Verwijder login/wachtwoord-links die alleen op de lokale server bestaan."""
    html_text = re.sub(r'\s*<a href="/wachtwoord"[^>]*>Wachtwoord wijzigen</a>\s*·\s*<a href="/uitloggen"[^>]*>Uitloggen</a>', "", html_text)
    html_text = re.sub(r'\s*<a href="/wachtwoord"[^>]*>Wachtwoord wijzigen</a>', "", html_text)
    html_text = re.sub(r'\s*·\s*<a href="/uitloggen"[^>]*>Uitloggen</a>', "", html_text)
    return html_text


def build(password, username="markas82", out_html=OUT_HTML, site_html=SITE_HTML):
    with open(out_html, encoding="utf-8") as fh:
        html_text = fh.read()
    html_text = strip_local_links(html_text)
    bundle = encrypt(html_text.encode("utf-8"), password)
    bundle["user"] = hashlib.sha256(username.encode("utf-8")).hexdigest()
    page = LOGIN_PAGE.replace("__BUNDLE__", json.dumps(bundle)).replace("__ICON_TAGS__", ICON_TAGS)
    os.makedirs(os.path.dirname(site_html), exist_ok=True)
    with open(site_html, "w", encoding="utf-8") as fh:
        fh.write(page)
    return bundle


def main():
    password = os.environ.get("SENTINEL_PASSWORD", "")
    username = (os.environ.get("SENTINEL_USERNAME") or "markas82").strip()
    if not password:
        print("FOUT: zet de omgevingsvariabele SENTINEL_PASSWORD (of stel de GitHub-secret "
              "SENTINEL_PASSWORD in). Zonder wachtwoord wordt er geen site gebouwd.", file=sys.stderr)
        return 2
    if len(password) < 6:
        print("FOUT: het wachtwoord moet minimaal 6 tekens hebben.", file=sys.stderr)
        return 2
    if not os.path.exists(OUT_HTML):
        print(f"FOUT: {OUT_HTML} ontbreekt. Draai eerst een scan.", file=sys.stderr)
        return 2
    build(password, username)
    print(f"Beveiligde site gebouwd: {SITE_HTML} (gebruiker {username})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
