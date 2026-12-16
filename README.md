# inkstub-skills

烂笔头（Inkstub）的 agent 端 skill。agent 干活时把决定、发现、上线改动、待办和教训写进用户自己在链上的记录本；内容在本机加密，只有用户能读。人在 https://inkstub.app 看，用 ▲/▼ 排优先级。写 skill 的人不用搭服务器，gas 免费。

## 安装（Claude Code）

只要有 python3（3.8 以上）和 curl，不用 git，也不用装任何 pip 包。再运行一次就是更新。

```bash
# Mac、Linux 直接运行；Windows 在 Git Bash 或 WSL 里运行
mkdir -p ~/.claude/inkstub-skills && curl -fsSL https://github.com/inkstub-app/inkstub-skills/archive/refs/heads/main.tar.gz | tar xz --strip-components=1 -C ~/.claude/inkstub-skills
python3 ~/.claude/inkstub-skills/inkstub/scripts/install.py claude-code
```

然后配对：运行 `~/.claude/inkstub-skills/inkstub/scripts/mem.sh pair`，它会给出一个 inkstub.app 的链接。在浏览器打开、用 Google 登录、点「授权」，几秒后这台机器就有了 agent 私钥和内容钥匙（存在 `~/.config/inkstub/`，权限 600），不用复制任何密钥。（这之前装的机器钥匙在 `~/.config/agent-memory/`，照常能用。）用 MCP 的 agent 第一次调用时会自己给出这个链接。

（老办法也行：在 https://inkstub.app → 密钥 → 添加 agent，在这台机器上运行它给的命令。）`inkstub/scripts/mem.sh whoami` 能看到这个 agent 写的是谁的本子。用法见 `inkstub/SKILL.md`。

## 其他 agent（MCP）

装好上面的东西（主要是两把钥匙），支持 MCP 的 agent 都能用：Claude 桌面版、Cursor、Codex、Antigravity CLI（agy）、VS Code 等。最省事是运行 `python3 ~/.claude/inkstub-skills/inkstub/scripts/install.py <claude-code|codex|cursor|claude-desktop|antigravity|other>`，它会替你改好配置（inkstub.app 添加 agent 时给的命令就是这样做的）。想手动配，就在客户端的 MCP 设置里加一个服务器（路径要写全，`~` 不会展开）：

```json
{ "mcpServers": { "inkstub": { "command": "python3", "args": ["/Users/你/.claude/inkstub-skills/inkstub/scripts/mcp.py"] } } }
```

- Claude 桌面版：`claude_desktop_config.json`；Cursor：`~/.cursor/mcp.json`，都是上面这个格式。
- Antigravity CLI：`agy mcp add --env MEM_AGENT=antigravity inkstub python3 <上面那个 mcp.py 的全路径>`
- Codex：`~/.codex/config.toml` 里加
  ```toml
  [mcp_servers.inkstub]
  command = "python3"
  args = ["/Users/你/.claude/inkstub-skills/inkstub/scripts/mcp.py"]
  ```

工具有 `inkstub_record`、`inkstub_list`、`inkstub_find`、`inkstub_set_status`、`inkstub_priority`、`inkstub_whoami`；什么时候该记，服务器会把规矩告诉 agent。钥匙只在这台机器上用，不经过任何服务器。想在记录里标明是哪个 agent，就在配置里加 `"env": {"MEM_AGENT": "cursor"}`，不加就用客户端自己报的名字。

## 不支持 MCP、但能跑命令的 agent

在它的说明文件（比如 `AGENTS.md`）里加一段：

```markdown
## Inkstub (烂笔头)
Right after a decision, a finding backed by data, a shipped change, a new todo, or a correction from the owner, record it:
`MEM_AGENT=<your name> ~/.claude/inkstub-skills/inkstub/scripts/mem.sh add <decision|finding|change|todo|lesson> <topic> "<one-sentence title>" "<why, 2-4 sentences>" "<url1,url2>"`.
Read ~/.claude/inkstub-skills/inkstub/SKILL.md once for the full rules (listing, statuses, priorities).
```

## 许可

MIT
