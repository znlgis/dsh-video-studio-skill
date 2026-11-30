# 复盘与修复提案：一次 6 分钟片为何花掉 3 小时 17 分

> 样本：2026-11-30 08:13–11:30，产出 `上周 GIS 全球十大新闻`（6:16，1920×1080@30，hybrid 形态 1 = 素材段 39s + 图文段 326s + 来源卡 12s）。
> 结论：**机器真正干活约 45 分钟，其余约 150 分钟是返工与等待**；返工里三条是插件缺陷直接造成的（P0-1/2/3），不是操作者失误。

## 一、时间都花在哪了（按墙钟拆）

| 阶段 | 墙钟 | 说明 |
|---|---|---|
| 选题 + 新闻核源 + intake + 提案 | ~35 min | 10 条新闻逐个核日期/出处；提案采样 3 秒很快，瓶颈在核源 |
| 剧本 v1 → 首版主体渲染 | ~28 min | 14 段 235s，未达 300s 下限，被迫扩写到 27 段 |
| 提亮调色板 → 空窗门禁仍红 → 改 hunches | ~22 min | **P0-3 直接造成**：门禁按 0.045 判，主题声明 0.030 |
| 章节号修正 → 全片重渲 → 发现帧位移 | ~26 min | **P0-2 直接造成**：review 复用旧帧，评审包整体错位 |
| `--confirm` 覆盖手改设计 → 画面回归 → 再重渲 | ~18 min | **P0-1 直接造成**：黑帧 7 段重新出现 |
| 拼接三段的六次试错（pix_fmt/时基/来源卡重排） | ~22 min | 形态 1 无编排脚本，全靠手搓 ffmpeg |
| 独立评审（reviewer1 完整 + 2/3 空转） | ~50 min | 评审本身必要；但 P0-2 让 reviewer1 对着错帧评审 |
| 最终 QA + 签核 + 交付文档 | ~10 min | |

机器时间明细（实测 [time] 行）：frames 80–125s、mux 20s、score 6–10s、**qa 210–273s（VMAF 130–180s + ASR 42s）**、拼接重编码 90–150s/次。

**一句话**：不是渲染慢（1080p@30 约 80–125 s/9767 帧是正常的），而是**每次改动都要重跑 7–9 分钟的全量循环，而其中 3 次重跑本可避免**。

## 二、P0：数据正确性缺陷（静默给出错结果，最该先修）

### P0-1 `propose.py --confirm` 无条件覆盖手改设计
- 位置：`propose.py:989` `_atomic_write(work/design.json, ...candidate design...)`
- 现象：先用 `--adopt` 把手改设计重新绑定（`adopt()` 明确注释"重跑会把他刚改的东西覆盖掉"），随后为绑剧本指纹又跑 `--confirm --candidate C` → 候选的原始暗色板 `[6,5,11]` 覆盖回 `[15,14,28]`，成片亮度从 0.077 掉到 0.043，**空窗门禁 7 段 FAIL**，整轮重渲。
- 修法：confirm 前比对 `designkit.design_fingerprint(现有 design.json)` 与 `prev["designHash"]`，不一致就拒绝并提示"检测到手改设计，要覆盖加 `--force-design`；只想重绑剧本指纹用 `--adopt --script`"。
- 收益：省一次全量循环（约 8 min）+ 一次黑帧排查（约 10 min）。

### P0-2 `--stage review` 按文件存在复用旧帧，无来源校验
- 位置：`render.py:2631` `if os.path.exists(p): made.append(p); continue`
- 现象：帧名 = `段号_id_enter/settle_秒数`。改章节号不改变秒数 → 文件名不变 → **整包 54 帧全是上一版的**（mtime 09:23，当时的 main 已经是 10:17 的新版）。reviewer1 因此把"帧与段错位 39s"当成阻断项写进结论。
- 修法：抽帧前算 `(mp4 size, mtime, 首帧 sha1)` 写进 `work/review/_source.json`；与上次不一致就整目录清空重抽。同时在 PACKET.md 里写明 `frameSource=<mp4> @<mtime>`。
- 收益：省一次作废评审（约 50 min 的 reviewer 时间）+ 一次整包重生成。

### P0-3 帧级深检的空窗阈值写死 0.045，忽略主题声明
- 位置：`qa_frames.py:1146` `_black_from_means(means, fps, BLACK_LUMA_MAX, ...)`；常量在 `:100` 写死 `0.045`
- 现象：`designkit.py:680` 对暗色主题推导 `luma_max=0.030` 并写进 theme，QC 报告也打印"空窗阈值 luma_max=0.030"，但**真正判空窗的 qa_frames 用的是 0.045**。暗色版画面均值 0.039–0.053 被判"近黑"，6 段 FAIL；而报告里自称阈值 0.030，两处口径打架。
- 修法：`render.py:_qa_deep` 把 `theme["qa"]["luma_max"]` 传进 `qf.report(luma_max=...)`；`report()` 增加该参数并透传；报告里打印**实际使用的**阈值。
- 收益：暗色主题不再被迫提亮整片（本片为此改了两轮调色板 + 一次全量重渲，约 22 min）。

## 三、P1：让迭代变快的结构性改进

### P1-1 `--stage` 只接受单值（与 footage.py 不一致）
- 位置：`render.py:3403` `choices=STAGES`；`footage.py` 支持 `--stage cut,mix,assemble`
- 现象：我在本会话里直接踩了 `--stage tts,layout` → argparse 报错，白跑一个往返。
- 修法：改成 `_resolve_stages()`（照抄 footage.py 的实现，含依赖序归一）。

### P1-2 分块指纹是全片级，改一行 = 重渲 9767 帧
- 位置：`render.py:126 _frames_plan_stamp` 哈希整份 timeline + script + scenes.py
- 现象：改章节号/改一句台词，全部 5 个分块作废。
- 修法（收益最大、风险中也最大）：分块边界改为**对齐场景边界**（每块 = 若干整段），指纹按块算（块内 scenes 切片 + 该段台词 + scenes.py）。改一句只重渲该段。本片 27 段 / 9767 帧 → 单段重渲约 2–3 s，改一句从 100 s 降到个位数。必须补一条回归：A/B 两次渲染的拼接结果逐帧一致。

### P1-3 形态 1（素材段 + 图文段按段拼接）没有编排入口
- 现状：`intake.py --finalize --hybrid-form 1` 只打印两条手工命令 + "再 ffmpeg concat"。三段拼接要求开发者自己统一 pix_fmt（opener 是 `yuvj420p`）、timebase（`-c copy` 后 `avg_frame_rate` 变 `28925440/964183`）、音频码率（endcard 2283 bps）、来源卡编号。
- 修法：新增 `scripts/hybrid.py --footage footage.json --script film.json --work work --out out/film.mp4 --stage all`：`footage.py --stage all` → `render.py --stage all` → `filmkit.concat_segments`（已存在，会自动 copy/降级）→ 最后对**整条成片**跑 qc；并提供 `--intro-card/--end-card` 生成静帧段。至少要提供 `concat --normalize` 一步，别让调用方手写 scale/fps 表达式。
- 收益：本片在这上面花了约 22 min、产了 6 个中间成片。

### P1-4 QA 全或无，迭代期被 VMAF/ASR 拖住
- 现状：`--stage qa` 固定跑 G11 VMAF（130–180 s）+ G12 ASR（42 s），一轮 210–273 s。`--vmaf off` 有，ASR 没有开关，也没有"快速档"。
- 修法：加 `--qa-quick`（跳过 VMAF/ASR，其余照跑；报告里明确写 skipped 原因）与 `--no-asr`。最终一次跑全量即可。
- 收益：迭代轮次的 QA 从 ~220 s 降到 ~40 s；本片 5 轮 QA 约省 15 min。

### P1-5 `--jobs` 默认 1
- 现状：默认单进程整片渲染，官方 help 也没提示。
- 修法：默认 `min(4, cpu_count//2)` 或至少打印"检测到 24 核，建议 --jobs 4（预计 4×）"。本片 jobs=4 时 9767 帧约 80–125 s。

## 四、P2：一致性与可观测性

| # | 问题 | 位置 | 修法 |
|---|---|---|---|
| P2-1 | 中部标签与底部字幕同取 `sub`，画面出现同一短句两遍（reviewer 列为阻断） | `assets/scenes.py:1667/1745` 读 `scene.get("sub")` | 中部改用新字段 `midcap`（缺省回退 `sub`），底部保持 `sub`；或在 design 里加 `subtitle.mid_caption: false` |
| P2-2 | `filmcheck` 不校验章节号单调（06→08→07 通过契约） | `filmcheck.py` | 加 lint：chapter 首两位数字必须非降序 |
| P2-3 | 耗时台账默认不写，事后无法归因 | `render.py:3436 --cost` 默认关；`run.json` 只存 counts | `--cost` 默认开；`run.json` 增加 `stage_seconds` |
| P2-4 | 评审包 `PACKET.md` 的清单格式（P/B/V/S/D/A/Q 分组）与 `REVIEWER-BRIEF.md`（Q1–Q5）两套口径 | `reviewpacket.py` / `reviewbrief.py` | 统一为 brief 的 Q1–Q5，packet 只做证据索引 |
| P2-5 | `--resume` 计划变化时报错要求手动 `rm -rf work/segments` | `render.py:1850` | 加 `--reset-segments`，报错文案里直接给这条命令 |
| P2-6 | `--stage all` 不跳过新鲜阶段 | `render.py` main | `--skip-fresh`（按 manifest 判断），设计变更时只重跑 layout→frames→mux→qa |

## 五、建议实施顺序（每批独立可验收）

1. **批次 A（P0，约 1.5 h）**：P0-1 confirm 守卫、P0-3 luma_max 贯通、P0-2 帧来源校验。验收：复现三条场景，确认不再静默出错。
2. **批次 B（P1 低风险，约 2 h）**：P1-1 `--stage` 列表、P1-4 `--qa-quick`、P1-5 jobs 默认、P2-2 chapter lint、P2-5 `--reset-segments`。验收：`selfcheck.py` 116 条 + 新增用例。
3. **批次 C（P1 高风险，约 3–4 h）**：P1-2 场景对齐分块、P1-3 `hybrid.py` 编排、P2-6 `--skip-fresh`。验收：A/B 逐帧一致回归 + hybrid 一条命令出片。

## 六、不做/慎做

- 不建议为了提速把 `scenes.py` 换成 web 引擎（更慢）。
- 不建议降低 QA 最终档（VMAF/ASR 是交付凭据，只在迭代期跳过）。
- 不建议让 reviewer 看"重渲帧"代替成片抽帧（review 的初衷就是看交付版）。
