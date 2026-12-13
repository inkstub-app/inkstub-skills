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


RULES = """<!-- inkstub:start -->
## Inkstub (烂笔头): the owner's project record
The `inkstub` MCP tools keep the owner's record of decisions, findings, shipped changes, todos and lessons. You (the main agent; subagents return to you) must call `inkstub_record` right after each of these, without being asked:
- decision: the owner decides, approves, rejects or postpones something
- finding: something established with data (a measurement, a root cause, a result)
- change: something shipped (merged, deployed, a job started or stopped)
- todo: an agreed next step that is not done yet
- lesson: the owner corrected or scolded you: what you did wrong, what to do instead
When you delegate to a subagent, record once its result is back. Before answering what was decided, found or left open, look it up with `inkstub_list` / `inkstub_find`. Write in the owner's language: the title one plain sentence, the body the why and key numbers. Don't log routine progress.
<!-- inkstub:end -->
"""


def add_rules(path):
    """Put the when-to-record rules in the agent's global instructions; MCP instructions alone are not always read."""
    path = home(path)
    text = open(path).read() if os.path.exists(path) else ""
    if "<!-- inkstub:start -->" in text:
        start, end = text.index("<!-- inkstub:start -->"), text.index("<!-- inkstub:end -->") + len("<!-- inkstub:end -->\n")
        new = text[:start] + RULES + text[end:]
    else:
        new = text + ("\n" if text and not text.endswith("\n") else "") + ("\n" if text else "") + RULES
    if new == text:
        return print(f"rules already in {path}")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(new)
    except PermissionError:
        return print(f"{path} is read-only; so the agent records on its own, add this to it yourself:\n\n{RULES}")
    print(f"added the when-to-record rules to {path}")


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
    add_rules("~/.codex/AGENTS.md")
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
    conf = home("~/.gemini/config")
    add_rules(os.path.join(conf if os.path.isdir(conf) else home("~/.gemini"), "GEMINI.md"))
    listed = subprocess.run([agy, "mcp", "list"], capture_output=True, text=True).stdout
    if "inkstub" in listed:
        return print("already set up in Antigravity CLI")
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


def paste_rules(where):
    print(f"\nSo it records on its own, paste this into {where}:\n\n" + RULES.split("\n", 1)[1].rsplit("<!--", 1)[0])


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
    "cursor": lambda: (merge_json("~/.cursor/mcp.json", "cursor"), paste_rules("Cursor → Settings → Rules → User Rules")),
    "claude-desktop": lambda: (claude_desktop(), paste_rules("Claude → Settings → Profile → personal preferences")),
    "antigravity": antigravity,
    "other": other,
}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in TARGETS:
        sys.exit("usage: install.py <" + "|".join(TARGETS) + ">")
    TARGETS[sys.argv[1]]()
