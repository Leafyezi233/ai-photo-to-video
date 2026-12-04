#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pack_grids.py -- 切格打包：把视频片段抽帧并拼成 NxM 网格，供 GPT 逐帧重绘换人。

流程：拷贝到 ASCII 工作目录 -> ffprobe 帧率 -> ffmpeg 抽帧 -> 拼格 -> grids_map.json
     -> 参考图/ -> 任务说明.txt(GBK) -> _all_grids_preview.jpg -> zip
用法示例：
  python pack_grids.py --src "C:\\a\\源片.mp4" --start 69 --end 88 --out "C:\\swap_work" ^
      --cell 1280x720 --pairs "红衣白发少女|s1mple|simple_s1mple.png;绿马甲持枪男|NiKo|niko.png" ^
      --refs "C:\\refs\\a.png,C:\\refs\\b.png"
"""
import argparse, glob, json, os, shutil, subprocess, sys, zipfile
from PIL import Image, ImageDraw, ImageFont

def run(cmd):
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("cmd failed: %s\n%s" % (cmd, p.stderr[-2000:]))
    return p.stdout

def probe_fps(src):
    out = run('ffprobe -v error -select_streams v:0 -show_entries stream=r_frame_rate -of csv=p=0 "%s"' % src)
    num, den = out.strip().split("/")
    return float(num) / float(den)

def has_non_ascii(s):
    return any(ord(c) > 127 for c in s)

def extract(src, start, end, seqf):
    os.makedirs(seqf, exist_ok=True)
    for f in glob.glob(os.path.join(seqf, "*")):
        os.remove(f)
    run('ffmpeg -y -hide_banner -loglevel error -ss %s -to %s -i "%s" -q:v 2 "%s"' %
        (start, end, src, os.path.join(seqf, "%04d.jpg")))

DEFAULT_TASK = """换人任务说明 —— 逐帧重绘 · 满帧版

一、素材
本包内 G_001.jpg ~ G_{last}.jpg 共 {n} 张，全部是 {W}x{H} 的 {cols}x{rows} 多格拼图（每格 {cw}x{ch}）。
每张图里的格子是同一段原片里连续的帧（逐帧无遗漏）；格序从左到右、从上到下，与输入完全一致。
{range_note}
二、替换规则（逐格判断）
{pairs_text}
{last_pair_rule}
三、硬性要求
1) 每格保持原帧的动作、姿态、镜头、背景、光线、特效完全一致；只把人物换掉，场景一律不改；
2) 去掉所有水印/台标/字幕/播放器标识，不要新增文字或水印；
3) 画风沿用原片，人物五官/发型/胡须体现参考图人物的特征，服装可用参考图配色；
4) 格与格之间风格统一；格序与输入完全一致，不得调换、增删；
5) 输出必须仍是 {W}x{H} 的拼图，排布与输入一模一样。

四、其他
grids_map.json 记录每格对应的原片帧号/时间，仅供对照，请勿改动排布。
"""

def parse_pairs(s):
    pairs = []
    for part in s.split(";"):
        part = part.strip()
        if not part:
            continue
        bits = [b.strip() for b in part.split("|")]
        if len(bits) != 3:
            raise SystemExit("bad --pairs item (need 描述|目标|参考文件名): %r" % part)
        pairs.append(bits)
    return pairs

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--start", type=float, required=True)
    ap.add_argument("--end", type=float, required=True)
    ap.add_argument("--out", required=True, help="工作目录（建议纯 ASCII 路径）")
    ap.add_argument("--cols", type=int, default=2)
    ap.add_argument("--rows", type=int, default=2)
    ap.add_argument("--cell", default="1280x720")
    ap.add_argument("--pairs", default="", help="描述|目标名|参考文件名，多项用分号")
    ap.add_argument("--refs", default="", help="逗号分隔的参考图路径，拷入 参考图/")
    ap.add_argument("--task-file", default="", help="自定义任务说明(UTF-8 源文件)，优先于默认模板")
    ap.add_argument("--range-note", default="", help="任务说明里补充范围说明一行")
    ap.add_argument("--zip-name", default="")
    ap.add_argument("--quality", type=int, default=92)
    args = ap.parse_args()

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    src = args.src
    if has_non_ascii(src) or not os.path.exists(src):
        if not os.path.exists(src):
            raise SystemExit("source not found: %s" % src)
        src = os.path.join(out, "src.mp4")
        shutil.copyfile(args.src, src)
    fps = probe_fps(src)
    seqf = os.path.join(out, "seqF")
    extract(src, args.start, args.end, seqf)
    frames = sorted(glob.glob(os.path.join(seqf, "*.jpg")))
    N = len(frames)
    if N == 0:
        raise SystemExit("no frames extracted; check --start/--end")
    cw, ch = (int(x) for x in args.cell.lower().split("x"))
    cols, rows = args.cols, args.rows
    GW, GH = cols * cw, rows * ch
    per = cols * rows

    pack = os.path.join(out, "pack")
    if os.path.isdir(pack):
        shutil.rmtree(pack)
    os.makedirs(pack)
    os.makedirs(os.path.join(pack, "参考图"))

    manifest = {"fps": fps, "src_start": args.start, "src_range": [args.start, args.end],
                "frames": [1, N], "frame_count": N,
                "cols": cols, "rows": rows, "cell": [cw, ch], "grid": [GW, GH],
                "grids": []}
    gi = 0
    for startf in range(1, N + 1, per):
        gi += 1
        idxs = [startf + i for i in range(per)]
        real = [x for x in idxs if x <= N]
        canvas = Image.new("RGB", (GW, GH), (0, 0, 0))
        cells = []
        for c, fn in enumerate(idxs):
            fi = fn if fn <= N else N
            im = Image.open(frames[fi - 1]).convert("RGB").resize((cw, ch))
            canvas.paste(im, ((c % cols) * cw, (c // cols) * ch))
            if c < len(real):
                cells.append({"cell": c, "frame": fn,
                              "src_time": round(args.start + (fn - 1) / fps, 3),
                              "rel_time": round((fn - 1) / fps, 3)})
        name = "G_%03d.jpg" % gi
        canvas.save(os.path.join(pack, name), quality=args.quality)
        manifest["grids"].append({"grid": name, "cells": cells})

    json.dump(manifest, open(os.path.join(pack, "grids_map.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    for r in [x for x in args.refs.split(",") if x.strip()]:
        shutil.copyfile(r.strip(), os.path.join(pack, "参考图", os.path.basename(r.strip())))

    pairs = parse_pairs(args.pairs)
    if args.task_file:
        desc = open(args.task_file, encoding="utf-8").read()
    else:
        pairs_text = []
        for i, (d, t, r) in enumerate(pairs, 1):
            pairs_text.append("%d) 如果这一格里出现「%s」→ 替换成 %s。\n   参考图：参考图/%s" % (i, d, t, r))
        pairs_text = "\n".join(pairs_text)
        last_rule = "%d) 两者同框 → 都替换。\n%d) 其余人物保持原样，不要换成上面的人。" % (len(pairs) + 1, len(pairs) + 2) if pairs else ""
        desc = DEFAULT_TASK.format(last=gi, n=gi, W=GW, H=GH, cols=cols, rows=rows, cw=cw, ch=ch,
                                   range_note=(args.range_note + "\n" if args.range_note else ""),
                                   pairs_text=pairs_text, last_pair_rule=last_rule)
    open(os.path.join(pack, "任务说明.txt"), "w", encoding="gbk", errors="replace").write(desc)

    # preview montage (excluded from zip)
    thumbs = [(m["grid"], Image.open(os.path.join(pack, m["grid"])).convert("RGB").resize((256, 144)))
              for m in manifest["grids"]]
    cols_p = 15
    rows_p = (len(thumbs) + cols_p - 1) // cols_p
    pv = Image.new("RGB", (cols_p * 256, rows_p * 144), (0, 0, 0))
    try:
        font = ImageFont.truetype("C:\\Windows\\Fonts\\arial.ttf", 12)
    except Exception:
        font = ImageFont.load_default()
    d = ImageDraw.Draw(pv)
    for j, (nm, im) in enumerate(thumbs):
        r, c = j // cols_p, j % cols_p
        pv.paste(im, (c * 256, r * 144))
        d.text((c * 256 + 2, r * 144 + 2), nm[2:6], fill=(255, 230, 0), font=font)
    pv.save(os.path.join(pack, "_all_grids_preview.jpg"), quality=82)

    zname = args.zip_name or ("swap_pack_%s_%s.zip" % (args.start, args.end))
    zpath = os.path.join(out, zname)
    if os.path.exists(zpath):
        os.remove(zpath)
    cnt = 0
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(pack):
            for fn in sorted(files):
                if fn.startswith("_"):
                    continue
                fp = os.path.join(root, fn)
                z.write(fp, os.path.relpath(fp, pack))
                cnt += 1
    print(json.dumps({"grids": gi, "frames": N, "cell": [cw, ch], "grid": [GW, GH],
                      "zip": zpath, "zip_files": cnt,
                      "zip_MB": round(os.path.getsize(zpath) / 1e6, 1),
                      "fps": fps, "src_range": [args.start, args.end]}, ensure_ascii=False))

if __name__ == "__main__":
    main()
