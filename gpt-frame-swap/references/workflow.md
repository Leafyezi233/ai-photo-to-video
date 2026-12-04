# workflow.md — 三脚本逐参数详解

> 读这个文件的时机：要给新片段打包、参数拿不准、遇到未换格/缺帧要兜底、或要改脚本。
> 只做标准流程时不需要读——SKILL.md 的 Quick start 足够。

## 目录

1. [通用约定](#1-通用约定)
2. [pack_grids.py](#2-pack_gridspy)
3. [qc_result.py](#3-qc_resultpy)
4. [assemble.py](#4-assemblepy)
5. [grids_map.json 字段表](#5-grids_mapjson-字段表)
6. [去重判据（脚本未内置）](#6-去重判据脚本未内置)
7. [未换格兜底配方](#7-未换格兜底配方)
8. [分段与整片拼接](#8-分段与整片拼接)

## 1. 通用约定

- **工作目录纯 ASCII**。中文路径会让 ffmpeg 输出 `Illegal byte sequence`；`pack_grids.py` 会在
  `--src` 含非 ASCII 字符时自动把源片复制为 `<out>/src.mp4`。
- **时间基准**：`--start/--end` 是原片绝对秒数；ffmpeg 以 `-ss <start> -to <end>` 抽帧，
  抽出的第 n 帧对应原片 `start + (n-1)/fps`。
- **帧率**：`ffprobe` 读 `r_frame_rate`（如 24000/1001 → 23.976）。不要假设 30。
- **帧号是全局编号**：`%04d.jpg`，1 起。`assemble.py` 用 `-start_number` 取最小帧号，
  所以段内帧号可以不是从 1 开始（旧项目的 69-88s 段是 25–481）。
- **脚本 stdout 是 JSON**：成功即输出摘要对象，可直接解析；失败抛异常并打印 stderr。

## 2. pack_grids.py

```
python scripts/pack_grids.py --src MP4 --start SEC --end SEC --out DIR [options]
```

| 参数 | 说明 |
|---|---|
| `--src` | 原片路径；含非 ASCII 会自动复制到 `<out>/src.mp4` |
| `--start/--end` | 绝对秒数，左闭右开 |
| `--out` | 工作目录（建议 `<C:/Users/.../swap>` 这样的 ASCII 路径） |
| `--cols/--rows` | 拼图格数，默认 2/2 |
| `--cell WxH` | 单格尺寸，默认 1280x720；整图 = cols*W x rows*H |
| `--pairs` | `描述|目标名|参考文件名`，多项用 `;` 分隔；决定任务说明里的替换规则 |
| `--refs` | 逗号分隔的参考图路径，拷入 `pack/参考图/` |
| `--task-file` | 自定义任务说明（UTF-8 源文件，落盘写成 GBK） |
| `--range-note` | 任务说明里追加一行范围说明 |
| `--zip-name` | 自定义 zip 名，默认 `swap_pack_<start>_<end>.zip` |
| `--quality` | 网格 JPEG 质量，默认 92 |

产出 `pack/`：`G_001.jpg…`、`grids_map.json`、`参考图/`、`任务说明.txt`(GBK)、
`_all_grids_preview.jpg`（缩略总览，不入 zip）。尾块不足时用末帧补图，但 `grids_map.json` 只记真实帧。

## 3. qc_result.py

```
python scripts/qc_result.py --pack DIR --result ZIP_OR_DIR --outdir DIR [--seqf DIR] [--thresh 0.5] [--grid-unchanged 0.3]
```

- `--seqf` 指向打包时抽出的原帧目录，用于判断"未换单格"；不给则跳过该项。
- 判据：回包整图 vs 原包整图，160×90 灰度均值差 < `--grid-unchanged` → 整张未动；
  回包单格 vs 对应原帧，均值差 < `--thresh` → 未换单格。
- 输出 `<outdir>/qc.json`：`missing` / `wrong_size` / `untouched_grids` / `unchanged_cells`（含 frame、src_time、diff）+ `per_grid` 逐格 diff。

## 4. assemble.py

```
python scripts/assemble.py --pack DIR --result ZIP_OR_DIR --outdir DIR [options]
```

| 参数 | 说明 |
|---|---|
| `--seqf` | 原帧目录；无格帧又不能 nearest 填充时的兜底来源 |
| `--fill none\|nearest` | 无格帧处理；`nearest` = 时间最近有格帧（优先更早） |
| `--rest-from` | 段外帧目录（同全局编号），用于拼完整片 |
| `--encode` | 输出 mp4 路径；自动 `-start_number` 取最小帧号 |
| `--audio-src/--audio-start/--audio-end` | 原片与音轨区间；用 `-shortest` 合入 |
| `--src/--seg-start/--seg-end/--compare` | 生成原片 vs 换人左右并排对比片 |
| `--samples/--montage` | 抽样 N 时刻拼成一张核验图（ASCII 时间标签） |
| `--cols/--rows/--cell` | 仅当清单缺布局字段时手动指定 |

单格放大到原帧尺寸用 LANCZOS；编码 libx264 crf18 preset veryfast + yuv420p。

## 5. grids_map.json 字段表

```json
{
  "fps": 23.976023976023978,
  "src_start": 69.0,
  "src_range": [69.0, 88.0],
  "frames": [1, 408],
  "frame_count": 408,
  "cols": 2, "rows": 2,
  "cell": [1280, 720],
  "grid": [2560, 1440],
  "grids": [
    { "grid": "G_001.jpg",
      "cells": [ { "cell": 0, "frame": 1, "src_time": 69.0, "rel_time": 0.0 } ] }
  ]
}
```

- `cell` 是格序号（0 起，行优先：0=左上、1=右上、2=左下、3=右下）；`frame` 是该格对应的帧号。
- 旧版清单（2026-12 之前手搓的）可能缺 `cols/rows/cell/grid`，脚本会从首张网格图自动推断并打 `[warn]`。
- **不要往清单里加 who / 角色标注**——会干扰 GPT 逐格判断（用户明确纠正过）。

## 6. 去重判据（脚本未内置）

动画"一拍三"时约 2/3 帧与前一帧完全相同。打包前建议去重：

- 相邻帧灰度均值差 < **1.5** → 视为重复帧，丢弃（保留首帧）；
- 镜头切点（差 > **15**）强制保留；
- 去重后按"同角色连续"分组，间隔 > 1.5s 再切组，避免一张网格里混角色。

实测：45–62s 共 408 帧 → 163 真实帧；68–101.354s 共 799 帧 → 358 唯一帧。

## 7. 未换格兜底配方

当 qc.json 报出未换单格，且那一格本该换人时：

1. 从**上一版回包**里找同源帧已换好的版本（记 trusted_map：frame → 结果目录/网格/格号）；
2. 把该帧写入本次 `assemble.py` 的输入（直接覆盖对应输出帧，或先在结果目录里替换那张网格）；
3. 记录在交付说明里："G_066/G_067 整张未动（眼部/枪口特写），已用旧帧 282/296 兜底"。

实测案例：枪战片段 115 张满帧 v4 回包中，G_066/G_067 整张未动（帧 285-292、294，
正好是眼部/枪口极特写，GPT 常不重画），用旧 55 张版已换好的帧 282/296 + 新帧 293 补上。

## 8. 分段与整片拼接

- 长片段按镜头/角色分几段各做一个包，最后用 `assemble.py --rest-from <其它段帧目录>` 接起来。
- 段外帧必须用**全局同一套帧号**，否则 `-start_number` 与拼接会错位。
- 音轨按整片区间给（`--audio-start/--audio-end` 覆盖全片），视频帧用 `--rest-from` 补齐。

## 9. 自检

```bash
python scripts/lint_skill.py            # 校验本 skill 的 frontmatter/命名/链接
```