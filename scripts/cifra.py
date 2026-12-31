"""Cifratura dei dati pubblicati (stesso schema della dashboard Analisi Instagram).

I dati in chiaro stanno solo in lavoro/ (mai salvata nel repository). Sul sito finiscono
solo file cifrati in docs/e/, illeggibili senza la password. La pagina li decifra nel browser.

  DASH_PASSWORD=... python scripts/cifra.py sigilla     # lavoro/ -> docs/e/
  DASH_PASSWORD=... python scripts/cifra.py nuova       # come sigilla, ma con una password nuova

Formato: chiave = PBKDF2-SHA256(password, salt, ITER) da 64 byte; i primi 32 per AES-GCM,
gli altri 32 per HMAC. Nome di ogni file = HMAC(percorso); contenuto = nonce(12) + AES-GCM(gzip(dati)).
"""
import base64
import gzip
import hashlib
import hmac
import json
import os
import shutil
import sys

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENC = os.path.join(ROOT, "docs", "e")
WORK = os.path.join(ROOT, "lavoro")
KEYFILE = os.path.join(ENC, "chiave.json")
ITER = 310000


def chiavi(password, salt, it):
    k = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, it, dklen=64)
    return AESGCM(k[:32]), k[32:]


def nome(kmac, path):
    return hmac.new(kmac, ("f:" + path).encode("utf-8"), hashlib.sha256).hexdigest()[:32] + ".bin"


def cifra(aes, data):
    n = os.urandom(12)
    return n + aes.encrypt(n, data, None)


def prepara(nuova=False):
    pw = os.environ.get("DASH_PASSWORD", "")
    if not pw:
        sys.exit("Manca DASH_PASSWORD")
    if nuova and os.path.isdir(ENC):
        shutil.rmtree(ENC)
    os.makedirs(ENC, exist_ok=True)
    if os.path.exists(KEYFILE):
        k = json.load(open(KEYFILE))
        salt, it = base64.b64decode(k["salt"]), k["iter"]
        aes, kmac = chiavi(pw, salt, it)
        blob = base64.b64decode(k["check"])
        try:
            ok = aes.decrypt(blob[:12], blob[12:], None) == b"ok"
        except Exception:  # noqa: BLE001
            ok = False
        if not ok:
            sys.exit("DASH_PASSWORD non corrisponde a quella con cui sono cifrati i dati (usa 'nuova' per cambiarla)")
        return aes, kmac
    salt = os.urandom(16)
    aes, kmac = chiavi(pw, salt, ITER)
    json.dump({"salt": base64.b64encode(salt).decode(), "iter": ITER,
               "check": base64.b64encode(cifra(aes, b"ok")).decode()}, open(KEYFILE, "w"))
    return aes, kmac


def sigilla(nuova=False):
    aes, kmac = prepara(nuova)
    keep, n = {"chiave.json"}, 0
    for base, _, files in os.walk(WORK):
        for f in files:
            full = os.path.join(base, f)
            path = os.path.relpath(full, WORK).replace(os.sep, "/")
            data = gzip.compress(open(full, "rb").read(), 9, mtime=0)
            fn = nome(kmac, path)
            open(os.path.join(ENC, fn), "wb").write(cifra(aes, data))
            keep.add(fn)
            n += 1
    for f in os.listdir(ENC):
        if f not in keep:
            os.remove(os.path.join(ENC, f))
    print(f"Cifrati {n} file in docs/e/")


if __name__ == "__main__":
    sigilla(nuova=sys.argv[1] == "nuova")
