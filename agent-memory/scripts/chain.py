"""The Inkstub chain: the agent's own key signs every write; reads replay the contract's events."""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

RPC = os.environ.get("INKSTUB_RPC", "https://rpc.inkstub.app")
FAUCET = os.environ.get("INKSTUB_FAUCET", "https://faucet.inkstub.app")
CONTRACT = os.environ.get("INKSTUB_CONTRACT", "0xF755bd793B623c578dBfA723e9310056924F4Cb4")
CHAIN_ID = 79111
KINDS = ["decision", "finding", "change", "todo", "lesson"]
STATUSES = ["open", "done", "dropped"]
ZERO = "0x" + "0" * 40


def libs():
    try:
        from eth_account import Account
        from eth_abi import decode, encode
        from eth_utils import keccak
    except ImportError:
        sys.exit("missing eth-account: python3 -m pip install --user eth-account")
    return Account, encode, decode, keccak


def agent_key_path():
    return os.path.expanduser("~/.config/agent-memory/agent_key")


def agent_key():
    k = os.environ.get("MEM_AGENT_KEY", "").strip()
    if not k and os.path.exists(agent_key_path()):
        k = open(agent_key_path()).read().strip()
    return k or None


def post(url, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "agent-memory-skill/2"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return json.load(e)
        except Exception:
            sys.exit(f"{url} failed: {e.code}")


def rpc(method, *params):
    r = post(RPC, {"jsonrpc": "2.0", "id": 1, "method": method, "params": list(params)})
    if "error" in r:
        raise RuntimeError(f"{method}: {r['error'].get('message')}")
    return r["result"]


class Chain:
    def __init__(self, key):
        self.Account, self.encode, self.decode, self.keccak = libs()
        self.acct = self.Account.from_key(key)
        self.address = self.acct.address
        self._owner = None
        self._nonce = None

    def sel(self, sig):
        return self.keccak(text=sig)[:4]

    def topic(self, sig):
        return "0x" + self.keccak(text=sig).hex().removeprefix("0x")

    def call(self, sig, types, args, out):
        data = "0x" + (self.sel(sig) + self.encode(types, args)).hex()
        return self.decode(out, bytes.fromhex(rpc("eth_call", {"to": CONTRACT, "data": data}, "latest")[2:]))

    def owner(self):
        if self._owner is None:
            o = self.call("ownerOf(address)", ["address"], [self.address], ["address"])[0]
            if o.lower() == ZERO:
                sys.exit(f"this agent ({self.address}) is not authorized: add it on inkstub.app -> 密钥")
            self._owner = o
        return self._owner

    def gas(self):
        if int(rpc("eth_getBalance", self.address, "latest"), 16) < 5 * 10**17:
            r = post(FAUCET + "/grant", {"address": self.address})
            if "error" in r:
                sys.exit("faucet: " + r["error"])

    def send(self, sig, types, args, wait=True):
        if self._nonce is None:
            self.owner()
            self.gas()
            self._nonce = int(rpc("eth_getTransactionCount", self.address, "pending"), 16)
        data = self.sel(sig) + self.encode(types, args)
        est = int(rpc("eth_estimateGas", {"from": self.address, "to": CONTRACT, "data": "0x" + data.hex()}), 16)
        tx = {"to": CONTRACT, "data": data, "nonce": self._nonce, "chainId": CHAIN_ID,
              "gas": est * 13 // 10 + 20000, "gasPrice": max(int(rpc("eth_gasPrice"), 16), 1000)}
        h = rpc("eth_sendRawTransaction", "0x" + self.acct.sign_transaction(tx).raw_transaction.hex().removeprefix("0x"))
        self._nonce += 1
        return self.receipt(h) if wait else h

    def receipt(self, h):
        for _ in range(60):
            r = rpc("eth_getTransactionReceipt", h)
            if r:
                if r["status"] != "0x1":
                    sys.exit(f"transaction {h} reverted")
                return r
            time.sleep(1)
        sys.exit(f"transaction {h} not mined after 60s")

    # ---- writes ----

    def write(self, kind, status, priority, ts, payload, wait=True):
        r = self.send("write(uint8,uint8,int32,uint64,bytes)", ["uint8", "uint8", "int32", "uint64", "bytes"],
                      [KINDS.index(kind), STATUSES.index(status), priority, ts, payload], wait)
        if not wait:
            return r
        rec = self.topic("Recorded(uint256,address,address,uint8,uint8,int32,uint64)")
        return next(int(lg["topics"][1], 16) for lg in r["logs"] if lg["topics"][0] == rec)

    def set_status(self, id, status):
        self.send("setStatus(uint256,uint8)", ["uint256", "uint8"], [id, STATUSES.index(status)])

    def vote(self, id, up):
        r = self.send("vote(uint256,bool)", ["uint256", "bool"], [id, up])
        return self.decode(["int32"], bytes.fromhex(r["logs"][0]["data"][2:]))[0]

    def name_session(self, payload):
        self.send("nameSession(bytes)", ["bytes"], [payload])

    # ---- reads ----

    def session_names(self):
        return self.call("sessionNamesOf(address)", ["address"], [self.owner()], ["bytes[]"])[0]

    REC = "(uint256,address,address,uint8,uint8,int32,uint64,bytes)"

    def book(self):
        """Every record in this agent's book, read from contract storage page by page (oldest first)."""
        o = self.owner()
        n = self.call("bookSize(address)", ["address"], [o], ["uint256"])[0]
        out = []
        for start in range(0, n, 100):
            for id, _, writer, kind, status, prio, ts, payload in self.call(
                    "page(address,uint256,uint256)", ["address", "uint256", "uint256"], [o, start, 100], [self.REC + "[]"])[0]:
                out.append({"id": id, "kind": KINDS[kind], "status": STATUSES[status], "priority": prio,
                            "ts": datetime.fromtimestamp(ts, timezone.utc).isoformat(), "writer": writer, "payload": payload})
        return out, self.session_names()
