# gpt-frame-swap — GPT 逐帧换人流水线

把视频片段里的人物换成指定角色或真人（GPT 逐帧重绘，非换脸模型）。

**切帧 → 2x2 拼格打包 → GPT 回包 → 质检 → 切回拼帧 → 编码成片 + 对比 + 抽样核验**

这是一个 [Agent Skill](https://agentskills.io/)（`SKILL.md` 规范）：agent 在触发时读取 `SKILL.md` 按流程执行，`scripts/` 提供确定性脚本，`references/` 按需加载。

## 流程

1. **判读源片**：ffprobe 帧率/区间/镜头切点
2. **打包** `pack_grids.py`：抽帧 → 2x2 拼格（每格 1280x720，整图 2560x1440）→ `grids_map.json` + 参考图 + GBK 任务说明 → 换人包 zip
3. **人工**把 zip 交给 GPT 逐格重绘，拿回包
4. **质检** `qc_result.py`：缺格 / 尺寸 / 整张未动 / 未换单格 → `qc.json`
5. **拼回** `assemble.py`：切格放大回填 → 编码成片（原音轨）＋左右并排对比片＋抽样核验拼图

## 安装

- **DSH**：复制 `gpt-frame-swap/` 到 `C:\Users\<你>\.dsh\skills\`
- **其他支持 Agent Skills 的客户端**（Claude Code / Codex 等）：复制到对应 skills 目录即可（`whenToUse` 等宿主字段会被忽略）

要求：`ffmpeg 6+`、`ffprobe`、`Python 3.10+`（`numpy`、`Pillow`）。开发与实测环境为 Windows。

## 快速上手

```bash
# 打包（中文路径会破坏 ffmpeg，脚本会自动把源片复制到 ASCII 工作目录）
python scripts/pack_grids.py --src 原片.mp4 --start 69 --end 88 --out C:/work/swap \
    --cell 1280x720 --pairs "红衣白发少女|s1mple|refA.png;持枪男|NiKo|refB.png" \
    --refs refA.png,refB.png

# 回包质检（缺格/尺寸/整张未动/未换单格）
python scripts/qc_result.py --pack C:/work/swap/pack --result 回包.zip \
    --outdir C:/work/qc_out --seqf C:/work/swap/seqF

# 拼回 + 编码 + 对比 + 抽样（一条命令出全套交付物）
python scripts/assemble.py --pack C:/work/swap/pack --result C:/work/qc_out \
    --outdir C:/work/asm --seqf C:/work/swap/seqF --fill nearest \
    --encode out.mp4 --audio-src 原片.mp4 --audio-start 69 --audio-end 88 \
    --src 原片.mp4 --seg-start 69 --seg-end 88 --compare cmp.mp4 \
    --samples 8 --montage verify.jpg
```

## 已知坑（完整表见 SKILL.md）

- 中文路径 + ffmpeg → `Illegal byte sequence`（脚本已自动处理）
- 任务说明必须 **GBK** 编码写盘（脚本已处理）
- 动画"一拍三"：约 2/3 是重复帧，先去重再打包
- **不要插帧**：光流 warp 有果冻效应（实测否决）；要流畅就满帧重切
- 回包极特写镜头常整张未动：先判断是否本来就无人/特写，真漏换用旧版回包同帧兜底

## 文档

| 文件 | 内容 |
|---|---|
| [`gpt-frame-swap/SKILL.md`](gpt-frame-swap/SKILL.md) | 操作手册（决策表 / Workflow / Gotchas / Report format） |
| [`gpt-frame-swap/references/workflow.md`](gpt-frame-swap/references/workflow.md) | 三脚本逐参数详解、grids_map 字段表、兜底配方 |
| [`gpt-frame-swap/references/notes.md`](gpt-frame-swap/references/notes.md) | 踩坑史与实测数据（含 warp 补帧否决实验） |

## 实测

- 枪战动画片段（1920x1080 @23.976fps）：68-88s 满帧 115 张 2x2 网格，GPT 回包 115/115 全齐
- QC 结论与人工逐格检查一致（G_066/G_067 整张未动＝眼部/枪口极特写）
- 457 帧拼回 → 455 帧成片（音轨 `-shortest` 截尾 2 帧，已知行为）＋对比片＋抽样核验

## 自检

```bash
python gpt-frame-swap/scripts/lint_skill.py gpt-frame-swap
```
