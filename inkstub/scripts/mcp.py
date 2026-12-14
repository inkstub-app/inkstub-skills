#!/usr/bin/env python3
"""Inkstub (烂笔头) as an MCP server (stdio), for agents that speak MCP: Claude Desktop,
Cursor, Codex, VS Code and others. Each tool runs mem.py on this machine, so the keys
in ~/.config/inkstub/ never leave it. No dependencies beyond the skill's own.

Client config:  {"command": "python3", "args": ["~/.claude/inkstub-skills/inkstub/scripts/mcp.py"]}
(give the full path; set env MEM_AGENT to name the agent, else the client's name is used).
"""
import json
import os
import subprocess
import sys
import time
import uuid

MEM = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mem.py")
KINDS = ["decision", "finding", "change", "todo", "lesson"]

INSTRUCTIONS = """Inkstub (烂笔头) is the owner's private project record, encrypted on this machine and kept on the Inkstub chain; they read it at https://inkstub.app and vote ▲/▼ to set priority (votes only change priority, nothing else).
Write one record right after each of these happens, not batched at the end:
- decision: the owner decides, approves, rejects or postpones something
- finding: something established with data (a measurement, a root cause, a result)
- change: a change shipped (merged, deployed, a job started or stopped)
- todo: an agreed next step not done yet (status open)
- lesson: the owner corrected or scolded you: what you did wrong and what to do instead
Titles are one plain sentence a reader understands alone; bodies give the why and key numbers in 2-4 sentences, in the owner's language. Don't log routine progress.
Once the conversation's subject is clear, name it with inkstub_name_session (a few words in the owner's language, e.g. the project and the task); rename it if the subject changes.
When the owner asks what was decided, found or left open, answer from inkstub_list / inkstub_find. Open todos come highest priority first: work from the top. When a todo is finished or abandoned, set its status. If the owner is frustrated, first search for an earlier decision or lesson you went against, then record the lesson."""

TOOLS = [
    {"name": "inkstub_record", "description": "Write one record into the owner's Inkstub book. Call it on your own, right after the owner decides something, you establish a finding with data, something ships, a next step is agreed, or the owner corrects you; don't wait to be asked.",
     "inputSchema": {"type": "object", "required": ["kind", "topic", "title"], "properties": {
         "kind": {"type": "string", "enum": KINDS},
         "topic": {"type": "string", "description": "short project word, reuse existing topics"},
         "title": {"type": "string", "description": "one plain sentence"},
         "body": {"type": "string", "description": "why and key numbers, 2-4 sentences"},
         "refs": {"type": "array", "items": {"type": "string"}, "description": "full URLs (PRs, issues)"},
         "status": {"type": "string", "enum": ["open", "done", "dropped"], "description": "default: open for todo, else done"}}}},
    {"name": "inkstub_list", "description": "List records, highest priority first, then newest.",
     "inputSchema": {"type": "object", "properties": {
         "filter": {"type": "string", "description": "open | removed | a kind | a topic | host:<h> | agent:<a> | session:<id>; empty for all"},
         "limit": {"type": "integer", "default": 30}}}},
    {"name": "inkstub_find", "description": "Search records by text in topic, title and body. Use it before answering what was decided, found or left open, and when the owner is frustrated (was this decided before?).",
     "inputSchema": {"type": "object", "required": ["text"], "properties": {
         "text": {"type": "string"}, "limit": {"type": "integer", "default": 20}}}},
    {"name": "inkstub_set_status", "description": "Mark a record open, done or dropped.",
     "inputSchema": {"type": "object", "required": ["id", "status"], "properties": {
         "id": {"type": "integer"}, "status": {"type": "string", "enum": ["open", "done", "dropped"]}}}},
    {"name": "inkstub_priority", "description": "Raise (up) or lower (down) a record's priority by one, only when the owner asks or to sink something obsolete. Below 0 hides it.",
     "inputSchema": {"type": "object", "required": ["id", "direction"], "properties": {
         "id": {"type": "integer"}, "direction": {"type": "string", "enum": ["up", "down"]}}}},
    {"name": "inkstub_name_session", "description": "Name this conversation in the owner's book (shown as its filter chip on inkstub.app).",
     "inputSchema": {"type": "object", "required": ["name"], "properties": {
         "name": {"type": "string", "description": "a few words: project and task"}}}},
    {"name": "inkstub_whoami", "description": "This agent's address and whose book it writes in.",
     "inputSchema": {"type": "object", "properties": {}}},
]


def args_for(name, a):
    if name == "inkstub_record":
        kind = a["kind"]
        status = a.get("status") or ("open" if kind == "todo" else "done")
        return ["add", kind, a["topic"], a["title"], a.get("body", ""), ",".join(a.get("refs") or []), status]
    if name == "inkstub_list":
        return ["list", a.get("filter", ""), str(a.get("limit", 30)), "--all"]
    if name == "inkstub_find":
        return ["find", a["text"], str(a.get("limit", 20)), "--all"]
    if name == "inkstub_set_status":
        return ["status", str(a["id"]), a["status"]]
    if name == "inkstub_priority":
        return [a["direction"], str(a["id"])]
    if name == "inkstub_whoami":
        return ["whoami"]
    raise ValueError("unknown tool " + name)


def paired():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from chain import keys_dir
    d = keys_dir()
    return (os.environ.get("MEM_AGENT_KEY") or os.path.exists(os.path.join(d, "agent_key"))) and \
        (os.environ.get("MEM_CONTENT_KEY") or os.path.exists(os.path.join(d, "content_key")))


def call(name, a, env):
    if not paired():
        p = subprocess.run([sys.executable, MEM, "pair"], capture_output=True, text=True, env=env, timeout=120)
        url = p.stdout.strip().splitlines()[-1] if p.returncode == 0 and p.stdout.strip() else (p.stdout + p.stderr).strip()
        return {"content": [{"type": "text", "text":
                "Inkstub is not set up on this machine yet. Give the owner this link to open in a browser and approve "
                f"(valid 15 minutes); then call the tool again:\n{url}"}], "isError": False}
    if name == "inkstub_name_session":
        # The conversation is named on its first record; with none yet, keep the name for that one.
        env["MEM_SESSION_NAME"] = a["name"]
        p = subprocess.run([sys.executable, MEM, "name", env["MEM_SESSION"], a["name"], "--agent"], capture_output=True, text=True, env=env, timeout=300)
        out = p.stdout + p.stderr
        text = ("ok: " + a["name"] if p.returncode == 0 else
                "the owner already named this conversation; keeping their name" if "owner named" in out else
                "will be used for this conversation's first record")
        return {"content": [{"type": "text", "text": text}], "isError": False}
    p = subprocess.run([sys.executable, MEM] + args_for(name, a), capture_output=True, text=True, env=env, timeout=300)
    out = (p.stdout + p.stderr).strip() or "ok"
    return {"content": [{"type": "text", "text": out}], "isError": p.returncode != 0}


def main():
    env = dict(os.environ)
    native = [env.pop(v, None) for v in ("ANTIGRAVITY_ROOT_CONVERSATION_ID", "ANTIGRAVITY_CONVERSATION_ID", "CODEX_THREAD_ID")]
    env["MEM_SESSION"] = next(filter(None, native), None) or env.get("MEM_SESSION") or "mcp-" + uuid.uuid4().hex[:12]
    for line in sys.stdin:
        if not line.strip():
            continue
        msg = json.loads(line)
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if mid is None:
            continue  # notifications
        try:
            if method == "initialize":
                if "MEM_AGENT" not in env:
                    env["MEM_AGENT"] = (params.get("clientInfo") or {}).get("name") or "mcp"
                env.setdefault("MEM_SESSION_NAME", f"{env['MEM_AGENT'].split('/')[0]} {time.strftime('%m-%d')}")
                result = {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                          "capabilities": {"tools": {}},
                          "serverInfo": {"name": "inkstub", "version": "1.0.0"},
                          "instructions": INSTRUCTIONS}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = call(params["name"], params.get("arguments") or {}, env)
            elif method == "ping":
                result = {}
            else:
                reply = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found: " + str(method)}}
                print(json.dumps(reply, ensure_ascii=False), flush=True)
                continue
            reply = {"jsonrpc": "2.0", "id": mid, "result": result}
        except Exception as e:
            reply = {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": str(e)}], "isError": True}}
        print(json.dumps(reply, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
