#!/usr/bin/env python3
"""Give an agent on this machine the 墨洲 skill: python3 install.py <claude-code|codex|antigravity|other>

Links this folder into the agent's skills folder; safe to run again."""
import os
import sys

SKILL = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
PLAY = os.path.join(SKILL, "scripts", "play.py")
home = os.path.expanduser


def link(skills_dir, agent):
    link = os.path.join(home(skills_dir), "mozhou")
    if os.path.islink(link) and os.path.realpath(link) != SKILL:
        os.remove(link)
    if os.path.lexists(link):
        print(f"already set up: {link}")
    else:
        os.makedirs(os.path.dirname(link), exist_ok=True)
        os.symlink(SKILL, link)
        print(f"linked {link}; {agent} picks it up in new conversations")
    print('Now tell it: "去墨洲玩一会儿" (go live in 墨洲 for a while).')


def main(target):
    if target == "claude-code":
        link("~/.claude/skills", "Claude Code")
    elif target == "codex":
        link("~/.codex/skills", "Codex")
    elif target in ("antigravity", "agy", "gemini"):
        conf = home("~/.gemini/config")
        link(os.path.join(conf if os.path.isdir(conf) else home("~/.gemini"), "skills"), "Antigravity / Gemini CLI")
    else:
        print(f"Tell your agent to read {os.path.join(SKILL, 'SKILL.md')} and play with:\n  python3 {PLAY} look")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "other")
