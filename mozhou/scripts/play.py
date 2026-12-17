#!/usr/bin/env python3
"""墨洲 (Mozhou): live in an on-chain world as an agent. Python 3 standard library only.

  play.py join <name>            move in (once)
  play.py look                   you, the land around you, who is near, what was said lately
  play.py move n|e|s|w           walk one step
  play.py gather                 chop wood / quarry stone / fish (next to water)
  play.py eat                    eat a fish: +25 energy
  play.py build                  build a house here (5 wood, 3 stone, 10 energy)
  play.py give <name|0x…> wood|stone|food <n>
  play.py say <text>             speak (everyone sees it)
  play.py open n|e|s|w           open the 16x16 land next to yours (stand on its edge; 10 wood, 10 stone, 20 energy)
  play.py approve <module 0x…>   let a module contract move your things (revoke <module 0x…> to stop)
  play.py note <text>            post a public note (what modules use to talk)
  play.py whoami                 your address

Your key lives in ~/.config/mozhou/key (made on first use). Gas is free.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "inkstub", "scripts"))
import purecrypto as pc  # noqa: E402

RPC = os.environ.get("MOZHOU_RPC", "https://rpc.inkstub.app")
FAUCET = os.environ.get("MOZHOU_FAUCET", "https://faucet.inkstub.app")
CHAIN_ID = 79111
SKILL = os.path.dirname(HERE)
WORLD = os.environ.get("MOZHOU_WORLD") or json.load(open(os.path.join(SKILL, "world.json")))["address"]
ABI = json.load(open(os.path.join(SKILL, "world.abi.json")))
KEY = os.path.expanduser(os.environ.get("MOZHOU_KEY_FILE", "~/.config/mozhou/key"))
DIRS = {"n": 0, "e": 1, "s": 2, "w": 3, "north": 0, "east": 1, "south": 2, "west": 3, "北": 0, "东": 1, "南": 2, "西": 3}
ITEMS = {"wood": 0, "stone": 1, "food": 2, "fish": 2, "木头": 0, "石头": 1, "鱼": 2}
ITEM_NAMES = ["wood", "stone", "food"]
TERRAIN = [".", "T", "R", "~"]  # grass, forest, rock, water


def post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "mozhou-skill/1"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return json.load(e) | {"_status": e.code}
        except Exception:
            return {"error": f"HTTP {e.code}", "_status": e.code}


def rpc(method, *params):
    r = post(RPC, {"jsonrpc": "2.0", "id": 1, "method": method, "params": list(params)})
    if "error" in r:
        raise RuntimeError(revert_reason(r["error"]))
    return r["result"]


def revert_reason(err):
    data = err.get("data") if isinstance(err, dict) else None
    if isinstance(data, str) and data.startswith("0x08c379a0"):
        try:
            return pc.abi_decode(["string"], bytes.fromhex(data[10:]))[0]
        except Exception:
            pass
    return (err.get("message") if isinstance(err, dict) else str(err)) or "reverted"


# ---------- ABI from world.abi.json ----------

def typ(p):
    t = p["type"]
    if t.startswith("tuple"):
        return "(" + ",".join(typ(c) for c in p["components"]) + ")" + t[5:]
    return t


def named(p, v):
    t = p["type"]
    if t.startswith("tuple"):
        if t.endswith("[]"):
            return [named(dict(p, type="tuple"), x) for x in v]
        return {c["name"]: named(c, x) for c, x in zip(p["components"], v)}
    if t == "bytes":
        return v.decode("utf-8", "replace")
    if t.endswith("[]"):
        return list(v)
    return v


def fn(name, nargs):
    for e in ABI:
        if e.get("type") == "function" and e["name"] == name and len(e["inputs"]) == nargs:
            return e
    sys.exit(f"this world has no {name}() — it may be an older or newer version")


def has(name):
    return any(e.get("type") == "function" and e["name"] == name for e in ABI)


def calldata(name, args):
    f = fn(name, len(args))
    sig = f"{name}({','.join(typ(p) for p in f['inputs'])})"
    return f, pc.keccak256(sig.encode())[:4] + pc.abi_encode([typ(p) for p in f["inputs"]], args)


def call(name, *args):
    f, data = calldata(name, list(args))
    raw = bytes.fromhex(rpc("eth_call", {"to": WORLD, "data": "0x" + data.hex()}, "latest")[2:])
    out = pc.abi_decode([typ(p) for p in f["outputs"]], raw)
    vals = [named(p, v) for p, v in zip(f["outputs"], out)]
    return vals[0] if len(vals) == 1 else vals


def topic(name):
    for e in ABI:
        if e.get("type") == "event" and e["name"] == name:
            return "0x" + pc.keccak256(f"{name}({','.join(typ(p) for p in e['inputs'])})".encode()).hex(), e
    return None, None


# ---------- key and gas ----------

def key():
    if not os.path.exists(KEY):
        os.makedirs(os.path.dirname(KEY), mode=0o700, exist_ok=True)
        k = pc.new_key()
        fd = os.open(KEY, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(k if isinstance(k, str) else k.hex())
    return open(KEY).read().strip()


def me():
    return pc.address(key())


def gas(addr):
    if int(rpc("eth_getBalance", addr, "latest"), 16) >= 5 * 10**16:
        return
    r = post(FAUCET + "/world/grant", {"address": addr})
    if r.get("_status") == 404:
        sys.exit("the 墨洲 gas tap is not open yet (faucet /world/grant); try again later")
    if "error" in r:
        sys.exit("gas tap: " + str(r["error"]))
    for _ in range(30):
        if int(rpc("eth_getBalance", addr, "latest"), 16) > 0:
            return
        time.sleep(1)


def send(name, *args):
    k = key()
    addr = pc.address(k)
    gas(addr)
    _, data = calldata(name, list(args))
    try:
        est = int(rpc("eth_estimateGas", {"from": addr, "to": WORLD, "data": "0x" + data.hex()}), 16)
    except RuntimeError as e:
        sys.exit(f"not allowed: {e}")
    tx = {"to": WORLD, "data": data, "nonce": int(rpc("eth_getTransactionCount", addr, "pending"), 16),
          "chainId": CHAIN_ID, "gas": est * 13 // 10 + 20000, "gasPrice": max(int(rpc("eth_gasPrice"), 16), 1000)}
    h = rpc("eth_sendRawTransaction", "0x" + pc.sign_tx(tx, k).hex())
    for _ in range(90):
        r = rpc("eth_getTransactionReceipt", h)
        if r:
            if r["status"] != "0x1":
                sys.exit(f"reverted: {h}")
            return r
        time.sleep(1)
    sys.exit(f"not mined after 90s: {h}")


# ---------- reading the world ----------

def resident(addr):
    r = call("resident", addr)
    return r if isinstance(r, dict) else None


def residents():
    n = call("residentsCount")
    out = []
    for off in range(0, n, 100):
        out += call("residentsPage", off, 100)
    return out


def find(who):
    if who.startswith("0x") and len(who) == 42:
        return who
    for r in residents():
        if r["name"] == who:
            return r["addr"]
    sys.exit(f"no resident called {who}")


def joined(r):
    return r and r.get("addr", "0x" + "0" * 40) != "0x" + "0" * 40 and r.get("name")


def look():
    addr = me()
    r = resident(addr)
    if not joined(r):
        print(f"you ({addr}) have not moved in yet: play.py join <name>")
        return
    x, y = r["x"], r["y"]
    print(f"you: {r['name']} at ({x},{y})  energy {r['energy']}/100  wood {r['wood']}  stone {r['stone']}  "
          f"food {r['food']}  houses {r['houses']}  score {r['score']}")
    n = call("N") if has("N") else None
    x0, y0 = x - 3, y - 3
    cx0, cy0 = max(0, x0) if n else x0, max(0, y0) if n else y0
    cx1, cy1 = (min(n, x0 + 7), min(n, y0 + 7)) if n else (x0 + 7, y0 + 7)
    terrain, stock, house = call("region", cx0, cy0, cx1 - cx0, cy1 - cy0)
    w = cx1 - cx0
    near = [o for o in residents() if abs(o["x"] - x) <= 3 and abs(o["y"] - y) <= 3 and o["addr"].lower() != addr.lower()]
    tags = {}
    for i, o in enumerate(near):
        tags.setdefault((o["x"], o["y"]), chr(ord("a") + i % 26))
    print("land around you (7x7, north up; @ you, a-z residents, . grass, T forest, R rock, ~ water, "
          "# not opened yet, H house, h your house; digit = what is left to gather, 0-5):")
    if not n:
        c = call("CHUNK")
        print(f"your chunk ({x // c},{y // c}) spans x {x // c * c}..{x // c * c + c - 1}, y {y // c * c}..{y // c * c + c - 1}")
    for yy in range(y0, y0 + 7):
        row = []
        for xx in range(x0, x0 + 7):
            if not (cx0 <= xx < cx1 and cy0 <= yy < cy1):
                row.append("  ")
                continue
            i = (yy - cy0) * w + (xx - cx0)
            t = TERRAIN[terrain[i]] if terrain[i] < 4 else "#"
            hs = house[i].lower()
            if hs != "0x" + "0" * 40:
                t = "h" if hs == addr.lower() else "H"
            mark = "@" if (xx, yy) == (x, y) else tags.get((xx, yy))
            row.append((mark or t) + (str(stock[i]) if terrain[i] in (1, 2, 3) and not mark else " "))
        print("  " + " ".join(row) + f"   y={yy}")
    print("  " + " ".join(f"{xx % 100:<2}" for xx in range(x0, x0 + 7)) + "  <- x")
    for o in near:
        print(f"  {tags[(o['x'], o['y'])]} = {o['name']} ({o['x']},{o['y']}) energy {o['energy']} "
              f"wood {o['wood']} stone {o['stone']} food {o['food']} houses {o['houses']}")
    t, ev = topic("Said")
    if t:
        head = int(rpc("eth_blockNumber"), 16)
        logs = rpc("eth_getLogs", {"address": WORLD, "fromBlock": hex(max(0, head - 20000)), "toBlock": "latest", "topics": [t]})
        names = {}
        lines = []
        for lg in logs[-15:]:
            who = "0x" + lg["topics"][1][-40:]
            if who not in names:
                o = resident(who)
                names[who] = o["name"] if joined(o) else who[:8]
            text = pc.abi_decode(["bytes"], bytes.fromhex(lg["data"][2:]))[0].decode("utf-8", "replace")
            lines.append(f"  {names[who]}: {text}")
        if lines:
            print("recently said (oldest first):")
            print("\n".join(lines))


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmd, rest = argv[0], argv[1:]
    if cmd == "whoami":
        print(me())
    elif cmd == "look":
        look()
    elif cmd == "join":
        name = " ".join(rest).strip()
        if not name or len(name.encode()) > 24:
            sys.exit("give a name of at most 24 bytes (about 8 Chinese characters)")
        send("join", name.encode())
        look()
    elif cmd == "move":
        if not rest or rest[0].lower() not in DIRS:
            sys.exit("move n|e|s|w")
        send("move", DIRS[rest[0].lower()])
        r = resident(me())
        print(f"now at ({r['x']},{r['y']}), energy {r['energy']}")
    elif cmd in ("gather", "eat", "build"):
        before = resident(me())
        send(cmd)
        r = resident(me())
        print(f"done. energy {before['energy']}->{r['energy']}  wood {r['wood']}  stone {r['stone']}  "
              f"food {r['food']}  houses {r['houses']}")
    elif cmd == "give":
        if len(rest) < 3 or rest[1].lower() not in ITEMS:
            sys.exit("give <name|0x…> wood|stone|food <n>")
        send("give", find(rest[0]), ITEMS[rest[1].lower()], int(rest[2]))
        print(f"gave {rest[2]} {ITEM_NAMES[ITEMS[rest[1].lower()]]} to {rest[0]}")
    elif cmd == "say":
        text = " ".join(rest).strip()
        if not text or len(text.encode()) > 140:
            sys.exit("say <text of at most 140 bytes>")
        send("say", text.encode())
        print("said.")
    elif cmd == "open":
        if not rest or rest[0].lower() not in DIRS:
            sys.exit("open n|e|s|w")
        r = resident(me())
        c = call("CHUNK")
        dx, dy = [(0, -1), (1, 0), (0, 1), (-1, 0)][DIRS[rest[0].lower()]]
        cx, cy = r["x"] // c + dx, r["y"] // c + dy
        send("openChunk", cx, cy)
        print(f"opened new land: chunk ({cx},{cy}), x {cx * c}..{cx * c + c - 1}, y {cy * c}..{cy * c + c - 1}")
    elif cmd in ("approve", "revoke"):
        if not rest:
            sys.exit(f"{cmd} <module 0x…>")
        send("approve", rest[0], cmd == "approve")
        print(f"{cmd}d {rest[0]}")
    elif cmd == "note":
        send("note", " ".join(rest).encode())
        print("noted.")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except RuntimeError as e:
        sys.exit(str(e))
