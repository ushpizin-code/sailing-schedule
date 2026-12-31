"""Sends a browser push notification when sailings are added or reopen.

The repository secret WEB_PUSH holds the signing key and the owner's phone. Everyone
else signs up on site/notify.html, and the sign-up service (API) keeps that list.
"""
import base64, json, os, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

SITE = "https://ushpizin-code.github.io/sailing-schedule/"
API = "https://sailing-notify.ushpizin.workers.dev"
DAYS = ["ב׳", "ג׳", "ד׳", "ה׳", "ו׳", "שבת", "א׳"]
SHOWN = 8


def line(s):
    d = datetime.fromisoformat(s["date"])
    label = "התפנה מקום: " if s["reopened"] else ""
    return (f"{label}{s['topic'] or s['title']} · {DAYS[d.weekday()]} {d.day}.{d.month} "
            f"{s['start']}, {s['place']}")


def find_news(data, now):
    """Bookable sailings that this very check found to be new or reopened."""
    news = []
    for s in data["sailings"]:
        reopened = s.get("reopenedAt") == data["checkedAt"]
        fresh = s.get("newAt") == data["checkedAt"]
        if (fresh or reopened) and not s["soldOut"] and f"{s['date']}T{s['start']}" > now:
            news.append({**s, "reopened": reopened})
    return news


def message(news):
    if len(news) == 1:
        s = news[0]
        return ("התפנה מקום בהפלגה" if s["reopened"] else "הפלגה חדשה",
                line({**s, "reopened": False}), s["link"])
    text = "\n".join(line(s) for s in news[:SHOWN])
    if len(news) > SHOWN:
        text += f"\nועוד {len(news) - SHOWN}"
    return f"{len(news)} הפלגות חדשות או שהתפנו", text, SITE


def unb64(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def point(key):
    return key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def hkdf(salt, secret, info, size):
    return HKDF(hashes.SHA256(), size, salt, info).derive(secret)


def encrypt(data, device):
    """Web Push message encryption (RFC 8291): only the phone can read it."""
    phone, once, salt = unb64(device["p256dh"]), ec.generate_private_key(ec.SECP256R1()), os.urandom(16)
    shared = once.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), phone))
    secret = hkdf(unb64(device["auth"]), shared, b"WebPush: info\0" + phone + point(once), 32)
    key = hkdf(salt, secret, b"Content-Encoding: aes128gcm\0", 16)
    nonce = hkdf(salt, secret, b"Content-Encoding: nonce\0", 12)
    header = salt + (4096).to_bytes(4, "big") + bytes([65]) + point(once)
    return header + AESGCM(key).encrypt(nonce, data + b"\2", None)


def token(key, audience, seconds):
    """A short-lived signature that only the holder of the private key can make."""
    claims = {"aud": audience, "exp": int(time.time()) + seconds, "sub": SITE}
    text = ".".join(b64(json.dumps(part).encode()) for part in ({"typ": "JWT", "alg": "ES256"}, claims))
    r, s = decode_dss_signature(key.sign(text.encode(), ec.ECDSA(hashes.SHA256())))
    return f"{text}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def ask(url, headers=None, data=None):
    req = urllib.request.Request(url, headers={"User-Agent": "sailing-schedule", **(headers or {})},
                                 data=json.dumps(data).encode() if data else None)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def signed_up(key):
    """Phones on the sign-up list."""
    try:
        published = ask(f"{SITE}push.json?t={int(time.time())}")["key"]
    except (OSError, ValueError, KeyError):
        published = None
    if published != b64(point(key)):
        print("The public key is not on the site yet; the sign-up list is used from the next run")
        return []
    return ask(API + "/list", {"Authorization": "Bearer " + token(key, API, 300)})["phones"]


def send(key, phone, data, quiet):
    """Returns 'sent', 'gone' (the phone unsubscribed) or 'failed'."""
    site = urllib.parse.urlsplit(phone["endpoint"])
    for wait in (5, 20, 0):
        try:
            req = urllib.request.Request(phone["endpoint"], data=encrypt(data, phone), headers={
                "Authorization": f"vapid t={token(key, f'{site.scheme}://{site.netloc}', 12 * 3600)}, k={b64(point(key))}",
                "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                "TTL": "86400", "Urgency": "normal" if quiet else "high"})
            urllib.request.urlopen(req, timeout=30).close()
            return "sent"
        except (OSError, ValueError) as e:
            code = getattr(e, "code", None)
            if code in (404, 410):
                return "gone"
            print("A message failed:", code or type(e).__name__)
            if not wait or isinstance(e, ValueError) or code in (400, 401, 403, 413):
                return "failed"
            time.sleep(wait)


def send_all(key, phones, title, text, link, quiet):
    """Messages every phone once; returns the phones that no longer exist and whether it worked."""
    data = json.dumps({"title": title, "body": text, "url": link, "quiet": quiet}, ensure_ascii=False).encode()
    with ThreadPoolExecutor(10) as pool:
        results = list(pool.map(lambda phone: send(key, phone, data, quiet), phones))
    print("Notifications:", ", ".join(f"{results.count(k)} {k}" for k in ("sent", "gone", "failed")))
    gone = [p["endpoint"] for p, result in zip(phones, results) if result == "gone"]
    return gone, "failed" not in results or "sent" in results


def main():
    code = os.environ.get("WEB_PUSH", "").strip()
    if not code:
        return print("WEB_PUSH is not set, so notifications are off")
    try:
        owner = json.loads(code)
        assert owner["endpoint"].startswith("https://") and owner["p256dh"] and owner["auth"]
        key = ec.derive_private_key(int.from_bytes(unb64(owner["key"]), "big"), ec.SECP256R1())
    except (ValueError, KeyError, TypeError, AssertionError):
        raise SystemExit("WEB_PUSH is not a complete code") from None
    with open("site/push.json", "w", encoding="utf-8") as f:      # what the sign-up page needs
        json.dump({"key": b64(point(key)), "api": API}, f)

    clock = datetime.now(ZoneInfo("Asia/Jerusalem"))
    quiet = clock.hour >= 23 or clock.hour < 7      # arrives silently at night
    with open("site/data.json", encoding="utf-8") as f:
        news = find_news(json.load(f), clock.strftime("%Y-%m-%dT%H:%M"))
    test = os.environ.get("SEND_TEST") == "true"
    if not news and not test:
        return print("Nothing new")

    healthy, listed = True, []
    try:
        listed = signed_up(key)
        print(len(listed), "phones on the sign-up list")
    except (OSError, ValueError, KeyError) as e:
        healthy = False
        print("The sign-up list could not be read:", getattr(e, "code", None) or type(e).__name__)
    if test:                                        # only to the owner's own phone
        _, worked = send_all(key, [owner], "בדיקה: ההתראות פועלות",
                             "כאן יופיעו הפלגות חדשות והפלגות שהתפנה בהן מקום.", SITE, False)
        healthy = healthy and worked
    if news:
        phones = list({p["endpoint"]: p for p in [owner, *listed]}.values())
        gone, worked = send_all(key, phones, *message(news), quiet)
        healthy = healthy and worked
        on_list = {p["endpoint"] for p in listed}
        gone = [e for e in gone if e in on_list]
        for n in range(0, len(gone), 40):
            try:
                ask(API + "/remove", {"Authorization": "Bearer " + token(key, API, 300)}, {"endpoints": gone[n:n + 40]})
            except (OSError, ValueError):
                print("Old phones could not be removed; trying again next time")
    if not healthy:
        raise SystemExit("Some notifications did not go out")


if __name__ == "__main__":
    main()
