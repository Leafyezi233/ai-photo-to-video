#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble.py -- 回包网格切回帧 + 编码成片（可带原音轨/对比片/抽样拼图）。

用法：
  python assemble.py --pack C:\\work\\pack --result C:\\work\\out --outdir C:\\work\\asm ^
      --seqf C:\\work\\seqF --fill nearest --encode preview.mp4 ^
      --audio-src C:\\work\\src.mp4 --audio-start 69 --audio-end 88 ^
      --src C:\\work\\src.mp4 --compare cmp.mp4 --samples 8 --montage verify.jpg
说明：
  * --result 为目录（qc_result 已解压）或 zip；
  * 帧按全局编号 %04d.jpg 写入 --outdir；-start_number 取最小帧号，段外帧若提供 --rest-from 则拷贝；
  * --fill nearest：无格帧用时间最近有格帧（优先更早，即"重复帧"沿用）；
  * 音轨用 -shortest 时会把视频截短到音轨长度（帧尾可能少 1-2 帧），属已知行为。
"""
import argparse, glob, json, os, shutil, subprocess, sys, zipfile
from PIL import Image, ImageDraw, ImageFont

def run(cmd):
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("cmd failed: %s\n%s" % (cmd, p.stderr[-2000:]))
    return p.stdout

def imread_any(p):
    return Image.open(p).convert("RGB")

def resolve_layout(man, ns, pack):
    cols, rows, cell = man.get("cols"), man.get("rows"), man.get("cell")
    if cols and rows and cell:
        cw, ch = cell
        return cols, rows, cw, ch, cols * cw, rows * ch
    cols = getattr(ns, "cols", None) or 2
    rows = getattr(ns, "rows", None) or 2
    cw = ch = None
    c = getattr(ns, "cell", None)
    if c:
        cw, ch = (int(x) for x in str(c).lower().split("x"))
    if cw and ch:
        GW, GH = cols * cw, rows * ch
    else:
        g0 = man["grids"][0]["grid"]
        GW, GH = Image.open(os.path.join(pack, g0)).size
        cw, ch = GW // cols, GH // rows
        print("[warn] manifest lacks layout; inferred cols=%d rows=%d cell=%dx%d" % (cols, rows, cw, ch), file=sys.stderr)
    return cols, rows, cw, ch, GW, GH

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--seqf", default="", help="seqF 原帧目录（无格帧兜底）")
    ap.add_argument("--fill", choices=["none", "nearest"], default="nearest")
    ap.add_argument("--rest-from", default="", help="段外帧来源目录(同全局编号 %%04d.jpg)")
    ap.add_argument("--encode", default="", help="输出 mp4 路径")
    ap.add_argument("--audio-src", default="")
    ap.add_argument("--audio-start", type=float, default=-1)
    ap.add_argument("--audio-end", type=float, default=-1)
    ap.add_argument("--src", default="", help="原片（做对比片用）")
    ap.add_argument("--seg-start", type=float, default=-1)
    ap.add_argument("--seg-end", type=float, default=-1)
    ap.add_argument("--compare", default="", help="对比 mp4 输出路径")
    ap.add_argument("--samples", type=int, default=0, help="抽样帧数")
    ap.add_argument("--montage", default="", help="抽样拼图输出路径")
    ap.add_argument("--cols", type=int, default=None, help="清单缺布局时手动指定列数")
    ap.add_argument("--rows", type=int, default=None, help="清单缺布局时手动指定行数")
    ap.add_argument("--cell", default=None, help="清单缺布局时手动指定格尺寸 WxH")
    args = ap.parse_args()

    res = args.result
    if res.lower().endswith(".zip"):
        if os.path.isdir(args.outdir):
            shutil.rmtree(args.outdir)
        os.makedirs(args.outdir)
        with zipfile.ZipFile(res) as z:
            z.extractall(args.outdir)
        res = args.outdir
    outdir = os.path.abspath(args.outdir)
    os.makedirs(outdir, exist_ok=True)
    for f in glob.glob(os.path.join(outdir, "*.jpg")):
        os.remove(f)

    man = json.load(open(os.path.join(args.pack, "grids_map.json"), encoding="utf-8"))
    cols, rows, cw, ch, GW, GH = resolve_layout(man, args, args.pack)
    fps = man["fps"]
    f0, f1 = man["frames"]

    ret = {}
    for root, dirs, files in os.walk(res):
        for fn in files:
            if fn.lower().endswith((".jpg", ".jpeg", ".png")) and not fn.startswith("_"):
                ret[os.path.splitext(fn)[0]] = os.path.join(root, fn)

    # frame -> (grid path, cell index)
    fmap = {}
    for g in man["grids"]:
        p = ret.get(os.path.splitext(g["grid"])[0])
        if not p:
            continue
        for c in g["cells"]:
            fmap[c["frame"]] = (p, c["cell"])

    # original frame size (for upscale)
    ow, oh = cw, ch
    if args.seqf and os.path.isdir(args.seqf):
        sample = sorted(glob.glob(os.path.join(args.seqf, "*.jpg")))
        if sample:
            ow, oh = imread_any(sample[0]).size

    written = {}
    for fn in range(f0, f1 + 1):
        img = None
        if fn in fmap:
            p, c = fmap[fn]
            im = imread_any(p)
            x, y = (c % cols) * cw, (c // cols) * ch
            img = im.crop((x, y, x + cw, y + ch)).resize((ow, oh), Image.LANCZOS)
        elif args.fill == "nearest" and fmap:
            for d in range(1, f1 - f0 + 1):
                for cand in (fn - d, fn + d):
                    if cand in fmap:
                        p, c = fmap[cand]
                        im = imread_any(p)
                        x, y = (c % cols) * cw, (c // cols) * ch
                        img = im.crop((x, y, x + cw, y + ch)).resize((ow, oh), Image.LANCZOS)
                        break
                if img is not None:
                    break
        if img is None and args.seqf and os.path.isdir(args.seqf):
            fp = os.path.join(args.seqf, "%04d.jpg" % fn)
            if os.path.exists(fp):
                img = imread_any(fp)
        if img is None:
            continue
        dst = os.path.join(outdir, "%04d.jpg" % fn)
        img.save(dst, quality=95)
        written[fn] = dst

    if args.rest_from:
        for fn in range(1, 10 ** 6):
            sp = os.path.join(args.rest_from, "%04d.jpg" % fn)
            if not os.path.exists(sp):
                continue
            if fn in written:
                continue
            dp = os.path.join(outdir, "%04d.jpg" % fn)
            shutil.copyfile(sp, dp)
            written[fn] = dp

    info = {"frames_written": len(written)}
    if written:
        mn, mx = min(written), max(written)
        info["frame_range"] = [mn, mx]
        info["fps"] = fps
        if args.encode:
            outmp4 = os.path.abspath(args.encode)
            cmd = ('ffmpeg -y -hide_banner -loglevel error -framerate %s -start_number %d '
                   '-i "%s" ' % (fps, mn, os.path.join(outdir, "%04d.jpg")))
            if args.audio_src and args.audio_start >= 0:
                am4a = os.path.join(outdir, "_audio.m4a")
                run('ffmpeg -y -hide_banner -loglevel error -ss %s -to %s -i "%s" -vn -c:a aac -b:a 192k "%s"'
                    % (args.audio_start, args.audio_end, args.audio_src, am4a))
                cmd += '-i "%s" -shortest ' % am4a
                acodec = "-c:a aac "
            else:
                acodec = "-an "
            cmd += ('-c:v libx264 -preset veryfast -crf 18 -pix_fmt yuv420p %s "%s"'
                    % (acodec, outmp4))
            run(cmd)
            pr = run('ffprobe -v error -select_streams v:0 -count_frames '
                     '-show_entries stream=width,height,duration,nb_read_frames -of default=nw=1 "%s"' % outmp4)
            info["encoded"] = pr.strip().split("\n")[-1]
            info["probe"] = dict(l.split("=", 1) for l in pr.strip().split("\n") if "=" in l)
            info["mp4"] = outmp4
            if args.compare and args.src and args.seg_start >= 0:
                cmp = os.path.abspath(args.compare)
                run(('ffmpeg -y -hide_banner -loglevel error -ss %s -to %s -i "%s" -i "%s" '
                     '-filter_complex "[0:v]scale=960:540[o];[1:v]scale=960:540[n];[o][n]hstack=inputs=2[v]" '
                     '-map "[v]" -map 1:a? -c:v libx264 -preset veryfast -crf 20 -c:a copy "%s"')
                    % (args.seg_start, args.seg_end, args.src, outmp4, cmp))
                info["compare"] = cmp
            if args.montage and args.samples > 0:
                try:
                    dur = float(info["probe"]["duration"])
                except Exception:
                    dur = (mx - mn + 1) / fps
                tiles = []
                for i in range(args.samples):
                    t = dur * (i + 0.5) / args.samples
                    tp = os.path.join(outdir, "_s%02d.jpg" % i)
                    run('ffmpeg -y -hide_banner -loglevel error -ss %s -i "%s" -frames:v 1 "%s"'
                        % (t, outmp4, tp))
                    tiles.append((tp, t))
                W = 960
                H = int(W * oh / ow)
                tw, th = W // 2, H // 2
                cols_m = 2
                rows_m = (len(tiles) + 1) // 2
                mv = Image.new("RGB", (W, rows_m * th), (0, 0, 0))
                dr = ImageDraw.Draw(mv)
                try:
                    font = ImageFont.truetype("C:\\Windows\\Fonts\\arial.ttf", 20)
                except Exception:
                    font = ImageFont.load_default()
                for j, (tp, t) in enumerate(tiles):
                    im = imread_any(tp).resize((tw, th))
                    r, c = j // cols_m, j % cols_m
                    mv.paste(im, (c * tw, r * th))
                    dr.text((c * tw + 6, r * th + 6), "t=%.2fs" % t, fill=(255, 230, 0), font=font)
                mv.save(os.path.abspath(args.montage), quality=88)
                info["montage"] = os.path.abspath(args.montage)
    print(json.dumps(info, ensure_ascii=False))

if __name__ == "__main__":
    main()
