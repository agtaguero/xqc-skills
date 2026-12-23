---
name: sweatshop
description: 把正在并行干活的子 agent 显示成一间网页办公室，每个 agent 一个工位，点开能看进度、历史和截图。用户说 "open sweatshop"、"sweatshop"、"打开血汗工厂"、"看看大家在干什么"，或想用面板监控多个 agent / swarm 的进度时使用。Live cubicle dashboard for swarmed agents.
---

# Sweatshop

让用户一眼看到每个 agent 在干什么。面板的价值全在于真实：它只显示 agent 实际汇报过的内容，所以宁可空着，也不要编进度。

脚本是本 skill 目录下的 `scripts/sweatshop.py`，只用 Python 3 标准库。下文用 `$S` 代表它的绝对路径。数据写在项目根目录的 `.sweatshop/`，所有命令都要在项目根目录运行，或者用 `--dir` 指定同一个绝对路径。

## 打开办公室

1. 在后台启动服务，把打印出的地址给用户：

   ```bash
   python3 "$S" serve --port 8765
   ```

   它只监听本机。端口被占用时会自动换下一个，以打印的地址为准。
2. 没装下面的钩子时，给每个已经在跑或即将派出的 agent 登记一个工位：

   ```bash
   python3 "$S" report car-designer --name "汽车设计" --task "做三辆可驾驶的车" --status working --note "开始看参考图"
   ```

   第一个参数是工位 ID，之后每次汇报都用同一个。
3. `.sweatshop/` 不该进版本库。项目用 git 时，提醒用户把它加进 `.gitignore`。

用户只是要看面板时，不要为了填满工位去派新的 agent。

## 自动登记（推荐）

agent 常常忘了汇报。装上钩子后，子 agent 一开始就自动占工位，并收到自己的工位 ID 和汇报方法；结束时自动登记。

1. 运行 `python3 "$S" hooks-config`，它只打印配置，不改任何文件。
2. 告诉用户这会改动项目设置，得到同意后再把配置合并进去，保留已有的钩子：
   - Claude Code：`.claude/settings.local.json`
   - Codex：`.codex/hooks.json`。新钩子要用户在 `/hooks` 里信任后才会运行
3. 派一个子 agent，确认工位自己出现了。没出现就新开会话再试，仍不行就用下面的手动方式。

有钩子时，不要再手动给同一个 agent 登记，否则它会占两个工位。用户不想用了，就把加进去的这两段删掉。

自动登记的"做完了"只表示 agent 停下了，不代表结果是对的。agent 自己报过的"卡住"或"失败"会保留。

## 手动汇报

没装钩子时用这种方式。派 agent 时，把下面这段放进它的任务说明，并填好绝对路径和 ID：

> 开始、完成一个步骤、卡住、结束时各汇报一次：
> `python3 <脚本绝对路径> --dir <项目绝对路径>/.sweatshop report <ID> --status working --done 2 --total 5 --note "刚做完什么，下一步做什么"`
> 有画面可看时加 `--snapshot <图片路径>`。

- `--status` 可选 `working`、`blocked`、`done`、`failed`，不传就沿用上一次的。
- 只有步骤数得清时才传 `--done` 和 `--total`。面板不会把"感觉做了一半"画成 50%。
- 已经在跑、又收不到新消息的 agent 没法自己汇报。由你根据它返回的真实结果代为登记，并在备注里写明"由主 agent 代记"。

## 看状态与收工

```bash
python3 "$S" status          # 文字版，适合在对话里汇报
python3 "$S" clear --yes     # 清空所有记录，用户要求时才执行
```

- 工位超过 5 分钟没有新汇报会显示"没动静"。这只说明没收到消息，不等于 agent 挂了，先查再下结论。
- agent 结束后，核对它的产出再记为 `done`；失败就记 `failed` 并写明原因。
- 用户看完后，停掉你启动的那个服务进程。
