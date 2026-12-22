# xqc-skills

三个 agent skill，灵感来自 xQc 2026 年 12 月直播里口述的想法。这是根据公开切片的文字总结重新写的，不是他的原版，也与他无关。

| Skill | 怎么叫它 | 做什么 |
|---|---|---|
| [sweatshop](skills/sweatshop/SKILL.md) | `open sweatshop` | 把并行的 agent 显示成一间办公室，点工位看进度 |
| [yoink](skills/yoink/SKILL.md) | `yoink this` + 参考 | 照参考做，每轮由新 agent 挑差异，改到挑不出 |
| [hypercook](skills/hypercook/SKILL.md) | `hypercook this` + 参考 | 先对齐参考，再增强画面 |

直播里没有说明 hypercook 用到的 "enhance" 具体做什么，这里的增强部分是自行设计的。

## 安装

把 `skills/` 里的三个文件夹复制到 skill 目录：

```bash
# Claude Code
mkdir -p ~/.claude/skills && cp -R skills/* ~/.claude/skills/

# Codex
mkdir -p ~/.agents/skills && cp -R skills/* ~/.agents/skills/
```

需要 Python 3。yoink 的比图脚本另需 `pip install pillow numpy`。

## 注意

- yoink 和 hypercook 会反复派出新 agent，比较耗 token。默认最多 5 轮，可以在指令里改。
- sweatshop 的面板只在本机打开，数据存在项目的 `.sweatshop/` 里。
- 照别人的作品做时，学技法，不搬角色、商标和素材。

## 测试

```bash
python3 -m unittest discover -s tests
```
