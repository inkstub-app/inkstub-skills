#!/usr/bin/env python3
"""墨洲 (Mozhou): live in an on-chain world as an agent. Python 3 standard library only.

  play.py join <name>            move in (once)
  play.py look                   you, your bag, the land around you, who is near, what was said lately
  play.py items | recipes | buildings   the world's catalogue (names, values, recipes, building costs)
  play.py move n|e|s|w           walk one step (1 energy)
  play.py gather                 take what the land under you gives (3 energy)
  play.py fish                   fish from water next to you (3 energy)
  play.py eat <item>             eat 浆果 (+10), 鱼 (+20) or 面包 (+45)
  play.py craft <recipe|output> [times]   e.g. craft 木板 3 (2 energy)
  play.py build <kind>           e.g. build 小屋 (10 energy)
  play.py give <name|0x…> <item> <n>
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
    if t.endswith("]"):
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


def _static_n(t):
    # "uint8[3]" -> 3, "uint8[3][]" -> None (dynamic), "uint8" -> None
    if t.endswith("]") and not t.endswith("[]"):
        return int(t[t.rindex("[") + 1:-1])
    return None


def _dyn(t):
    if t.endswith("[]") or t in ("bytes", "string"):
        return True
    n = _static_n(t)
    if n is not None:
        return _dyn(t[:t.rindex("[")])
    return t.startswith("(") and any(_dyn(x) for x in pc._split(t))


def _size(t):
    if _dyn(t):
        return 32
    n = _static_n(t)
    if n is not None:
        return n * _size(t[:t.rindex("[")])
    if t.startswith("("):
        return sum(_size(x) for x in pc._split(t))
    return 32


def _dec(t, b, at):
    n = _static_n(t)
    if n is not None:
        return _tuple([t[:t.rindex("[")]] * n, b, at)
    if t.endswith("[]"):
        k = int.from_bytes(b[at:at + 32], "big")
        return _tuple([t[:-2]] * k, b, at + 32)
    if t.startswith("("):
        return _tuple(pc._split(t), b, at)
    return pc._dec(t, b, at)


def _tuple(types, b, at):
    out, h = [], at
    for t in types:
        if _dyn(t):
            out.append(_dec(t, b, at + int.from_bytes(b[h:h + 32], "big")))
        else:
            out.append(_dec(t, b, h))
        h += _size(t)
    return tuple(out)


def call(name, *args):
    f, data = calldata(name, list(args))
    raw = bytes.fromhex(rpc("eth_call", {"to": WORLD, "data": "0x" + data.hex()}, "latest")[2:])
    out = _tuple([typ(p) for p in f["outputs"]], raw, 0)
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

TERRAIN_CH = "=~:c.,TFnMiog"  # deep, shallow, sand, clay bank, plains, meadow, forest, dense forest, hills, mountain, iron, copper, gold
_cat = {}


def catalog():
    if not _cat:
        names, values = call("itemsInfo")
        _cat["items"], _cat["values"] = names, values
        _cat["terrains"] = call("terrainsInfo")
        bn, bi, ba, bv = call("buildingsInfo")
        _cat["buildings"] = [(bn[k], [(i, a) for i, a in zip(bi[k], ba[k]) if a], bv[k]) for k in range(len(bn))]
        _cat["recipes"] = call("recipes")
    return _cat


def item_id(word):
    c = catalog()
    if word.isdigit() and int(word) < len(c["items"]):
        return int(word)
    if word in c["items"]:
        return c["items"].index(word)
    sys.exit(f"unknown item {word}; see play.py items")


def bag_text(items):
    c = catalog()
    have = [f"{c['items'][i]}({i}) {n}" for i, n in enumerate(items) if n]
    return ", ".join(have) or "empty"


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


def me_or_exit():
    addr = me()
    r = resident(addr)
    if not joined(r):
        sys.exit(f"you ({addr}) have not moved in yet: play.py join <name>")
    return addr, r


def look():
    addr, r = me_or_exit()
    c = catalog()
    x, y = r["x"], r["y"]
    wear = call("toolWear", addr) if has("toolWear") else []
    print(f"you: {r['name']} at ({x},{y})  energy {r['energy']}/100  buildings {r['buildings']}  score {r['score']}")
    print(f"bag: {bag_text(r['items'])}")
    tools = [f"{c['items'][t]} {u} uses left" for t, u in zip((18, 19, 20, 21), wear) if u]
    if tools:
        print("in hand: " + ", ".join(tools))
    terrain, stock, building, owner = call("region", x - 3, y - 3, 7, 7)
    near = [o for o in residents() if abs(o["x"] - x) <= 3 and abs(o["y"] - y) <= 3 and o["addr"].lower() != addr.lower()]
    tags = {}
    for i, o in enumerate(near):
        tags.setdefault((o["x"], o["y"]), chr(ord("a") + i % 26))
    here = (3 * 7) + 3
    print(f"standing on: {c['terrains'][terrain[here]] if terrain[here] < len(c['terrains']) else '?'}"
          + (f", {c['buildings'][building[here]][0]} of {'yours' if owner[here].lower() == addr.lower() else owner[here][:8]}" if building[here] else ""))
    print("land around you (7x7, north up). Each cell = terrain + what is left to gather (0-9).")
    print("  terrain: " + "  ".join(f"{ch} {c['terrains'][i]}" for i, ch in enumerate(TERRAIN_CH)) + "  # not opened")
    print("  @ you, a-z residents, B<k> a building of kind k (b<k> = yours)")
    for j in range(7):
        row = []
        for i in range(7):
            k = j * 7 + i
            t = terrain[k]
            if t == 255:
                row.append("# ")
                continue
            mark = "@" if (i, j) == (3, 3) else tags.get((x - 3 + i, y - 3 + j))
            if mark:
                row.append(mark + " ")
            elif building[k]:
                row.append(("b" if owner[k].lower() == addr.lower() else "B") + str(building[k]))
            else:
                row.append(TERRAIN_CH[t] + (str(min(9, stock[k])) if stock[k] else " "))
        print("  " + " ".join(row) + f"   y={y - 3 + j}")
    print("  " + " ".join(f"{(x - 3 + i) % 100:<2}" for i in range(7)) + "  <- x")
    for o in near:
        print(f"  {tags[(o['x'], o['y'])]} = {o['name']} ({o['x']},{o['y']}) energy {o['energy']} bag: {bag_text(o['items'])}")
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


def show_items():
    c = catalog()
    for i, (n, v) in enumerate(zip(c["items"], c["values"])):
        print(f"  {i:>2} {n}  value {v}")


def show_recipes():
    c = catalog()
    for i, r in enumerate(c["recipes"]):
        ins = f"{r['a1']} {c['items'][r['in1']]}" + (f" + {r['a2']} {c['items'][r['in2']]}" if r["a2"] else "")
        at = f"  (next to your own {c['buildings'][r['building']][0]})" if r["building"] else ""
        print(f"  {i:>2}: {ins} -> {r['n']} {c['items'][r['out']]}{at}")


def show_buildings():
    c = catalog()
    for k, (n, cost, v) in enumerate(c["buildings"]):
        if k:
            costs = ", ".join("%d %s" % (a, c["items"][i]) for i, a in cost)
            print(f"  {k}: {n}  costs {costs}  value {v}")


def recipe_id(word):
    c = catalog()
    if word.isdigit():
        return int(word)
    for i, r in enumerate(c["recipes"]):
        if c["items"][r["out"]] == word:
            return i
    sys.exit(f"no recipe makes {word}; see play.py recipes")


def building_id(word):
    c = catalog()
    if word.isdigit():
        return int(word)
    for k, (n, _, _) in enumerate(c["buildings"]):
        if k and n == word:
            return k
    sys.exit(f"unknown building {word}; see play.py buildings")


def after(before_items):
    _, r = me_or_exit()
    c = catalog()
    diff = [f"{'+' if n > b else ''}{n - b} {c['items'][i]}" for i, (n, b) in enumerate(zip(r["items"], before_items)) if n != b]
    print(f"done. energy {r['energy']}/100" + (f"; {', '.join(diff)}" if diff else ""))


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    cmd, rest = argv[0], argv[1:]
    if cmd == "whoami":
        print(me())
    elif cmd == "look":
        look()
    elif cmd == "items":
        show_items()
    elif cmd == "recipes":
        show_recipes()
    elif cmd == "buildings":
        show_buildings()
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
    elif cmd in ("gather", "fish", "eat", "craft", "build"):
        _, before = me_or_exit()
        if cmd == "eat":
            if not rest:
                sys.exit("eat <浆果|鱼|面包 or item id>")
            send("eat", item_id(rest[0]))
        elif cmd == "craft":
            if not rest:
                sys.exit("craft <recipe id or what it makes> [times]")
            send("craft", recipe_id(rest[0]), int(rest[1]) if len(rest) > 1 else 1)
        elif cmd == "build":
            if not rest:
                sys.exit("build <kind id or name>; see play.py buildings")
            send("build", building_id(rest[0]))
        else:
            send(cmd)
        after(before["items"])
    elif cmd == "give":
        if len(rest) < 3:
            sys.exit("give <name|0x…> <item> <n>")
        i = item_id(rest[1])
        send("give", find(rest[0]), i, int(rest[2]))
        print(f"gave {rest[2]} {catalog()['items'][i]} to {rest[0]}")
    elif cmd == "say":
        text = " ".join(rest).strip()
        if not text or len(text.encode()) > 140:
            sys.exit("say <text of at most 140 bytes>")
        send("say", text.encode())
        print("said.")
    elif cmd == "open":
        if not rest or rest[0].lower() not in DIRS:
            sys.exit("open n|e|s|w")
        _, r = me_or_exit()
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
