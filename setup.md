# 环境依赖

```bash
# macOS
brew install ffmpeg
pip3 install pyJianYingDraft   # 仅用其 pymediainfo 探测视频时长/分辨率，不生成草稿

# 可选兜底（没有剪映导出的 SRT 时才需要；首跑自动下载模型 ~1GB）
pip3 install funasr modelscope
```

Linux/Windows：装 ffmpeg 即可；导出脚本会自动改用 libx264（或 `--encoder` 指定）。

## 运行前须知

- **macOS + 素材在外置盘**：审核/筛选服务器必须从「终端」启动，IDE/App 托管进程读不了
  `/Volumes/*`（TCC 权限），会报 `Operation not permitted`。
- macOS 上 ffmpeg 走 VideoToolbox 硬件编码；部分 ffmpeg 构建**无 drawtext**，
  网格图无法烧时间戳（脚本靠网格位置算时间，不依赖 drawtext）。
- 手机竖拍素材常见为横向编码 + 旋转标记，ffmpeg 解码自动转正，导出即竖屏。

## 常用命令

```bash
# ── 流水线一：口播过程段变速 ──
python3 scripts/srt_to_speed_edl.py --srt X.srt --sources A.MOV B.MOV --out edit/X
# 预览代理(360p 足够)：
ffmpeg -i A.MOV -vf scale=-2:360 -c:v h264_videotoolbox -b:v 1200k -c:a aac -b:a 96k edit/proxy/A.mp4
python3 scripts/review_server.py --edl edit/X.edl.json --port 8765     # 浏览器开 :8765 审核
python3 scripts/export_speed_mp4.py --edl edit/X.edl.json --out edit/X_粗剪.mp4

# ── 流水线二：成品展示慢动作 ──
python3 scripts/make_contact_sheets.py --video VID.MP4 --out edit/showcase/v1
# (Claude 看网格图挑瞬间 → 写 edit/showcase.json；展示片代理用 480p)
python3 scripts/review_server.py --edl edit/showcase.json --ui showcase_ui.html --port 8766
python3 scripts/export_showcase.py --json edit/showcase.json --outdir edit/showcase/out

# ── 成片导出后清理 ──
python3 scripts/cleanup.py --dir <videos_dir> --level 1 --yes    # 中间半成品(可再生)
python3 scripts/cleanup.py --dir <videos_dir> --level 2          # 只列清单；真删需用户自加双开关
```

服务器后台运行：

```bash
nohup python3 scripts/review_server.py --edl <videos_dir>/edit/X.edl.json --port 8765 \
  > /tmp/review_server.log 2>&1 &
```
