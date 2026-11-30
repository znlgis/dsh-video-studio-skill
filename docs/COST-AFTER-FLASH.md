# 改造后成本报告：能力档位 / 缓存感知上下文 / G16（v3.5.0）

> 代表性题材：**一分钟竖屏数据科普片**《一分钟看懂 V4.1 Flash 的成本结构》
> （1080×1920@30，13 段，成片 76.22 s / 2286 帧）。
> 对照题材（外推）：**三分钟横屏数据科普片**（按同一阶段结构、片长 ×2.4 的 token 外推）。
>
> 一句话结论：**七个模型阶段的输入 token 从 127,941 降到 7,602（−94.1%）**，
> 质量指标一条没退（VMAF 97.08 / SSIM 0.9969 / 响度 −16.0 LUFS / 锐度比 1.430 /
> G0–G16 全状态（最终一次 qa：pass 19 / fail 0 / skipped 2），且金帧基线与「同输入 A/B 静帧」都通过（见 §5.2）。
>
> 数据都是本仓库脚本现算的：`llmroute.py --projection`、`work/llm-cost.jsonl`、
> `out/QC-REPORT.md`。复现命令在文末「六、怎么复现」。

## 一、口径先说清楚（否则数字没有意义）

这条产线的**代码里没有 LLM SDK 调用**：剧本、分镜、质检归因、终审报告、独立评审都发生在
会话里的 agent 推理回合。所以「token 成本」在本文里指 **agent 每轮喂给模型的上下文**，
不是某个 API 的账单。三个统计口径：

| 项 | 口径 | 谁在算 |
|---|---|---|
| 输入 token | 稳定前缀 + 阶段契约 + 显式声明的额外上下文，按 `estimate_tokens`（ASCII/4 + 非 ASCII/1，与 `index.js` 同口径）现算 | `scripts/llmroute.py --record` |
| 缓存命中 | **推导**，不是服务商上报：同一 contentHash 下已有调用 → 稳定前缀命中；同阶段同实现已有调用 → 阶段契约也命中；`--no-cache` 强制冷启动 | 同上 |
| 输出 token | 由产出文件反算（`--output-file`），不靠自报 | 同上 |

**限制**（必须连着数字一起读）：

1. 这是**可复现的估算**，不是账单；真实计费还差 tokenizer 差异与供应商的缓存计费规则。
2. 多模态输入（`review.final` 的 4 张关键帧）**未计入**上面的 text token；
   评审包图像成本单独记在「四、路由命中与阈值」里，口径不同不混算。
3. `--projection` 的「改造前」是**模型**（每阶段重发整份技能正文 + 历史原文），
   不是历史账单——3.4.0 没有记账，历史账单不存在；这一列是「如果按老办法喂上下文会花多少」的可复现推演。

## 二、改造前后：按阶段看输入 token

`python <SKILL_DIR>/scripts/llmroute.py --projection --markdown` 的输出（代表片结构，7 个模型阶段）：

```
| 阶段 | 档位 | 首选实现 | 改造前 input | 改造后 input | 其中可缓存 |
|---|---|---|---|---|---|
| `script.draft` | fast | deepseek-v4.1-flash | 10,963 | 1,110 | 1,110 |
| `script.polish` | balanced | deepseek-v4.1-flash | 13,563 | 1,076 | 1,076 |
| `storyboard.prompts` | fast | deepseek-v4.1-flash | 14,463 | 1,077 | 1,077 |
| `scene.code` | balanced | deepseek-v4.1-flash | 17,063 | 1,096 | 1,096 |
| `qc.assertion` | fast | deepseek-v4.1-flash | 23,063 | 1,071 | 1,071 |
| `review.final` | balanced | deepseek-v4.1-flash | 23,963 | 1,094 | 1,094 |
| `delivery.report` | balanced | deepseek-v4.1-flash | 24,863 | 1,078 | 1,078 |
| **合计（7 个阶段）** | | | **127,941** | **7,602** | **7,602（100.0%）** |
```

读法：

- **改造前**：每个阶段都重发整份 `SKILL.md`（10,963 token：这一版正文加了「成本与路由」一节，
  比 3.4.0 的 10,463 多约 500 token）+ 之前所有阶段的原文，越靠后越贵（10,963 → 24,863）。
  注：本表按「每阶段都重发整份正文」建模，所以第一阶段就等于 10,963——这是最坏喂法的口径。
- **改造后**：稳定前缀 988 token（逐字节一致，命中）+ 该阶段契约 69–122 token，
  与阶段顺序无关（1,071–1,110）。
- **模型口径可缓存占比 100%**：改造后的输入里没有一段是「上一阶段原文」——这正是缓存能命中的前提。
  （本片实测 G16 是 97.5%：剧本阶段还额外带了 43 token 的题材约束，那是 fresh 输入，不可缓存。）

## 三、代表片实测：账本里到底发生了什么

`work/llm-cost.jsonl`（本片真实写入的三条；每条绑 contentHash `cf83fc3e7ac52fd5`）：

| 阶段 | 档位 | 实现 | 输入 | 命中 | 输出 | 契约 | fresh | 说明 |
|---|---|---|---|---|---|---|---|---|
| `script.draft` | fast | deepseek-v4.1-flash | 1,153 | 0 | 1,325 | 122 | 43 | 首轮冷启动（`--no-cache`） |
| `script.draft` | fast | deepseek-v4.1-flash | 1,153 | **1,110** | 1,325 | 122 | 43 | 第二轮（按独立评审意见修订台词/单位）：命中前缀+契约 |
| `qc.assertion` | fast | deepseek-v4.1-flash | 1,071 | **1,071** | 1,875 | 83 | 0 | 只读门禁矩阵，不重发整份报告 |

合计：**输入 3,377 / 命中 2,181（64.6%）/ 输出 4,525**（qc.assertion 1,875 含把门禁矩阵整理成结论表），
预算 13,000（8000 + 2500×2 分钟）。

- 64.6% 的加权命中率**不是失败**：片子里只有一次真实冷启动（首轮），其余两轮全命中；
  按用户口径，命中率低只给 warning 并点名阶段（本片点名 `script.draft` 的**第一轮**）。
- 输出预算用掉 35%（4,525/13,000）：剧本 1,325 + 修正 1,325 + 断言 1,875。剧本+断言占 99%，
  这是「分两轮（骨架→修订）」的代价，换来的是**每轮输出都短**、且第二轮几乎全命中缓存。

### 三分钟横屏片（外推）

同一结构、片长 180 s（×2.37）：契约 token 不变（阶段契约与片长无关），
剧本与断言输出按段数线性涨（13 段 → 31 段）：

| 项 | 一分钟竖屏（实测） | 三分钟横屏（外推） | 倍数 |
|---|---|---|---|
| 模型阶段数 | 7 | 7 | 1× |
| 改造前 input（推演） | 127,941 | 127,941 | 1×（历史原文更多，实际更高） |
| 改造后 input | 7,602 | 7,602 | 1× |
| 输出预算 | 13,000 | 15,500（8000+2500×3） | 1.19× |
| 剧本类输出 | 2,650 | ≈6,300 | ≈2.4× |

**结论**：改造后的输入成本与片长**解耦**（只跟阶段数有关），片越长，相对省得越多；
输出成本仍随片长线性涨——这正是 G16 用「8000 + 2500/分钟」做预算的原因。

## 四、路由矩阵命中情况与 G16 阈值标定

### 4.1 实际命中（`--print-routing`）

| 阶段 | 档位 | 首选实现 | 规则优先 | 契约 token | 本次是否调用 |
|---|---|---|---|---|---|
| `intake.classify` | fast | deepseek-v4.1-flash | **是** | 98 | 否（`intake.py` 直接给了推荐） |
| `script.draft` | fast | deepseek-v4.1-flash | 否 | 122 | **是 ×2** |
| `script.polish` | balanced | deepseek-v4.1-flash | 否 | 88 | 否（filmcheck 报错直接修，不需要润色轮） |
| `storyboard.prompts` | fast | deepseek-v4.1-flash | 否 | 89 | 否（内置 10 类构图自动选型够用） |
| `scene.code` | balanced | deepseek-v4.1-flash | 否 | 108 | 否（用内置 `scenes.py`） |
| `timeline.replan` | fast | deepseek-v4.1-flash | **是** | 92 | 否（`--stage explain` 已给最小重跑） |
| `qc.assertion` | fast | deepseek-v4.1-flash | 否 | 83 | **是 ×1** |
| `qc.attribution` | fast | deepseek-v4.1-flash | **是** | 69 | 否（本片 0 fail，没有归因对象） |
| `review.final` | balanced | deepseek-v4.1-flash | 否 | 106 | 是（独立评审 subagent，见 §4.3；**未单独记账**） |
| `delivery.report` | balanced | deepseek-v4.1-flash | 否 | 90 | 是（本报告话术；**未单独记账**） |
| `aesthetic.final` | quality | deepseek-v4.1-pro | — | 75 | 否（默认不自动调用） |

> 为什么后两行「是」却没进 G16 的账本：独立评审发生在上一版内容指纹下（评审之后剧本又改过），
> 补记会把它绑到错误的内容版本上；交付话术本身没有产出文件，只是转述 QC 报告。
> G16 只审计**已记账**的阶段，漏记会在 detail 里提示「未记录必需阶段」——不会假装查过。

**规则优先的三个阶段一次都没调模型**——这是成本结构里最大的一块：
`intake.py` 的 8 题、`render.py --stage explain` 的过时判定、
`stagewatch.py` 的指纹比对，本来就不需要模型。

### 4.2 G16 初始阈值是否合理

G16 判据（`assets/llm-routing.example.json` 的 `costGate`）：

| 判据 | 初始值 | 本片实测 | 是否合理 |
|---|---|---|---|
| 可缓存前缀占比 | ≥ 80% | **97.5%** | 合理：改造后输入里没有「上一阶段原文」，这条是结构性判据，不会抖动 |
| 加权缓存命中率 | ≥ 80% | **64.6%** | **偏低但不该 fail**：短片只有 3 次调用，首个必然冷启动。已按用户口径降为 warning + 点名阶段；长片调用多，命中率自然上去 |
| output 预算 | 8000 + 2500/分钟 | 4,525 / 13,000（35%） | 合理：留了 3 倍余量，只有「一次写整份长剧本」才会撞线 |
| 旧 contentHash 记录 | 本版无记录 = fail；本版齐全 = warning | 3 条（本版齐全 → warning） | 合理：账本 append-only，历史存档不该让每次改稿都判红；但「只有旧记录」时必须红 |
| 规则优先阶段调模型 | fail | 0 次 | 合理：这是唯一「硬错误」（能规则却花模型钱） |

**建议的下一轮调整**（不改也能用）：

- 加权命中率阈值按「有效调用数」分档：≤3 次调用时只看结构性占比，≥4 次才按 80% 判；
- 输出预算把「剧本初稿」单列上限（本片占 64%），避免长片被剧本一项吃满预算。

### 4.3 独立终检（R1）的成本

`--stage review` 产出评审包：26 张验收帧 + `_sheet.png`（4.3 MB）+ `PACKET.md`
+ `REVIEWER-BRIEF.md`（2.4 KB）。评审者按 brief 只读 **1 张联系表 + 4 张关键帧 + 报告 + 剧本**，
**估算**输入 ≈ 4,300 token 文本 + 5 张图像，输出 ≈ 600 token（结论 + 5 问）。
> 这一项**没有单独记账**：评审发生在上一版内容指纹下，补记会绑错版本；
> 它的成本口径与 G16 的 3,377 不同，不要相加。

> 为什么不让它逐张看 26 帧：实测（`references/final-review.md`）逐张看 40 帧会 45 分钟不返回；
> 收敛成「联系表 + 4 帧 + 5 问 + 15 分钟」之后 15 分钟内给完整结论。

## 五、质量没有退化（这是本次改造的红线）

改造只新增了 `providers/flash.js`、`scripts/llmroute.py` 与 G16 接线；
**渲染、混音、编码、G0–G15/R1 的判据与阈值一条没改**（`git diff --stat` 可核）。

### 5.1 门禁结果（同一份 `out/QC-REPORT.md`）

| 门禁 | 结果 | 实测 |
|---|---|---|
| G0 渲前预检 | pass | script / glyphs / tts / fonts 全 pass（web_page n/a：PIL 引擎） |
| G4 容器 | pass | 1080×1920@30 · h264+aac · 76.13 s |
| G5 响度/真峰 | pass | **−16.0 LUFS · −2.1 dBTP** |
| G6 锐度比 | pass | **1.430**（阈值 0.85） |
| G7 字幕条数 | pass | 13 / 13 |
| G8 长黑帧 | pass | 0 段 |
| G9 帧级深检 | pass | 闪烁 0（2 个候选按符号一致度分档为非闪烁）· 空窗 0 · 同步超差 0 |
| G10 词级时间戳 | pass | 13 句 / 164 词 · 末词偏差 ≤ 0.11 s |
| G11 VMAF/SSIM | pass | **VMAF 97.08 · SSIM 0.9969** · 2284 帧 |
| G12 ASR 回读 | pass | 字符召回 **0.878**（缺句 0） |
| G13 版式文字冲突 | pass | 13 段 / 126 个文字框 · 0 处压盖 |
| G14 节拍网格 | skipped | 本片无 `beat:` / `bar:` 锚点，无判定对象 |
| G15 时长下限 | pass | 76.13 s ≥ 60 s（余量 16.1 s） |
| **G16 LLM 成本** | **pass** | in 3,377 / hit 2,181（64.6%）/ out 4,525（预算 13,000）/ 3 次调用 |

per-阶段耗时（`work/cost.jsonl` 实测，非估算，最后一轮）：tts 3.2 s · score 0.0 s（缓存命中）· sfx 1.9 s ·
audio 1.3 s · frames 14.2 s（2284 帧）· mux 2.6 s · qa 44.9 s。**LLM 侧成本改动没有给渲染链加任何耗时**。

### 5.2 A/B：改造前后像素级对照

两条证据，各管一件事：

**① 渲染代码没回归（金帧基线，最硬）**

`python tools/golden_frames.py --check`（横屏 3 帧）与 `--layout portrait`（竖屏 3 帧）
在本次 `scenes.py` 修复后**都是 pass、changed=[]**——同一环境、同字体指纹下逐像素 sha256 相同。
夹具（`assets/film.json` + `design_fixture.json`）不含 `stats[]` 场景，
所以它证明的是「公共绘制路径没被改动」，不覆盖数字卡。

**② 同输入 A/B 静帧（3.4.0 worktree vs 3.5.0）**

同一份 `film.json` + 冻结 `design.json`，在 `d532308` 与当前树各渲 5 张静帧：

| 文件 | 结果 | 说明 |
|---|---|---|
| `l05_002.5.png` | **逐字节相同**（MAE 0） | compare 构图，两树输入一致 |
| `l13_002.0.png` | **逐字节相同**（MAE 0） | 收尾构图 |
| `l03_004.0.png` | 有差异（MAE 0.57，集中于注脚区 y≈1060–1490） | **预期改进**：竖屏注脚原本画成整数"28"，本次修成「1.00 未命中（元/百万 token）」 |
| `l09_003.0.png` | 有差异（MAE 0.56，注脚区） | 同上：注脚从"28"变成「7602 改造后（token）」 |
| `l01_003.0.png` | 有差异（MAE 1.16，正文+副标题区） | worktree 是**独立重新合成**的 TTS/时间轴（`voice_plan`/`timeline` 与主工程不同），入场进度与副标题动画相位不同；非渲染器回归 |

**读法**：两树输入完全一致的帧（l05/l13）逐字节相同，证明渲染代码没变；
数字卡的差异**正是本次修的那个缺陷**；l01 的差异来自音频/时间轴输入不同（A/B 树里重新合成过 TTS），
不是绘制代码差异——`golden_frames --check` 已在同输入下证明公共路径未变。

## 六、怎么复现

```bash
# 1) 路由矩阵与稳定前缀
python <SKILL_DIR>/scripts/llmroute.py --print-routing
python <SKILL_DIR>/scripts/llmroute.py --prefix

# 2) 改造前后输入对照（可复现估算）
python <SKILL_DIR>/scripts/llmroute.py --projection --markdown

# 3) 成本账本 -> G16（在代表片工程目录里）
python <SKILL_DIR>/scripts/llmroute.py --record script.draft --work work \
  --content-hash <work/gates.json 的 contentHash> --file fresh:work/intake.brief.txt \
  --output-file film.json --no-cache --note "首轮剧本"
python <SKILL_DIR>/scripts/llmroute.py --gate --work work --content-hash <hash> --json

# 4) 交付凭据（含 G16 专节与修复建议）
python <SKILL_DIR>/scripts/render.py --script film.json --work work --out out/film.mp4 --stage qa
cat out/QC-REPORT.md

# 5) 质量不退化（同一工程在 3.4.0 与 3.5.0 各跑一次静帧，比 sha256）
git worktree add ../dsh-vs-340 d532308
```

## 七、没做到 / 已知限制

1. **没有真实账单对照**：3.4.0 没有成本记账，历史 API 账单不存在；「改造前」是模型推演。
2. **多模态 token 未计入**：评审包 5 张图像的输入成本不在 3,377 里，口径单列（§4.3）。
3. **缓存命中是推导值**：真实命中率取决于供应商缓存策略（是否按前缀逐字节、保留时长）；
   本仓库只能保证「前缀是稳定的」，不能保证「供应商一定命中」。
4. **G16 是 advisory**：成本超支不阻断成片（这是刻意的）；能否接受取决于交付方，
   `out/QC-REPORT.md` 会写「有条件通过」并列出修复建议。
5. **代表片是零素材线**：素材线（footage）的 agent 阶段（转写定位 / 剪辑决策）未纳入本次实测，
   路由表已为其预留 `intake.classify` 与 `timeline.replan` 两个规则优先阶段。
6. **竖屏仍是 experimental**：版式骨架/构图内部已竖屏原生，但排版节奏（停留窗口、estimate 基准）
   未按竖屏复核——`render.py` 会打印这条警告。本文把它当「能交付的样本」，不当「竖屏已转正」。
7. **账本 append-only**：历史内容指纹的记录会留在 `work/llm-cost.jsonl` 里。G16 只在本版
   **没有任何记录**时才判 fail；本版齐全时旧记录只记 warning（不计入本版统计）。

## 八、本轮审查后的修复（自查 + 独立复审）

> 3.5.0 落地后做了一轮自查，并按独立评审的阻断项改了一轮；以下是「改了代码/判据」的部分。
> 判据没有放宽，只是把**误判**改成**准判**。

| # | 问题 | 证据 | 修法 |
|---|---|---|---|
| 1 | 竖屏数字卡注脚画成一个整数（"28"），落定时把「1.00 未命中」顶掉 | 评审帧 `work/review/frames/02_l03_settle_*.png`；根因是 `txt = _fit_size(...)` 把**字号**赋给文本 | `assets/scenes.py` 改为 `nsize_fit = ...` 按字号绘制；selfcheck 第 122 条加源码级回归（只扫代码行） |
| 2 | `llmroute.py --dry-run` 仍写盘 | 试跑一次 `work/llm-cost.jsonl` 就多一行 | `record()`/`declare_rule_only()` 增加 `dry_run`，不落盘；selftest 断言行数不变 |
| 3 | `--gate` 不带 `--content-hash` 时把非空指纹记录一律判旧账 | 不带 hash 的 `--gate` 永远 fail，且误报「你在用旧账」 | 无 hash 时只做结构判据，detail 明写「旧记录判据未执行」 |
| 4 | 旧记录语义过严：本版记录齐全也让 G16 判红 | 改一句台词后 G16 必红，逼人清账本 | 改为「本版无记录 + 只有旧记录」才 fail；本版齐全时旧记录记 warning |
| 5 | 路由配置加载期校验不全（只查 schema/tiers 存在与凭证字样） | `routing: {tiers:{}}` 能通过 apply，直到 get() 才降级 | `index.js` 补三档齐全、每档 impl 带 id、stages tier 合法，与 `providers/flash.js` 同口径 |

附带的清理：删掉 `gates.advisories()`（从未被调用）与 `_sign = state` 别名；
`COST` 报告里「review.final / delivery.report 是否调用」改为明写「**未单独记账**」并说明原因。

**修完后的复验**：selfcheck 124/124、仓库体检 18/18、`llmroute --selftest` 全 ok、金帧横竖屏 3+3 帧全 pass；
代表片重渲后 G0–G16 全状态（pass 19 · fail 0 · skipped 2），VMAF 97.08 / SSIM 0.9969 / 锐度比 1.430 / 响度 −16.0 LUFS。

## 九、结论

- **输入侧**：7 个模型阶段 127,941 → 7,602 token（−94.1%），且与片长解耦。
- **规则侧**：三个规则优先阶段 0 次模型调用；问诊/排轴/门禁计数/最小重跑命令全部走确定性代码。
- **质量侧**：G0–G16 全状态（pass 19 · fail 0 · skipped 2；两项 skipped = G14 无判定对象、四道人工签核未签）；
  VMAF 97.08 / SSIM 0.9969 / −16.0 LUFS / 锐度 1.430；
  金帧横/竖屏逐像素通过；同输入 A/B 中 l05/l13 逐字节相同，数字卡两帧的差异即本次修掉的注脚缺陷（§5.2）。
- **可观测**：G16 每次交付都会出现在 `out/QC-REPORT.md` 的「三·五、G16 LLM 成本」专节，
  fail 时给可执行修复建议，skipped 明写「没查」。
