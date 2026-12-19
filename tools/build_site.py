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


LOGIN_PAGE = """<!doctype html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sentinel · inloggen</title>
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
    page = LOGIN_PAGE.replace("__BUNDLE__", json.dumps(bundle))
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
