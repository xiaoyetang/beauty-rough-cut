# beauty-rough-cut

**口播视频粗剪的 Claude Code skill**：用剪映导出的 SRT 自动找到「没讲解的操作过程段」
（上妆、晕染、手工步骤……），一键 5x/10x 变速；本地网页审核每一个决策；ffmpeg 导出
粗剪 mp4 回剪映精剪。另附一条「成品展示慢动作」流水线（挑抬眼/睁眼/微笑瞬间做 0.3–0.5x）。

> A Claude Code skill for rough-cutting talking-head videos (beauty tutorials, crafts,
> cooking...): detects silent "process" spans from a JianYing-exported SRT, speeds them
> 5x/10x, lets you review every decision in a local web UI, then renders an mp4 via
> ffmpeg for final editing back in JianYing/CapCut.

## 为什么是 mp4 而不是剪映草稿？

本项目最重要的实测结论：**剪映 6+ 草稿加密，剪映专业版 11.0 (macOS) 会把
pyJianYingDraft 生成的明文草稿直接判为「0.0B 草稿已损坏」**。草稿注入这条路在新版
Mac 剪映上是死的（解密工具 jy-draftc 仅 Windows）。所以本 skill 的工作流是：

> **AI 出决策 → 人在网页上审核 → ffmpeg 出 mp4 → mp4 进剪映当素材。**

剪辑决策存放在干净的 EDL(JSON) 中间层里；哪天草稿加密被解决了，换掉最后一步就行。

## 工作流

```
你拍的原片 ──┐
             ├─→ srt_to_speed_edl.py ─→ EDL + review.md
剪映识别字幕 ─┘         │
导出的 SRT              ▼
              review_server.py :8765  ←── 你在浏览器里审核：
              （真实倍速静音预览）        改倍速 / 删段(X) / 微调边界，自动保存
                        │
                        ▼ 确认后
              export_speed_mp4.py ─→ X_粗剪.mp4 ─→ 拖进剪映删口癖、做字幕、出成片
```

- **检测标准**：字幕空档 ≥4s 即过程段；4–15s → 5x，>15s → 10x（全部可调参）。
- **变速段自动静音**（后期铺 BGM），讲解段人声原样保留、剪切点带 30ms 防爆音淡化。
- 预览用低清代理（360p），导出用原片原分辨率，互不影响。
- 口癖删除和字幕**留在剪映做**——剪映原生功能已经很好，skill 不重复造轮子。

## 安装 / 使用

见 [setup.md](setup.md)（依赖只有 ffmpeg + 两个 pip 包，全流程本地运行、零 API、
服务器只绑 127.0.0.1）。作为 Claude Code skill 使用时，把本目录放到
`~/.claude/skills/beauty-rough-cut/`，对 Claude 说"跑粗剪"并给它原片 + SRT 即可，
[SKILL.md](SKILL.md) 会引导它完成全流程。

<!-- 可以在这里放一张审核界面截图（注意打码/替换含人脸的画面） -->

## 致谢

架构理念（transcript 驱动的 EDL 中间层、先审核后执行、`edit/` 会话目录约定）
参考了开源项目 video-use 的设计思想；本仓库代码为独立实现。

## License

MIT
