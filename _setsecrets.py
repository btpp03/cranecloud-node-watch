#!/usr/bin/env python3
import os, sys, json, base64, secrets as pysec, textwrap, urllib.request, urllib.error
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.serialization import load_pem_public_key

GH = open("/root/.gh_tok").read().strip()
KEYID = json.load(open("/root/.cc_pubkey.json"))["key_id"]
# GitHub public key 是 base64 的 DER (SPKI/PKCS8); 包成 PEM 再解
pub64 = open("/root/.cc_pubkey.b64").read().strip()
pem = "-----BEGIN PUBLIC KEY-----\n" + textwrap.fill(pub64, 64) + "\n-----END PUBLIC KEY-----\n"
pubkey = load_pem_public_key(pem.encode())

def enc_secret(val):
    aes_key = pysec.token_bytes(32)
    iv = pysec.token_bytes(16)
    p = val.encode()
    padlen = 32 - len(p) % 32
    padded = p + bytes([padlen] * padlen)
    c = Cipher(algorithms.AES(aes_key), modes.CBC(iv)).encryptor()
    ctext = c.update(padded) + c.finalize()
    enc_key = pubkey.encrypt(aes_key, padding.OAEP(mgf=padding.MGF1(hashes.SHA1()), algorithm=hashes.SHA1()))
    return base64.b64encode(enc_key + ctext).decode()

secrets_ = {
    "CRANE_EMAIL": "crane@btpp04.hidns.vip",
    "CRANE_PASSWORD": open("/root/.cc_password").read().strip(),
    "TG_BOT_TOKEN": "7935239797:AAHuQ9jZt-cNjcgjqQ9HH0JzkSWlD53EttM",
    "TG_CHAT_ID": "644320820",
}
for name, val in secrets_.items():
    ev = enc_secret(val)
    body = json.dumps({"encrypted_value": ev, "key_id": KEYID}).encode()
    req = urllib.request.Request(
        "https://api.github.com/repos/btpp03/cranecloud-node-watch/actions/secrets/%s" % name,
        data=body, method="POST",
        headers={"Authorization": "token " + GH, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print("SET", name, "->", r.status)
    except urllib.error.HTTPError as e:
        print("FAIL", name, e.code, e.read().decode()[:140])
