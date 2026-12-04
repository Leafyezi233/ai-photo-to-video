# 踩坑与实测记录（notes.md）

> 读这个文件的时机：方案选型有疑问、要做与以往不同的技术选择、或要复现某个实验结论。
> 纯操作步骤看 `workflow.md`；这里只讲**为什么**和**踩过什么坑**。

## 目录

- [一、环境与工具](#一环境与工具)
- [二、帧率与重复帧](#二帧率与重复帧动画源必读)
- [三、网格与分辨率](#三网格与分辨率)
- [四、任务说明的措辞](#四任务说明的措辞重要)
- [五、质检](#五质检回包后必做)
- [六、拼回与编码](#六拼回与编码)
- [七、warp 补帧（已否决）](#七warp-补帧已否决留档)
- [八、gun-shoot 项目实测](#八gun-shoot-项目实测2025-12供参考)
- [九、文档与记忆](#九文档与记忆)
- [十、复核记录](#十复核记录)

## 一、环境与工具

- Python（DSH 自带）：`C:\Users\91298\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe`（3.12，仅 numpy / Pillow，无 cv2）。
- 需要 OpenCV 光流时用 ComfyUI 的解释器：`D:\Comfy-Desktop\ComfyUI-Installs\ComfyUI\ComfyUI\.venv\Scripts\python.exe`（cv2 5.0.0 / numpy 2.5.2）。
- ffmpeg 9.x，ffprobe 同版本；两者都能直接读中文路径（D:\dsh工作区1\... 实测可行），
  但**含中文的输出路径**易出 `Illegal byte sequence`，所以工作目录一律用 ASCII。
- PIL 处理中文路径正常；**只有 cv2.imread/imwrite 会在中文路径上失败**。

## 二、帧率与重复帧（动画源必读）

- MyGO / BanG Dream 类 OP 是"一拍三"：约 2/3 的帧与前一帧完全相同。
  去重判据：相邻帧灰度均值差 < 1.5 视为重复；镜头切点（差 > 15）强制保留。
- 实测：45–62s 共 408 帧（23.976fps）→ 去重后仅 163 真实帧；
  68–101.354s 共 799 帧 → dup 441、unique 约 358（约 12 唯一帧/秒）。
- 打包张数 = 真实帧数 ÷ 每格数。想省张数就先去重；用户明确要"满帧"才全切。

## 三、网格与分辨率

- 源片 1920x1080 时：2x2 每格 960x540（整图 1920x1080）→ 拼回后是上采样，糊。
  2x2 每格 1280x720（整图 2560x1440）→ 质量明显更好，GPT 回图尺寸必须够。
- 旧 GPT 回图实测只有 1920x1440；发包时要在任务说明里写死"输出必须 2560x1440"。
- 3x3（1920x1272，每格 640x424）用于帧数极多的片段，张数少但每格小。

## 四、任务说明的措辞（重要）

用户明确纠正过一次（枪战项目）：
- **不要**写"空镜照样重绘""不要凭空加人"这类规则。用户的目的就是
  "我判断不出有没有人的画面交给 GPT 逐格判断"，写了反而限制 GPT。
- **不要**在 grids_map.json 里加 who 标注（谁在哪格），会干扰逐格判断。
- 要写：逐格判断、只换人不动场景、去水印、格序与尺寸严格对齐、格间风格统一。
- 任务说明用 **GBK** 编码写盘（GPT/记事本侧常用 GBK，UTF-8 可能乱码）。

## 五、质检（回包后必做）

qc_result.py 的判据：
- 整张未动：回包网格 vs 原打包网格，160x90 灰度平均差 < 0.3 → GPT 漏做整张。
- 未换单格：回包该格 vs seqF 原帧同位置，灰度平均差 < 0.5 → 这一格没换。
- 实测（枪战 115 张满帧 v4 回包）：115/115 全齐，G_066/G_067 整张未动，
  未换格 = 帧 285-292、294，正好是**眼部/枪口极特写**——这种镜头 GPT 常常不重画，属可接受。
- 兜底手段：用上一版回包里"已换好"的同源帧（例：旧 trusted_map 的帧 282/296）填回去。

## 六、拼回与编码

- 切格：按 grids_map 切 2x2 → 每格放大到原帧尺寸（LANCZOS）。
- 无格帧：优先用**时间最近**的已有格（先找更早的），这就是"重复帧沿用上一张"。
- 编码：`-framerate <fps> -start_number <最小帧号> -i %04d.jpg -c:v libx264 -crf 18 -pix_fmt yuv420p`。
- 音轨：从原片 `-ss/-to` 抽 aac 再 `-shortest` 合入 → 视频会被截到音轨长度（少 1-2 帧，正常）。
- 对比片：`[0:v]scale=960:540[o];[1:v]scale=960:540[n];[o][n]hstack=inputs=2` 1920x540。
- 抽样拼图标签用 ASCII 时间戳（t=1.19s），用 arial.ttf；中文标签会变方框。

## 七、warp 补帧（已否决，留档）

思路：原片 24fps → 目标 30fps，用 DIS 光流把运动补出来。
- 参数：DIS 光流 PRESET_MEDIUM、半分辨率 960x540 计算、×2 放大；
  cv2.remap 用 INTER_NEAREST + BORDER_REPLICATE（会丢锐度）。
- 实测 510 帧中 499 warp + 11 回退；加了镜头切分约束与双切点校验后 473 warp + 37 plain。
- **结论：果冻效应明显，用户否决**（"果冻效应太明显，你重新切，要求满帧"）。
  → 正确做法是满帧重切，不要插帧。
- warp 专用 bug：光流选帧条件写成 `chosen>f` 应为 `chosen>fn`；
  cv2.imread 中文路径 → np.fromfile + cv2.imdecode / imencode + tofile。

## 八、gun-shoot 项目实测（2025-12，供参考）

- 源片 770039045-1-208.mp4：1920x1080、24000/1001fps、101.354s/2429 帧、aac。
- 换人段 68–101.354s（799 帧，37 个镜头）。
- 用户指定：红衣白发少女 → s1mple（参考照 400x417），持枪男 → NiKo（参考照 720x1080）。
- 首版 55 张（隔帧采样）→ 55 张全换，QC 196/219 格可信 → preview 33.3s。
- 改满帧：115 张覆盖 69–88s（成片 1–20s）→ v3；用户要"连续性优化"再换一轮 → v4。
- 交付物命名习惯：`preview_<段>_换人_<版本>.mp4`、`对比_<段>_原片vs换人_<版本>.mp4`、
  `核验_<段>_<版本>_抽样.jpg`。

## 九、文档与记忆

- 项目进度文档放在 `D:\dsh工作区1\markdown\gpt-anima-swich\`，需带元数据头、**追加式**记录，
  勘误追加在末尾不要改旧段落；仓库有 `AGENTS.md` 与 `AGENTS-REVISION-LOG.md` 要求。
- Hindsight 记忆服务在本次会话多次 ECONNREFUSED（未启动），补录失败，改用文档兜底。
## 十、复核记录

| 项 | 内容 |
|---|---|
| 目录与命名 | `C:\Users\91298\.dsh\skills\gpt-frame-swap\`，frontmatter `name: gpt-frame-swap` 与目录名一致 |
| 触发场景 | 换人 / 角色替换 / 把 A 换成 B / 换人包 / 回包 / grids_map / 切格 / 逐帧重绘 / 拼回成片 / 满帧 |
| 明确不触发 | 实时换脸、只用 LLM 改文案、纯 ffmpeg 剪辑转码 |
| 刻意强约束的部分 | 任务说明措辞（禁写"空镜照样重绘"、禁加 who 标注）、ASCII 工作目录、GBK 任务说明、满帧优先于插帧 —— 这些一旦偏差就会产出错误素材 |
| 刻意留白给 agent 的部分 | 切多少帧、几张网格、几段切分、哪些格该由 GPT 自行判断 —— 写死会导致过度加工 |
| 附带文件 | `scripts/pack_grids.py`（执行）、`scripts/qc_result.py`（执行）、`scripts/assemble.py`（执行）、`scripts/lint_skill.py`（自检）、`references/workflow.md`（参数详解）、`references/notes.md`（本文件） |
| 校验 | `python scripts/lint_skill.py` → PASS（frontmatter 解析、命名、description 长度、正文行数、引用文件存在性） |
| 真实数据复跑 | pack 37 帧/10 张；qc 对 115 张真实回包与人工 QC 一致；assemble 457 帧 → nb_read_frames=455 / duration=18.977292 |
| 发布 | 公开仓库 github.com/Leafyezi233/ai-photo-to-video（2026-12-03，SSH 推送，仓库根含 gpt-frame-swap/ 子目录＋README） |
| 复核于 | 2026-12-03，依据 agentskills.io 规范要点与三个开源 skill 实现（openai/codex skill-creator、redhat-developer/rhdh-skills spec-guide、kajisho5/ffmpeg-skill、iamaanahmad/agents-video-editing-skills） |
