#!/usr/bin/env python3
"""Hook Inkstub into an agent on this machine (run after the keys are saved and the repo is cloned).

  python3 install.py <claude-code|codex|cursor|claude-desktop|antigravity|other>

Safe to run again: whatever is already set up is left alone, and a config file that
does not parse is never overwritten.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
MCP = os.path.join(HERE, "mcp.py")
home = os.path.expanduser


def server(agent):
    return {"command": sys.executable, "args": [MCP], "env": {"MEM_AGENT": agent}}


def merge_json(path, agent):
    path = home(path)
    cfg = {}
    if os.path.exists(path):
        try:
            with open(path) as f:
                raw = f.read()
            cfg = json.loads(raw) if raw.strip() else {}
        except ValueError:
            sys.exit(f"{path} is not valid JSON; add this under mcpServers yourself:\n" +
                     json.dumps({"inkstub": server(agent)}, indent=2))
    if "inkstub" in cfg.get("mcpServers", {}):
        return print(f"already set up in {path}")
    cfg.setdefault("mcpServers", {})["inkstub"] = server(agent)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    print(f"added inkstub to {path}; restart {agent} to pick it up")


def claude_code():
    link = home("~/.claude/skills/agent-memory")
    if os.path.lexists(link):
        return print(f"already set up: {link}")
    os.makedirs(os.path.dirname(link), exist_ok=True)
    os.symlink(SKILL, link)
    print(f"linked {link}; Claude Code picks it up in new conversations")


def codex():
    path = home("~/.codex/config.toml")
    text = open(path).read() if os.path.exists(path) else ""
    if "[mcp_servers.inkstub]" in text:
        return print(f"already set up in {path}")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        f.write(f'\n[mcp_servers.inkstub]\ncommand = {json.dumps(sys.executable)}\nargs = [{json.dumps(MCP)}]\n'
                f'env = {{ MEM_AGENT = "codex" }}\n')
    print(f"added inkstub to {path}; restart Codex to pick it up")


def antigravity():
    import shutil
    import subprocess
    agy = shutil.which("agy")
    if not agy:
        sys.exit("agy not found: install Antigravity CLI first (https://antigravity.google/cli)")
    subprocess.run([agy, "mcp", "add", "--env", "MEM_AGENT=antigravity", "inkstub", sys.executable, MCP], check=True)
    print("added inkstub to Antigravity CLI (agy mcp list shows it)")


def claude_desktop():
    if sys.platform == "darwin":
        d = "~/Library/Application Support/Claude"
    elif os.name == "nt" or os.environ.get("APPDATA"):
        d = os.path.join(os.environ["APPDATA"], "Claude")
    else:
        d = "~/.config/Claude"
    merge_json(os.path.join(d, "claude_desktop_config.json"), "claude-desktop")


def other():
    mem = os.path.join(HERE, "mem.sh")
    print(f"""Add this to your agent's instructions (e.g. AGENTS.md):

## Inkstub (烂笔头)
Right after a decision, a finding backed by data, a shipped change, a new todo, or a correction from the owner, record it:
`MEM_AGENT=<your name> {mem} add <decision|finding|change|todo|lesson> <topic> "<one-sentence title>" "<why, 2-4 sentences>" "<url1,url2>"`.
Read {os.path.join(SKILL, "SKILL.md")} once for the full rules (listing, statuses, priorities).""")


TARGETS = {
    "claude-code": claude_code,
    "codex": codex,
    "cursor": lambda: merge_json("~/.cursor/mcp.json", "cursor"),
    "claude-desktop": claude_desktop,
    "antigravity": antigravity,
    "other": other,
}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in TARGETS:
        sys.exit("usage: install.py <" + "|".join(TARGETS) + ">")
    TARGETS[sys.argv[1]]()
