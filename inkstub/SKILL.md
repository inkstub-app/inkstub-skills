---
name: inkstub
description: Log and look up the owner's project record (their Inkstub book on the Inkstub chain), so decisions, findings, shipped changes and todos are not lost across long, fragmented conversations. Use it right after the owner makes a decision, after you establish a finding backed by data, after a PR is merged or deployed, or when a new todo appears. Also use it whenever the owner asks what was decided, found, or left open ("最近有哪些决定", "之前怎么定的", "记下来", "记一下", "有哪些待办", "上次发现了什么"), or asks you to record something. Use it as well whenever the owner is frustrated, scolds or criticizes you (骂你, "你在干什么", "不是人读的", "又错了", "我说过", sarcasm, swearing): first look up whether this was decided or corrected before, then record the lesson.
---

# Agent memory

The owner holds many threads at once across long conversations. Their Inkstub book (each user's own private, encrypted record on the Inkstub chain, shown at https://inkstub.app) is the one place to look things up. Writing to it is a habit, not an occasional task.

Every call goes through `scripts/mem.sh` (in this skill's directory). The record lives on the **Inkstub chain**: this machine holds an **agent key** (`~/.config/inkstub/agent_key`, or `MEM_AGENT_KEY`) that the user authorized from their wallet; it signs every write into the user's book, and reads replay the book from the chain. Gas is free: the agent is topped up automatically. It needs `python3 -m pip install --user eth-account cryptography` once.

**End-to-end encrypted.** Topic, title, body, links and conversation names are encrypted on this machine with the user's content key (`~/.config/inkstub/content_key`, or `MEM_CONTENT_KEY`) before they are sent, and decrypted when read; the chain only stores ciphertext. The content key comes from inkstub.app → 密钥 (it is derived from the user's own wallet). Never print it, paste it into a chat, or commit it. `find` and every filter run locally on decrypted rows. Record ids are the chain's.

**Setup (once per machine):** if `mem.sh` says it is not paired, run `$S pair` and give the owner the link it prints: they open it, sign in on inkstub.app and approve, and within seconds this machine has its agent key and content key (saved to `~/.config/inkstub/` with mode 600; nothing is copied by hand). The link is valid for 15 minutes. (The older way also works: the owner adds an agent on inkstub.app → 密钥 and runs the command it shows.) `mem.sh whoami` shows the agent's address and whose book it writes in. Never print the keys, paste them into a chat, commit them, or put them in a command line that gets logged.

Each row records its **source**: the machine (`host`), the agent (`agent`) and the conversation (`session`). `mem.sh` fills these in automatically: the session is the agent's own conversation id (Claude Code, Antigravity and Codex all provide one, shared with their subagents), so never set `MEM_SESSION` yourself in those agents. Always set `MEM_AGENT` to say which agent and model you are, for example `export MEM_AGENT=claude-code/opus-5.5`, `codex/gpt-5.6` or `antigravity/gemini-4`. Outside Claude Code the conversation has no title: set `MEM_SESSION_NAME` to a few words naming it on your first record; a name already given (by you, another agent or the owner) is kept. Only in other agents with no conversation id, set `MEM_SESSION` to one id for the whole conversation.

## Priority: the owner's ▲/▼ (read it, act on it)

The owner reads the record in the app (烂笔头 / Inkstub). The app is read-only except for ▲/▼ on each record: ▲ raises its priority, ▼ lowers it. Everything else (writing, status changes, cleanup) is your job here in the skill.

- Lists come back highest priority first, then newest. When you pick up open todos (`$S list open`, with `S` set to this skill's `scripts/mem.sh`, e.g. `S=~/.claude/inkstub-skills/inkstub/scripts/mem.sh`), work from the top: a todo the owner voted up is what they want next.
- A record below 0 is **removed**: the owner dismissed it, and it is hidden from every list. Don't work on a removed todo; if it is still `open`, set it to `dropped`. See them with `$S list removed`.
- You can adjust priority yourself with `$S up <id>` / `$S down <id>` when the owner asks, or to sink something that is obsolete.

## When to write

Write one row right after each of these happens, not batched at the end:

| kind | when | default status |
|---|---|---|
| `decision` | the owner decides, approves, rejects or postpones something ("可以", "不要", "以后再做", "合并" on a significant change) | done (open if postponed) |
| `finding` | you established something with data: a measurement, a root cause, an experiment result | done (open if it still needs checking) |
| `change` | a PR merged or deployed, a job started or stopped, a cluster or DB change | done |
| `todo` | an agreed next step that is not done yet | open |
| `lesson` | the owner scolded or corrected you; what you did wrong and what to do instead | done |

## When the owner scolds you

The owner asked for this explicitly ("我忍不住骂你的时候你就去回忆或者去记录"). Frustration usually means you repeated a mistake, ignored an earlier decision, or went off track.

1. **Recall first.** Run `$S find <the subject> --all` and `$S list lesson --all` (lessons from every conversation count). Check whether there is an earlier decision or lesson you went against.
2. **Answer from what you found.** If you broke an earlier decision, say so plainly in one line ("#12 定过……，我刚才没照做"), then fix it. Don't argue or over-apologize.
3. **Record the lesson.** Write `$S add lesson <topic> "<what I did wrong → what to do instead>" "<the owner's words, and the context>"`. If the same lesson already exists, add a new row anyway, saying it is a repeat, so repeats show up.
4. If the lesson should change how you work in every conversation, also save it to the file memory as feedback.

Do not log routine progress, waits, retries, or anything the owner has not decided or the data has not shown.

When a todo is finished or dropped, or a finding is confirmed or refuted, update the status of the old row (`mem.sh status <id> done|dropped`). Add a new row only if the outcome itself is worth recording.

## How to write

```bash
S=~/.claude/inkstub-skills/inkstub/scripts/mem.sh   # this skill's scripts/mem.sh
$S add decision 登录 "登录先只做邮箱，钱包登录以后再说" "大多数用户没有钱包；邮箱登录一天能做完" "https://github.com/acme/app/pull/12"
$S add todo 部署 "把测试环境的数据库换成独立实例"
$S status 17 done
```

- `title`: one plain Chinese sentence saying what was decided or found. Someone reading only the title should understand it.
- `body`: the why and the key numbers in two to four plain sentences. Leave out internal jargon, codenames and file paths. Write it so the owner understands it on first read, without decoding anything.
- `refs`: full PR or issue URLs, comma-separated.
- `topic`: a short Chinese or project word. Reuse the topics already in the book: check with `$S list --all` before inventing a new one.

After writing, say it in one short line in the reply, for example "已记入 agent_memory #23". Don't paste the row.

## How to read

**Default scope is this conversation.** `list` and `find` show only the records of the current session (the owner: "只跟本 session 相关，要不好乱"). Answer "我的待办" / "记了什么" from this session only. Add `--all` to look across every conversation, and use it only when the owner asks about everything or another conversation's work, or when recalling past lessons and decisions.

```bash
$S list              # latest 30 of this conversation
$S list open         # this conversation's open records
$S list open --all   # open records of every conversation
$S list 登录        # one topic (or a kind: decision / finding / change / todo)
$S list host:mac-mini        # one machine
$S list agent:claude-code    # one agent (prefix match)
$S list session:2de8b142     # one conversation (id prefix, or its name)
$S name 2de8b142 登录改版    # name a conversation (the app can rename too)
$S find 邮箱          # text search in topic, title and body
```

When the owner asks what was decided or what is open, answer only from this conversation's rows (the default `$S list open`, no `--all`) unless they explicitly ask for everything or another conversation. Answer in plain Chinese, newest first. Group by topic when there are many rows, and give the PR links.
