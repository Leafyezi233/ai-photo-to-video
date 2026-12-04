#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""qc_result.py -- GPT 回包质检：尺寸、缺格、整张未动、未换单格。

对每张回包网格：
  1) 尺寸必须等于 cols*cw x rows*ch；
  2) 与打包原网格对比，整图几乎一致 => "整张未动"（GPT 可能漏做整张）；
  3) 按 grids_map 切格，与 seqF 原帧对比，几乎一致 => "未换单格"。
用法：
  python qc_result.py --pack C:\\work\\pack --result C:\\work\\result.zip --outdir C:\\work\\out --seqf C:\\work\\seqF
输出 out/qc.json 并打印摘要。
"""
import argparse, glob, io, json, os, shutil, sys, zipfile
import numpy as np
from PIL import Image

def load_gray(im, size=(160, 90)):
    return np.asarray(im.convert("L").resize(size), dtype=np.float32)

def imread_any(p):
    return Image.open(io.BytesIO(open(p, "rb").read()))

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
    ap.add_argument("--result", required=True, help="回包 zip 或目录")
    ap.add_argument("--outdir", required=True, help="解压/所在目录")
    ap.add_argument("--seqf", default="", help="seqF 原帧目录（算未换单格用；缺省跳过）")
    ap.add_argument("--thresh", type=float, default=0.5, help="未换判定：灰度平均差 <")
    ap.add_argument("--grid-unchanged", type=float, default=0.3, help="整张未动判定阈值")
    ap.add_argument("--cols", type=int, default=None, help="清单缺布局时手动指定列数")
    ap.add_argument("--rows", type=int, default=None, help="清单缺布局时手动指定行数")
    ap.add_argument("--cell", default=None, help="清单缺布局时手动指定格尺寸 WxH")
    args = ap.parse_args()

    out = os.path.abspath(args.outdir)
    res = args.result
    if res.lower().endswith(".zip"):
        if os.path.isdir(out):
            shutil.rmtree(out)
        os.makedirs(out)
        with zipfile.ZipFile(res) as z:
            z.extractall(out)
    else:
        out = res
    # collect returned grid images by basename
    ret = {}
    for root, dirs, files in os.walk(out):
        for fn in files:
            if fn.lower().endswith((".jpg", ".jpeg", ".png")) and not fn.startswith("_"):
                ret[os.path.splitext(fn)[0]] = os.path.join(root, fn)

    man = json.load(open(os.path.join(args.pack, "grids_map.json"), encoding="utf-8"))
    cols, rows, cw, ch, GW, GH = resolve_layout(man, args, args.pack)
    seqF = args.seqf

    wrong_size, missing, untouched_grids, unchanged_cells = [], [], [], []
    per_grid = {}
    for g in man["grids"]:
        name = os.path.splitext(g["grid"])[0]
        if name not in ret:
            missing.append(g["grid"]); per_grid[name] = {"missing": True}; continue
        im = imread_any(ret[name])
        info = {"size": list(im.size), "cells": {}}
        if list(im.size) != [GW, GH]:
            wrong_size.append({"grid": g["grid"], "size": list(im.size)})
        pack_im = imread_any(os.path.join(args.pack, g["grid"]))
        if load_gray(im).shape == load_gray(pack_im).shape and \
           float(np.abs(load_gray(im) - load_gray(pack_im)).mean()) < args.grid_unchanged:
            untouched_grids.append(g["grid"])
            info["untouched_grid"] = True
        if seqF and os.path.isdir(seqF):
            for c in g["cells"]:
                x, y = (c["cell"] % cols) * cw, (c["cell"] // cols) * ch
                cell = im.crop((x, y, x + cw, y + ch))
                fp = os.path.join(seqF, "%04d.jpg" % c["frame"])
                if not os.path.exists(fp):
                    continue
                d = float(np.abs(load_gray(cell) - load_gray(imread_any(fp))).mean())
                info["cells"][str(c["cell"])] = round(d, 3)
                if d < args.thresh:
                    unchanged_cells.append({"grid": g["grid"], "cell": c["cell"],
                                            "frame": c["frame"], "src_time": c["src_time"],
                                            "diff": round(d, 3)})
        per_grid[name] = info

    qc = {"total_grids": len(man["grids"]), "returned": len(ret),
          "missing": missing, "wrong_size": wrong_size,
          "untouched_grids": untouched_grids, "unchanged_cells": unchanged_cells}
    json.dump({"qc": qc, "per_grid": per_grid},
              open(os.path.join(out, "qc.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(qc, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
