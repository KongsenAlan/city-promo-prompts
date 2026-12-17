# 城市文旅快剪 · city-promo-prompts

一只小面的碗沿，接得上夔门的山脊，也接得上江北机场的出租车弯道。用 **51 个镜头、19.66 秒**，看看同一道弧线如何串起重庆。

[观看或下载《重庆的弧度》](references/重庆的弧度.mp4?raw=true) · [浏览 51 镜抽帧](references/成片抽帧.jpg) · [逐镜看构图与换城思路](references/51镜分镜说明.md)

这是 Kongsen 在制作《重庆的弧度》时整理的 Codex Skill。它把选材、实景核对、构图与剪辑拆到每一个镜头。换一座城市，可以沿用原片的切点和静态双语标题，用当地的地貌、器物和生活场景重新设计画面。

## 先试一座城市

将整个仓库放进 Codex 的技能目录。已安装同名技能时，先保留自己的版本，避免覆盖本地改动。

```sh
git clone https://github.com/KongsenAlan/city-promo-prompts.git "${CODEX_HOME:-$HOME/.codex}/skills/city-promo-prompts"
```

打开新对话，输入你想做的城市和交付范围。

> 用 $city-promo-prompts 做一版成都。先给我三张试镜，让茶碗的碗沿、锦江的河湾和街角的竹椅靠背接上同一道弧线。先看构图，暂不做动效。

> 用 $city-promo-prompts 修改当前工程的 18 号镜头。只让索道车厢沿缆线慢慢移动，保持标题、背景和切点不变。导出带前后镜头的预览。

## 选择工作方式

| 想完成的事 | 从这里开始 |
| --- | --- |
| 构思分镜和提示词 | [创作手册](references/文旅宣传片创作手册.md) · [城市选材](references/城市选材与改编方法.md) |
| 调整画面与局部动画 | [实景参考与动效经验](references/AI生图与动效经验.md) |
| 生成工程、试镜和导出 | [工程操作](references/工程操作.md) · [时间轴](references/时间轴.json) |

只做策划可以直接阅读文档。制作视频需要 Python 3.10 以上版本、[Python 依赖](requirements.txt)、支持 libx264 的 FFmpeg 和 ffprobe。字体路径可在工程里调整。新城市的画面需另行搜集或生成，脚本负责分镜计时、图层合成、字幕、导出与校验。

## 许可与署名

**Kongsen** · 项目代码和原创文档使用 [MIT 许可证](LICENSE)。参考片、抽帧和配乐等媒体的授权范围、摄影署名与修改记录见 [MEDIA.md](MEDIA.md)。发布新片前，请确认所用素材和音乐的使用权限。
