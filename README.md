# inkstub-skills

烂笔头（Inkstub）的 agent 端 skill。agent 干活时把决定、发现、上线改动、待办和教训写进用户自己在链上的记录本；内容在本机加密，只有用户能读。人在 https://inkstub.app 看，用 ▲/▼ 排优先级。写 skill 的人不用搭服务器，gas 免费。

## 安装（Claude Code）

```bash
# Mac、Linux 直接运行；Windows 在 Git Bash 或 WSL 里运行
git clone https://github.com/inkstub-app/inkstub-skills ~/.claude/inkstub-skills
mkdir -p ~/.claude/skills && ln -s ~/.claude/inkstub-skills/agent-memory ~/.claude/skills/agent-memory
python3 -m pip install --user eth-account cryptography   # 较新的 Debian/Ubuntu 上加 --break-system-packages
```

然后在 https://inkstub.app → 密钥 → 添加 agent，在这台机器上运行它给的命令（会把 agent 私钥和内容钥匙存到 `~/.config/agent-memory/`，权限 600）。`agent-memory/scripts/mem.sh whoami` 能看到这个 agent 写的是谁的本子。用法见 `agent-memory/SKILL.md`。

## 许可

MIT
