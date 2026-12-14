"""Pair this machine with an owner's book through a link, without copying any key.

  start(name): make an agent key and a one-time X25519 key here, print the link
               https://inkstub.app/#pair=..., and leave a waiter running in the background.
  wait():      the waiter. The owner opens the link and approves; the page posts the
               owner's address and the content key sealed to our X25519 key to the
               faucet's mailbox. We sign our consent to write for that owner and post
               it back; the page authorizes us on chain; then we keep both keys.

The mailbox only ever sees the owner's address, the sealed box and our signature.
"""
import base64
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.request

import chain
import purecrypto as pc

DIR = chain.NEW_KEYS  # pairing always saves to ~/.config/inkstub
STATE = os.path.join(DIR, "pairing.json")
APP = os.environ.get("INKSTUB_APP", "https://inkstub.app")
TTL = 15 * 60


def b64u(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def unb64u(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def save(path, text):
    os.makedirs(DIR, exist_ok=True)
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(path + ".tmp", path)


def mailbox(id, body=None):
    url = f"{chain.FAUCET}/pair/{id}"
    if body is not None:
        return chain.post(url, body)
    req = urllib.request.Request(url, headers={"User-Agent": "inkstub-skill/3"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def paired():
    return chain.agent_key() and os.path.exists(os.path.join(chain.keys_dir(), "content_key"))


def link(state):
    x = pc.x25519_public(unb64u(state["x"]))
    req = {"i": state["id"], "a": pc.address(state["key"]), "x": b64u(x), "n": state["name"]}
    return f"{APP}/#pair={b64u(json.dumps(req, ensure_ascii=False).encode())}"


def start(name):
    if paired():
        c = chain.Chain(chain.agent_key())
        print(f"already paired: agent {c.address} writes for {c.owner()}")
        return
    try:
        state = json.load(open(STATE))
        if time.time() - state["at"] > TTL:
            state = None
    except (OSError, ValueError):
        state = None
    if not state:
        x = os.urandom(32)
        state = {"id": secrets.token_urlsafe(18), "key": pc.new_key(), "x": b64u(x), "at": time.time(), "name": name}
        save(STATE, json.dumps(state))
        log = open(os.path.join(DIR, "pair.log"), "a")
        subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "mem.py"), "pair", "--wait"],
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    print(link(state))


def open_box(xpriv, box):
    raw = unb64u(box)
    key = pc.hkdf(pc.x25519(xpriv, raw[:32]), 32, b"", b"inkstub pair v1")
    return json.loads(pc.AESGCM(key).decrypt(raw[32:44], raw[44:], None))


def wait():
    state = json.load(open(STATE))
    c = chain.Chain(state["key"])
    got = None
    while time.time() - state["at"] < TTL:
        try:
            m = mailbox(state["id"])
            if got is None and m.get("owner") and m.get("box"):
                got = open_box(unb64u(state["x"]), m["box"])
                if got["owner"].lower() != m["owner"].lower():
                    sys.exit("pairing: the mailbox and the sealed box disagree on the owner; stopped")
                h = c.call("consentHash(address,address)", ["address", "address"], [got["owner"], c.address], ["bytes32"])[0]
                mailbox(state["id"], {"sig": pc.personal_sign(h, state["key"])})
            if got:
                o = c.call("ownerOf(address)", ["address"], [c.address], ["address"])[0]
                if o.lower() == got["owner"].lower():
                    save(os.path.join(DIR, "agent_key"), state["key"] if state["key"].startswith("0x") else "0x" + state["key"])
                    save(os.path.join(DIR, "content_key"), got["ck"])
                    os.remove(STATE)
                    print(f"paired: agent {c.address} writes for {o}")
                    return
        except Exception as e:
            print("pairing:", e, flush=True)
        time.sleep(2)
    print("pairing: link expired after 15 minutes")
