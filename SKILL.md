---
name: beauty-rough-cut
description: 口播/美妆视频粗剪 + 成品展示慢动作。用剪映导出的 SRT 定位无讲解的操作过程段(上妆/晕染/手工步骤等)自动 5x/10x 变速；本地网页界面预览/改倍速/删段/微调，确认后 ffmpeg 导出粗剪 mp4 供剪映精剪。第二条流水线从成品展示片里挑抬眼/睁眼/微笑等瞬间做 0.3-0.5x 慢动作。当用户要粗剪口播视频、给过程段加速、审核变速方案、或挑慢动作镜头时使用。
---

# 口播视频粗剪（过程段变速 + 成品展示慢动作）

适用于「口播讲解 + 无声操作过程」结构的视频（美妆、手工、烹饪、绘画等）。
核心理念：**决策由 Claude 出，审核由用户在本地网页上做，执行用 ffmpeg 出 mp4**。

## 硬约束与前提（务必遵守）

1. **不要尝试生成剪映草稿**。剪映 6+ 的草稿文件加密；实测剪映专业版 11.0 (macOS) 会把
   pyJianYingDraft 生成的明文草稿判为「0.0B 已损坏」。解密工具 jy-draftc 仅 Windows。
   → 所有产出一律是 **mp4**（用户导入剪映当素材继续精剪）。EDL 是干净的中间层，
   未来若有可用的草稿加密方案，只需替换最后一步输出。
2. **口癖删除、字幕生成让用户在剪映里做**（剪映原生功能好用；过程段是静音段，
   与口癖位置不重叠，两边互不干扰）。
3. **macOS 上素材若在外置盘，审核服务器必须从终端启动**——IDE/App 托管的进程受 TCC
   限制读不了 `/Volumes/*`，报 `Operation not permitted`。
4. **任何剪辑决策先给用户可视化审核，不要直接导出成品**。用户有时只要一张
   「几秒到几秒」的清单自己去剪——先问清交付形式。

## 流水线一：口播过程段自动变速

**输入**：原视频（可多条，按拼接顺序）+ 用户从剪映导出的**拼接 SRT**
（多条视频按序进剪映识别字幕后导出，SRT 时间轴 = 各视频时长的拼接）。
无 SRT 时用 `transcribe_funasr.py` 本地转录兜底（标注：未充分验证）。

**步骤**：
1. `srt_to_speed_edl.py --srt X.srt --sources A.MOV B.MOV --out edit/X`
   产出 `X.edl.json` + 人读的 `X.review.md`（编号与审核网页行号一致）。
2. 给每条源片做 **360p 代理**（浏览器 10x 预览流畅的关键，4K 原片解码跟不上 10x；
   代理只服务预览，导出仍用原片。粗剪只需大致感觉，分辨率宁低勿高省空间）：
   `ffmpeg -i SRC.MOV -vf scale=-2:360 -c:v h264_videotoolbox -b:v 1200k -c:a aac -b:a 96k edit/proxy/<stem>.mp4`
   （非 macOS 用 `-c:v libx264 -crf 28`）
3. `review_server.py --edl edit/X.edl.json --port 8765` → 浏览器 http://localhost:8765 审核。
4. 用户确认后 `export_speed_mp4.py --edl edit/X.edl.json --out edit/X_粗剪.mp4`
   （编码器自动选：macOS 走 videotoolbox 硬编码，其余 libx264；`--encoder` 可覆盖）。

**粗剪标准（过程段检测）**：字幕相邻 cue 之间的空档 = 没讲解 = 过程段。
- 空档 ≥ `--min-speedup`(默认 4s) 才加速；4–15s → 5x，>15s → 10x（`--tier10` 可调）。
- 边界内缩 0.15s(`--pad`) 保护语音；讲解段一律 1x 原样保留。
- 段按视频文件边界自动拆分，段内时间是「源文件本地时间」。
- 变速段导出时**静音**（高倍速原声无意义，用户在剪映铺音乐）。

**审核界面（review_ui.html）**：时间轴(绿1x/橙5x/红10x/灰删除) + 逐段表格(前后字幕上下文) +
真实倍速静音预览。可**改倍速**(点徽标下拉，含"删除"选项)、**整段删除/恢复**(快捷键 X，
删除段从输出剔除、导出跳过)、**边界微调**(±0.1/±1s，联动相邻段)。改动自动保存回 EDL(留 .bak)。
EDL 段里 `"cut": true` = 删除段。

**启发式（审核时提醒用户）**：镜头前**翻找东西**的超长静默段（如 >25s 的 10x 段）往往
删除比加速更好看——10x 的翻找画面显乱。检测无法区分「操作 vs 翻找」，靠人扫一眼。

## 流水线二：成品展示慢动作（抬眼/睁眼/微笑）

**输入**：单独拍的成品展示片（独立文件）。

**步骤**：
1. `make_contact_sheets.py --video VID.MP4 --out edit/showcase/v1`（1fps 网格图；
   若 ffmpeg 无 drawtext 则无时间戳，靠网格算：`time = (row*cols+col)/fps`，0 起）。
   **Claude 用视觉逐格判读**，挑抬眼/睁眼/微笑/抚发/特写等瞬间。
2. Claude 把候选写成 `edit/showcase.json`（schema：`sources[]` + `candidates[{id,src_index,
   start_us,end_us,label,note,keep,slow}]`），窗口留宽 ~1s 便于用户微调。
3. 给展示片做 **480p 代理**（挑表情要比粗剪稍清楚，`scale=-2:480 -b:v 1800k`）。
4. `review_server.py --edl edit/showcase.json --ui showcase_ui.html --port 8766` → 筛选器。
   候选列表(缩略图`/thumb`路由+说明) + **循环慢放预览**(0.3/0.4/0.5x) + K=选用/取消 +
   in/out 微调，自动保存。用户筛出 3–6 个。
5. **交付二选一（问用户）**：
   - `export_showcase.py --json edit/showcase.json --outdir edit/showcase/out`：
     keep 的候选各渲成一个慢放片段(静音、编号)。`--interpolate` 光流补帧(慢、可能糊)；
     `--original` 导原速裁剪片段，让用户在剪映自己慢放+卡点。
   - **只给清单**：「哪条片、几秒到几秒、什么动作、建议倍速」的表格，用户自己剪。
6. 片段放剪映片头/片尾、开**智能补帧**、按 BGM 手动卡点（卡点音乐由用户提供）。
   独立片段/清单交付，**不并入正片**（避免正片再剪辑 ripple 后卡点位移）。

未做：librosa 自动节拍对齐。若要自动，加 `beat_track` 输出节拍时间点辅助。

## 清理（两级，用户成片导出后）

`cleanup.py --dir <videos_dir> --level N`，默认 dry run（只列清单+大小），`--yes` 才删。

- **Level 1 · 中间半成品（可再生，用户开口后可代跑）**：`edit/export_segs*`、`edit/proxy`、
  `edit/showcase/thumbs` + 网格图。决不碰 *.json/*.md/*.srt（决策档案，永远保留）。
- **Level 2 · 源头文件（不可再生，绝不代跑）**：EDL sources[] 指向的原片 + `edit/*_粗剪.mp4`。
  需要 `--yes --i-understand-originals-are-gone-forever` 双开关，**把命令给用户自己执行**。

## 复用要点

`review_server.py` 通用：`--edl` 指 EDL 或 showcase.json，`--ui` 选 HTML，
`/video/<i>` 带 Range(优先用 `edit/proxy/<stem>.mp4` 代理)，`/thumb/<i>/<sec>` 现生成缩略图，
`/api/save` 自动保存。服务器只绑 127.0.0.1。所有会话产物放素材旁 `edit/`，不写进 skill 目录。

## 已知坑

- 剪映 6+/11 明文草稿 = 已损坏（硬约束 1）。
- macOS 外置盘 + 托管进程 = `Operation not permitted`（硬约束 3）。
- 浏览器对 4K 原片 10x 播放解码跟不上（实测仅 ~3.6x）→ 必须走低清代理。
- 网页里 select 的 onchange 中重渲染 DOM 会触发 onblur 重入 → 异常且静默丢保存
  （review_ui.html 已修：change 时先解绑 onblur）。
- 部分 ffmpeg 构建无 drawtext → 网格图无法烧时间戳，靠格子位置算时间。
- 手机竖拍常见为横向编码+旋转标记，ffmpeg 解码自动转正，导出即竖屏。
- 浏览器自动播放策略：页面刷新后首次播放必须来自用户点击。

## 文件

```
scripts/
  srt_to_speed_edl.py     SRT → 变速EDL + review.md（过程段检测）
  review_server.py        通用审核服务器（--edl/--ui/proxy/thumb/save，仅本机）
  review_ui.html          流水线一审核界面（变速/删段/微调）
  export_speed_mp4.py     变速EDL → 粗剪mp4（逐段提取→concat，可断点续跑，跨平台编码器）
  make_contact_sheets.py  抽帧网格图（流水线二找瞬间）
  showcase_ui.html        流水线二筛选界面（循环慢放预览/选用/微调）
  export_showcase.py      keep的候选 → 慢放片段（可选，用户也可只要清单）
  transcribe_funasr.py    兜底：无SRT时本地FunASR转SRT（未充分验证）
  cleanup.py              两级清理（L1中间产物可代跑 / L2源片仅用户自删）
setup.md                  依赖安装 + 常用命令
```
