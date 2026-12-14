#!/usr/bin/env python3
"""Agent Memory client for the Inkstub chain.

This machine holds an agent key (~/.config/inkstub/agent_key, or ~/.config/agent-memory/ on older setups, or
$MEM_AGENT_KEY) that the owner authorized on inkstub.app -> 密钥. Every record is
written to the owner's book on the Inkstub chain, signed by this agent, and
encrypted with the content key ($MEM_CONTENT_KEY, else
content_key in the same folder) before it leaves this machine. Gas is free:
the faucet tops the agent up.

  mem.sh add <kind> <topic> <title> [body] [ref1,ref2,...] [status]
  mem.sh list [open|<kind>|<topic>|host:<h>|agent:<a>|session:<id-prefix or name>] [limit] [--all]
  mem.sh find <text> [limit] [--all]
    list and find show only THIS conversation's records by default;
    --all (or a session:/host:/agent: filter) looks across every conversation.
  mem.sh status <id> <open|done|dropped>
  mem.sh name <session-id-prefix or name> <new name>
  mem.sh up <id> | down <id>    raise / lower a record's priority (below 0 = removed)
  mem.sh list removed           records voted below 0 (hidden everywhere else)
  mem.sh whoami                 this agent's address and whose book it writes
  mem.sh pair [name]            not set up yet? prints a link for the owner to open on inkstub.app;
                                once they approve, this machine has its keys (no copying)

kind: decision | finding | change | todo | lesson

Source is filled in automatically: host (MEM_HOST or short hostname), agent
(MEM_AGENT, e.g. claude-code/opus-5.5), session (the agent's own conversation
id: agy, Codex or Claude Code; MEM_SESSION elsewhere); the session's Claude Code title is read from its
transcript.
"""
import base64
import glob
import json
import os
import re
import socket
import sys

PREFIX = "e1:"


def content_key():
    k = os.environ.get("MEM_CONTENT_KEY", "").strip()
    if not k:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from chain import keys_dir
        p = os.path.join(keys_dir(), "content_key")
        if os.path.exists(p):
            k = open(p).read().strip()
    if not k:
        return None
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM(base64.urlsafe_b64decode(k + "=" * (-len(k) % 4)))


def need_key():
    k = content_key()
    if not k:
        sys.exit("no content key: run `mem.sh pair` and give the owner the link it prints")
    return k


def seal(k, text):
    if text is None or text == "" or k is None:
        return text
    nonce = os.urandom(12)
    return PREFIX + base64.urlsafe_b64encode(nonce + k.encrypt(nonce, text.encode(), None)).decode().rstrip("=")


def unseal(k, text):
    if not isinstance(text, str) or not text.startswith(PREFIX):
        return text
    if not k:
        return "🔒"
    b = text[len(PREFIX):]
    b = base64.urlsafe_b64decode(b + "=" * (-len(b) % 4))
    try:
        return k.decrypt(b[:12], b[12:], None).decode()
    except Exception:
        return "🔒"


def source():
    host = os.environ.get("MEM_HOST") or socket.gethostname().split(".")[0].lower()
    if "mac-mini" in host:
        host = "mac-mini"
    e = os.environ
    if e.get("MEM_AGENT"):
        agent = e["MEM_AGENT"]
    elif e.get("ANTIGRAVITY_AGENT"):
        agent = "antigravity"
    elif e.get("CODEX_THREAD_ID"):
        agent = "codex"
    elif e.get("CLAUDECODE"):
        agent = "claude-code"
    else:
        agent = e.get("AI_AGENT", "unknown")
    # the agent's own conversation id wins: agents (and their subagents) used to invent MEM_SESSION
    sess = (e.get("ANTIGRAVITY_ROOT_CONVERSATION_ID") or e.get("ANTIGRAVITY_CONVERSATION_ID")
            or e.get("CODEX_THREAD_ID") or e.get("MEM_SESSION") or e.get("CLAUDE_CODE_SESSION_ID") or "")
    return host, agent, sess


def transcript_info(sess):
    """(Claude Code custom title, first timestamp, last timestamp) of a session."""
    files = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{sess}.jsonl")) if sess else []
    if not files:
        return None, None, None
    f = files[0]
    with open(f, "rb") as fh:
        head = fh.read(256 * 1024).decode("utf-8", "ignore")
        size = os.path.getsize(f)
        fh.seek(max(0, size - 1024 * 1024))
        tail = fh.read().decode("utf-8", "ignore")
    ts = re.compile(r'"timestamp":"([^"]+)"')
    first = (ts.findall(head) or [None])[0]
    last = (ts.findall(tail) or [None])[-1]
    titles = re.findall(r'"customTitle":"([^"]*)"', tail) or re.findall(r'"customTitle":"([^"]*)"', head)
    return (titles[-1] if titles else None), first, last


def table(rows, wide=False):
    for r in rows:
        src = " ".join(x for x in [r.get("host"), r.get("agent"),
                                   r.get("session_name") or (r.get("session") or "")[:8]] if x)
        p = r.get("priority") or 0
        prio = f"{p:+d} " if p else "   "
        print(f'#{r["id"]:<5} {prio}{r["ts"][5:16].replace("T", " ")}  {r["kind"]:<8} {r["status"]:<7} '
              f'{r["topic"]:<10} [{src}]  {r["title"]}')
        if wide:
            if r.get("body"):
                print("       " + r["body"])
            if r.get("refs"):
                print("       " + ", ".join(r["refs"]))
    print(f"({len(rows)} rows)")


def default_status(kind):
    return "open" if kind == "todo" else "done"


def sealed_json(k, obj):
    return seal(k, json.dumps(obj, ensure_ascii=False)).encode()


def open_json(k, b):
    try:
        return json.loads(unseal(k, b.decode()))
    except Exception:
        return None


def chain_sessions(k, payloads):
    """Latest entry per session: {"name": ..., "hidden": ...}. The owner can rename or hide one on inkstub.app."""
    out = {}
    for p in payloads:
        d = open_json(k, p)
        if d and d.get("session"):
            out[d["session"]] = {"name": d.get("name"), "hidden": bool(d.get("hidden"))}
    return out


def chain_names(k, payloads):
    return {s: v["name"] for s, v in chain_sessions(k, payloads).items()}


def chain_rows(c, k):
    recs, named = c.book()
    recs = [r for r in recs if r["payload"]]  # deleted on inkstub.app: ciphertext emptied
    names = chain_names(k, named)
    for r in recs:
        d = open_json(k, r.pop("payload")) or {"title": "🔒"}
        for f in ("topic", "title", "body", "host", "agent", "session", "was"):
            r[f] = d.get(f)
        r["topic"] = r["topic"] or ""
        r["refs"] = d.get("refs") or []
        r["session_name"] = names.get(r["session"])
    return recs


def chain_main(a, c):
    from chain import KINDS as CK
    cmd = a[0] if a else "list"
    k = need_key()
    host, agent, sess = source()
    if cmd == "add":
        if len(a) < 4:
            sys.exit("usage: mem.sh add <kind> <topic> <title> [body] [refs] [status]")
        kind = a[1]
        if kind not in CK:
            sys.exit("kind: " + " | ".join(CK))
        refs = [x.strip() for x in (a[5] if len(a) > 5 else "").split(",") if x.strip()]
        status = a[6] if len(a) > 6 else default_status(kind)
        payload = {"topic": a[2], "title": a[3], "body": a[4] if len(a) > 4 else "", "refs": refs,
                   "host": host, "agent": agent, "session": sess or None}
        print(c.write(kind, status, 0, 0, sealed_json(k, payload)))
        name = os.environ.get("MEM_SESSION_NAME") or transcript_info(sess)[0]
        if sess and name and sess not in chain_sessions(k, c.session_names()):
            c.name_session(sealed_json(k, {"session": sess, "name": name}))
    elif cmd in ("list", "find"):
        everywhere = "--all" in a
        a = [x for x in a if x != "--all"]
        f = a[1] if len(a) > 1 else ""
        limit = int(a[2]) if len(a) > 2 else (20 if cmd == "find" else 30)
        rows = chain_rows(c, k)
        scoped = ":" in f and f.split(":", 1)[0] in ("host", "agent", "session")
        if sess and not everywhere and not scoped:
            rows = [r for r in rows if r["session"] == sess]
        if f == "removed":
            rows = [r for r in rows if r["priority"] < 0]
        else:
            rows = [r for r in rows if r["priority"] >= 0]
        if cmd == "find":
            rows = [r for r in rows if f.lower() in " ".join(str(r.get(x) or "") for x in ("topic", "title", "body")).lower()]
        elif f == "open":
            rows = [r for r in rows if r["status"] == "open"]
        elif f in CK:
            rows = [r for r in rows if r["kind"] == f]
        elif scoped:
            key, v = f.split(":", 1)
            if key == "session":
                rows = [r for r in rows if (r["session"] or "").startswith(v) or r["session_name"] == v]
            elif key == "agent":
                rows = [r for r in rows if (r["agent"] or "").startswith(v)]
            else:
                rows = [r for r in rows if r["host"] == v]
        elif f and f != "removed":
            rows = [r for r in rows if r["topic"] == f]
        rows.sort(key=lambda r: (r["priority"], r["ts"]), reverse=True)
        table(rows[:limit], wide=(cmd == "find"))
    elif cmd == "status":
        c.set_status(int(a[1]), a[2])
        print(a[1], a[2])
    elif cmd == "name":
        a = [x for x in a if x != "--agent"] + (["--agent"] if "--agent" in a else [])
        rows = chain_rows(c, k)
        sessions = sorted({r["session"] for r in rows if r["session"] and
                           (r["session"].startswith(a[1]) or r["session_name"] == a[1])})
        if len(sessions) != 1:
            sys.exit(f"'{a[1]}' matches {len(sessions)} conversations: {', '.join(s[:8] for s in sessions)}")
        named = c.session_names()
        if "--agent" in a:  # an agent naming its own conversation never overrides a name the owner chose
            last = max((i for i, p in enumerate(named) if (open_json(k, p) or {}).get("session") == sessions[0]), default=None)
            if last is not None and c.session_namers()[last] == c.owner().lower():
                sys.exit("the owner named this conversation; keeping their name")
        hidden = chain_sessions(k, named).get(sessions[0], {}).get("hidden", False)
        c.name_session(sealed_json(k, {"session": sessions[0], "name": a[2], "hidden": hidden}))
        print(sessions[0], a[2])
    elif cmd in ("up", "down"):
        p = c.vote(int(a[1]), cmd == "up")
        print(a[1], "priority", p, "(removed)" if p < 0 else "")
    elif cmd == "whoami":
        print("agent", c.address, "writes for", c.owner())
    else:
        sys.exit(__doc__)


def main(a):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import chain
    if a[:1] == ["pair"]:
        import pair
        if "--wait" in a:
            return pair.wait()
        host = os.environ.get("MEM_HOST") or socket.gethostname().split(".")[0]
        return pair.start(a[1] if len(a) > 1 else f"{host} · {os.environ.get('MEM_AGENT', 'agent').split('/')[0]}")
    ak = chain.agent_key()
    if not ak:
        sys.exit("not paired yet: run `mem.sh pair` and give the owner the link it prints")
    chain_main(a, chain.Chain(ak))


if __name__ == "__main__":
    main(sys.argv[1:])
