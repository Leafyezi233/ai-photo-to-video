---
name: gpt-frame-swap
description: "把视频片段里的人物换成指定角色或真人（GPT 逐帧重绘，非换脸模型）。流水线：切帧→2x2 拼格打包→GPT 回包→质检→切回拼帧→编码成片＋对比＋抽样核验。Use when 用户要求换人/角色替换/把 A 换成 B，或提到 换人包、回包、grids_map、切格、逐帧重绘、拼回成片、满帧。不适用于：实时换脸、只用 LLM 改文本、普通 ffmpeg 剪辑。"
whenToUse: "用户要把视频里的人物换成另一个人物（换人、角色替换、GPT 逐帧重绘、把 A 换成 B），或提到 换人包、回包、grids_map、切格、逐帧重绘、拼回成片、满帧。"
when_to_use: "用户要把视频里的人物换成另一个人物（换人、角色替换、GPT 逐帧重绘、把 A 换成 B），或提到 换人包、回包、grids_map、切格、逐帧重绘、拼回成片、满帧。"
metadata:
  short-description: 视频人物替换（GPT 逐帧重绘）流水线
  requires: "ffmpeg 6+, ffprobe, Python 3.10+ (numpy, Pillow)；工作目录必须纯 ASCII"
---

# GPT 逐帧换人流水线

不是"修修补补"，而是**把片段所有帧交给 GPT 重画**：切帧 → 拼成多格大图 → GPT 逐格重绘 →
切回帧 → 拼回成片。脚本负责确定性步骤；**什么时候切、切多少、怎么填坑由你判断**。

## Quick start

```bash
# 1) 打包（工作目录必须纯 ASCII，中文路径会让 ffmpeg 报 Illegal byte sequence）
python scripts/pack_grids.py --src <原片.mp4> --start 69 --end 88 --out "C:\work\swap" \
    --cell 1280x720 --pairs "红衣白发少女|s1mple|refA.png;持枪男|NiKo|refB.png" \
    --refs "<refA.png>,<refB.png>"
# 2) 用户把 C:\work\swap\swap_pack_*.zip 发给 GPT，拿回 zip
# 3) 质检（不质检不要拼）
python scripts/qc_result.py --pack "C:\work\swap\pack" --result <回包.zip> \
    --outdir "C:\work\qc_out" --seqf "C:\work\swap\seqF"
# 4) 拼回 + 编码 + 对比 + 抽样（一条命令出全套交付物）
python scripts/assemble.py --pack "C:\work\swap\pack" --result "C:\work\qc_out" \
    --outdir "C:\work\asm" --seqf "C:\work\swap\seqF" --fill nearest \
    --encode out.mp4 --audio-src <原片.mp4> --audio-start 69 --audio-end 88 \
    --src <原片.mp4> --seg-start 69 --seg-end 88 --compare cmp.mp4 --samples 8 --montage verify.jpg
```

脚本可直接执行（不必读源码）；改脚本或排查时再读。逐步参数详解：`references/workflow.md`。

## 决策表（动手前先选路线）

| 情况 | 路线 |
|---|---|
| 动画一拍三（约 2/3 帧重复） | 先去重再打包（脚本暂不含去重，见 workflow.md 的 diff>=1.5 法则），否则张数爆炸 |
| 用户明说"满帧" | 全帧都切，宁多勿漏；帧数=(止-起)×fps |
| 帧数极多、预算紧 | 3x3 拼图（--cols 3 --rows 3，每格 640x424）或隔帧取样 --start/--end 分段 |
| 源片 1920x1080、要清晰 | --cell 1280x720（2x2=2560x1440）；GPT 回图必须同尺寸，任务说明里写死 |
| 用户给的是真人照片 | 参考图进 参考图/，--pairs 里写外貌特征描述，说明写死"只换人、场景不动、去水印" |
| 要"更流畅" | **不要插帧**（光流 warp 有果冻效应，已实测否决）→ 改满帧重切 |

## Workflow（按顺序）

1. **判读源片**：ffprobe 帧率/分辨率/时长；抽帧确认人物出现区间与镜头切点。人物区间不明的
   画面不要替用户决定——切进包里让 GPT 逐格自己判断。
2. **打包**（Quick start 第 1 步）。检查 stdout JSON：grids 数 × 每格帧数 ≈ 帧总数；
   打开 `_all_grids_preview.jpg` 抽查几格内容正确再交用户。
3. **回包质检**（第 3 步）。读 qc.json：缺格→让用户补；尺寸错→说明要求重出；
   整张未动/未换单格→先判断是不是本来就无人或极特写（那不用管），真漏换的用旧版回包
   同帧兜底（配方见 workflow.md"未换格兜底"）。
4. **拼回成片**（第 4 步）。`--fill nearest` 让无格帧沿用时间最近有格帧；段外帧用 `--rest-from` 接上。
5. **核验**：ffprobe 帧/时长对账；看 `--montage` 抽样图确认人物正确、边界无闪原角色。
6. **交付三件套**：成片 mp4（带原音轨）＋左右并排对比片＋带时间标签的抽样拼图。按"Report format"汇报。

## 任务说明（pack 自动生成，但要会改）

默认模板已踩平历史坑。**禁止写**："空镜照样重绘"、"不要凭空加人"、在 grids_map.json 加 who 标注——
用户要的正是"我判断不出有没有人的画面交给 GPT 逐格判断"。**必须写**：动作/姿态/镜头/背景/光线与
原帧一致、只换人、去水印台标字幕、格序与尺寸与输入完全一致、格间风格统一。自定义用 `--task-file`（UTF-8 源，脚本落盘为 GBK）。

## Gotchas

| 症状 | 处理 |
|---|---|
| ffmpeg `Illegal byte sequence` | 路径含中文 → 全搬 ASCII 目录（脚本已自动拷贝 src） |
| cv2.imread 中文路径失败 | np.fromfile + cv2.imdecode；写回 imencode + tofile |
| 任务说明乱码 | 必须 GBK 写盘（脚本已做） |
| 回包尺寸不对 | 每格 = 原片帧 ÷ 格数；要每格 1280x720 就得让 GPT 出 2560x1440 整图 |
| 抽帧数 ≠ (止-起)×fps | -ss/-to 是绝对时间；先核对，差 1-2 帧属正常 |
| 拼回后某段闪回原角色 | 查 qc.json 未换格；未兜底就闪。用 `--fill nearest` + 旧帧兜底 |
| 成片比音轨长/短 1-2 帧 | `-shortest` 截尾，已知行为，核验时别当 bug |
| 抽样标签中文变方框 | arial.ttf 无中文字形，标签只用 ASCII |
| 旧清单缺 cols/rows/cell | 脚本自动从首张网格图推断（打 [warn]），或 --cols/--rows/--cell 手动指定 |

## Report format

```
Done: preview_69-88_换人_满帧v4.mp4 — 19.0s, 1920x1080, 23.976fps, 455 帧
Steps: pack 115 张(69-88s) → qc 115/115 全齐 → assemble --fill nearest → 编码
Check: qc.json 无缺格/无尺寸错；抽样 8 时刻人物正确、边界无闪回
Notes: G_066/G_067 整张未动（眼部/枪口特写），已用旧版帧 282/296 兜底
```

失败以 `Failed:` 开头并引用报错原文；部分完成写进 `Notes:`，不要粉饰。

## References（按需读，一层即可）

- `references/workflow.md` — 三脚本的逐参数详解、grids_map.json 字段表、去重判据、未换格兜底配方。改脚本参数或遇到非常规源片时读。
- `references/notes.md` — 踩坑史与实测数据（warp 补帧否决实验、一拍三去重率、张数/分辨率权衡、各项目参数）。方案选型有疑问时读。

## 完成后留下什么

成片 mp4、对比 mp4、抽样 jpg、qc.json（留在回包解压目录）；项目进度追加到用户 markdown 文档（见 notes.md 第九节规范）。