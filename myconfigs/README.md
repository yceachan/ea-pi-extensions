# Agent 配置同步

每天新加坡时间 00:00，用户级 systemd timer 执行主工作区的 `sync-extensions.py`，将以下本机配置同步到 `config-sync` 专用 worktree 的 `myconfigs/`。有变化时通过仓库 `./gcm` 创建 `chore(root): sync agent configs` 提交并推送 `origin/config-sync`。主工作区保持原分支与改动；需要将配置纳入主线时，审阅并合并 `config-sync`。机器关机错过定时任务时，下次用户服务启动补跑一次。

| 来源 | 仓库副本 | 同步方式 |
| --- | --- | --- |
| `pi list` 用户扩展 | `extension_setup.sh` | npm 来源保留版本，mono 本地包使用 `package.json` 的 `name`；安装命令排序去重 |
| `~/.codex/AGENTS.md` | `AGENTS.md` | 全局系统提示词原文；当前 Pi 的全局 `AGENTS.md` 也链接到该来源 |
| `~/.agents/skills/` | `skills/` | 完整复制技能内容，展开符号链接，并同步删除已经移除的技能 |

在已安装 Pi 的机器执行安装清单：

```bash
bash myconfigs/extension_setup.sh
```

恢复全局系统提示词和通用技能时，将 `myconfigs/AGENTS.md` 复制到 `~/.codex/AGENTS.md`，将 `myconfigs/skills/` 中的技能复制到 `~/.agents/skills/`。本任务的同步方向为本机配置到仓库。

服务使用主工作区 `~/work/pi-agent-harness/mono` 中的脚本，以及专用 worktree `~/worktrees/mono/pi/config-sync`。首次部署时，在主仓库根目录创建分支与 worktree：

```bash
git fetch origin
# 远端尚无 config-sync 时，从已发布的主线创建并设置 upstream。
git worktree add -b config-sync ~/worktrees/mono/pi/config-sync origin/main
git -C ~/worktrees/mono/pi/config-sync push -u origin config-sync
```

若远端已有该分支，改用 `git worktree add --track -b config-sync ~/worktrees/mono/pi/config-sync origin/config-sync`；若本地分支已存在，使用 `git worktree add ~/worktrees/mono/pi/config-sync config-sync`。同步任务要求 upstream 为 `origin/config-sync`。

安装或更新服务（服务 PATH 包含 Pi 安装器使用的 `~/.pi/agent/bin`）：

```bash
install -Dm644 myconfigs/systemd/pi-extension-sync.service ~/.config/systemd/user/pi-extension-sync.service
install -Dm644 myconfigs/systemd/pi-extension-sync.timer ~/.config/systemd/user/pi-extension-sync.timer
systemctl --user daemon-reload
systemctl --user enable --now pi-extension-sync.timer
```

预览、立即同步与查看日志：

```bash
python3 myconfigs/sync-extensions.py --repo ~/worktrees/mono/pi/config-sync --print
systemctl --user start pi-extension-sync.service
journalctl --user -u pi-extension-sync.service -n 50 --no-pager
systemctl --user list-timers pi-extension-sync.timer
```

同步只暂存上表中的副本。专用 worktree 处于 `config-sync`、upstream 为 `origin/config-sync` 且暂存区为空时执行；已有其他待推送提交、远端与本地分叉、合并冲突、包来源无法转换、提示词或技能来源缺失时，服务报错并保留现场，处理后可手动启动服务重试。推送失败会保留自动提交，下一次任务重试推送。
