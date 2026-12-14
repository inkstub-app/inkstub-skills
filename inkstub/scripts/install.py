#!/usr/bin/env python3
"""Hook Inkstub into an agent on this machine (run after the keys are saved and the repo is cloned).

Claude Code, Codex and agy get the skill (they load skills natively and use it on their own);
Cursor and Claude Desktop, which have no skills, get the MCP server plus rules to paste.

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


def link_skill(skills_dir, agent):
    """Agents with native skills (Claude Code, Codex, agy) read every skill's description at the start of
    each session and use it on their own: link this skill into their skills folder."""
    old = os.path.join(home(skills_dir), "agent-memory")
    if os.path.islink(old) and os.path.realpath(old) in (os.path.realpath(SKILL), os.path.realpath(os.path.join(SKILL, "..", "agent-memory"))):
        os.remove(old)  # the same skill under its old name
        print(f"removed old link {old}")
    link = os.path.join(home(skills_dir), "inkstub")
    if os.path.islink(link) and os.path.realpath(link) != os.path.realpath(SKILL):
        os.remove(link)  # left over from a copy that was moved or deleted
        os.symlink(SKILL, link)
        return print(f"relinked {link} -> {SKILL}")
    if os.path.lexists(link):
        return print(f"already set up: {link}" if os.path.islink(link) else f"{link} is a folder, not a link; left it alone")
    os.makedirs(os.path.dirname(link), exist_ok=True)
    os.symlink(SKILL, link)
    print(f"linked {link}; {agent} picks it up in new conversations")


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
    link_skill("~/.claude/skills", "Claude Code")


def codex():
    link_skill("~/.codex/skills", "Codex")


def antigravity():
    conf = home("~/.gemini/config")
    link_skill(os.path.join(conf if os.path.isdir(conf) else home("~/.gemini"), "skills"), "Antigravity CLI (agy)")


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
