# xqc-skills

四个 agent skill，灵感来自 xQc 2026 年 12 月直播里口述的想法。这是根据公开切片的文字总结重新写的，不是他的原版，也与他无关。

| Skill | 怎么叫它 | 做什么 |
|---|---|---|
| [sweatshop](skills/sweatshop/SKILL.md) | `open sweatshop` | 把并行的 agent 显示成一间办公室，点工位看进度。可装钩子自动登记 |
| [yoink](skills/yoink/SKILL.md) | `yoink this` + 参考 | 照参考做，每轮由新 agent 挑差异，改到挑不出 |
| [hypercook](skills/hypercook/SKILL.md) | `hypercook this` + 参考 | 先对齐参考，再增强画面 |
| [observe](skills/observe/SKILL.md) | `observe` + 视频链接 | 下载视频，截关键帧、读字幕，说清哪一秒发生了什么 |

直播里没有说明 hypercook 用到的 "enhance" 具体做什么，这里的增强部分是自行设计的。

## 安装

把 `skills/` 里的四个文件夹复制到 skill 目录：

```bash
# Claude Code
mkdir -p ~/.claude/skills && cp -R skills/* ~/.claude/skills/

# Codex
mkdir -p ~/.agents/skills && cp -R skills/* ~/.agents/skills/
```

需要 Python 3。按用到的 skill 另装：

- yoink：`pip install pillow numpy`
- observe：`pip install pillow yt-dlp`，以及 [ffmpeg](https://ffmpeg.org/download.html)

## 注意

- yoink 和 hypercook 会反复派出新 agent，比较耗 token。默认最多 5 轮，可以在指令里改。
- sweatshop 的面板只在本机打开，数据存在项目的 `.sweatshop/` 里。
- 照别人的作品做时，学技法，不搬角色、商标和素材。

## 实测情况

2026-12-23 在 Linux 云端测试，样本很小，仅供参考：

- **yoink 的独立审查**：在一张界面图里埋了 6 处错误，新 agent 全部找到；给它一张没有可见差异的图，它也没有硬凑。
- **yoink 的还原**：两张简单静态图，用和不用 skill 的结果都几乎逐像素一致。所以简单静态图不必专门用它，复杂画面、动效和 3D 是否有提升还没测。
- **sweatshop 的钩子**：用文档里的事件格式模拟测试过，没有在登录的 Claude Code 或 Codex 里实跑。
- **observe**：本地视频测过，链接下载没有实测。
- **hypercook**：没有在 Blender 或 Unreal 里实测。

## 测试

需要 Pillow、numpy 和 ffmpeg：

```bash
python3 -m unittest discover -s tests
```
