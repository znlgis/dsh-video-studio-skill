## 3.7.0 — 跨项目移植：交付硬判据 / 字幕可读性 / 评审复算 / 并发守卫

> 这一版来自一次「横向盘点」：把 D:\self\code\sp 下 5 个项目（dsh-ffmpeg / dsh-lovideo /
> dsh-montagex / dsh-openfilm / metaontic-video）里被真实用户打出来的判据，挑出本仓缺的 30 项移植过来。
> 原则没变：**只补缺口，不改已有阈值**；每一条都是「原本查不出来 / 原本会静默通过」的那种。
> selfcheck 129 → 138 条，仓库体检仍是 18 项全绿，金帧像素不变。

### 新增 · 交付正确性（防「假绿」）

- **probe_checked / probe_error**：ffprobe 读不出来时 probe() 仍返回 {}（给显示用），但**门禁必须用
  probe_checked()**，它在读不出来时抛错并带出真实原因。以前 qa_report 与拼接段探测都拿 {} 往下推，
  坏文件退化成「没读到 = 没检查」。
- **guard_output**：输出路径不许与任一源文件同一（samefile / (dev,ino) / normcase 三档）。本仓大量
  「同目录同名前缀」产物，out 撞上输入时 ffmpeg 会先截断再读，成片变 0 字节而返回码仍是 0。
- **Deadline**：多步 ffmpeg 流程共享**总**时限（_run 读 ambient 栈顶），mux（2 遍 loudnorm + 2 次探测 + 封装）
  与素材线 assemble 都包进去了。以前每步 900s 各自计时，「每步都没超时、整条链路超时」抓不住。
- **escape_filter_path**：滤镜路径转义（盘符冒号 / [ ] , ; / 单引号）。以前靠「cd 到字幕目录 + 只写文件名」
  绕 Windows 盘符冒号，文件名带这些字符时照样被拆坏。
- **_stderr_brief 统一**：mux 失败也走同一份「末三行」摘要，不再裸 [:800] 截断。

### 新增 · 平台与字幕

- **platforms.py**：抖音 / 视频号 / 小红书 / B 站 / 快手 / generic 的画幅、时长上限、安全区矩阵；
  每条带 source（official_verified / observed / inferred）+ verified_at，**inferred 在 --list 里显式标 ⚠️**；
  未知平台抛错不回落 generic。intake 从题材/补充要求里推断平台（**不加第 9 题**），猜不到就明说「按通用规格」。
- **sublint.py**：字幕可读性四条阈值（单行 ≤16 字 / ≤17 字每秒 / ≥0.83s / ≤7s，竖屏 12 字）+ 拆句不丢字
  + 按字数分配时长。qatext 只查「字压字」、G7 只数条数，「16 个字只有 0.9 秒」两处都查不到。
  render 的 sub 阶段直接跑它并落 work/sub-lint.json（零帧成本）。

### 新增 · 评审与问题生命周期

- **reviewscore.py**：八维固定权重复算总分、阻断问题（CRITICAL/MAJOR 且未 VERIFIED）、**自证一致性**
  （报告自填的 score/passed/blocking 与复算不符即 MISMATCH 且不放行）、warning 答复完整性。
- **issueledger.py**：问题级生命周期台账（上轮 CRITICAL 本轮不许消失 / RESOLVED 必须真改版 / 严重度不可降级）。
- **render --stage review 接入**：有 work/review/REVIEW.json 就复算并落 SCORE.json；有 precheck.json +
  ANSWERS.json 就校验每条 warning 都有人答复（未答复 N 条会写进 R1 明细）。

### 新增 · 流程健壮与可诊断

- **lockfile.py**：跨进程文件锁（原子建锁 + 心跳 + 陈旧判定 + 只删自己的锁）；**render 已接入**：
  同一 work 并发跑会被明确拒绝，不再互相覆盖分块。
- **progress.py / lookrange.py / exec_locate.py**：进度与取消（原子写 + CancelToken + 信号）、
  定向抽帧规划（区间 -> 段内采样点，越界报错）、可执行文件定位（PATH -> 额外目录 -> 登录 shell，带版本回显）。
- **fsguard.py / tools/clean_work.py**：删除三条件守卫（在 roots 内 / 不是 roots 本身 / 无运行中标记）
  + 走回收目录；清理工具默认 dry-run。
- **jianying_check.py**：剪映草稿结构校验（duration 整数微秒 / material_id 必须存在 / target_timerange 整数
  / 媒体路径存在 / 三份 body 一致），把「导出后打不开」提前成本地失败。
- **precheck --out**：机读结果可落盘（下游评审要读 warning 清单）。

### 新增 · 质检加硬（未接进主流程，可单独调用）

- **qa_metrics.py**：黑/白帧占比、闪烁交替计数、冻结时长、跳变、ASL、锐度；三档 ok=True/False/**None**
  （没数据 = 没查）。qa_frames 追加 extended_metrics() 适配层。
- **neglib.py**：跨片近似重复检测（设计骨架 2-gram + Jaccard ≥0.9）+ 26 条负例库（可直接变成 R1 检查项）。

### 新增 · 知识与上下文

- **refindex.py**：references 索引自检（缺标题 / 坏链 / 重号 / 孤儿 / 死数字）。
- **tools/drift_check.py**：文档-代码漂移守卫（文档里的 selfcheck 条数、引用的 scripts/tools/assets 路径必须真实存在；
  反向教训来自 montagex：文档写着 scripts/video/seam-check.sh，全仓不存在）。
- **ctxbudget.py**：评审材料按预算分批，**超限不截断**，返回可恢复的范围指引。
- **capmatrix.py**：能力矩阵（声明 vs 观测分离；inferred 声明必须报 UNVERIFIED_DECLARATION；没探测恒 skipped）。
- **precheck 口播时长粗筛**：汉字 0.25s/字 + 标点 + 拉丁/2.6，超目标 25% 给 warn。**铁律 4 不变**：
  它只在写稿阶段做粗筛，排轴仍以 TTS 实测为唯一真源（提示语里写死这句话）。

### 自检与体检

- selfcheck **129 → 138 条**：130 probe_checked 三态、131 guard_output、132 滤镜路径转义、133 Deadline、
  134 负路径必须失败、135 平台规格、136 字幕可读性、137 评审复算与问题台账、138 输出守卫/跨进程锁/剪映结构。
  全量 **PASS 138 / FAIL 0 / SKIP 0**；仓库体检 **PASS 18 / FAIL 0**；ruff 全绿；drift_check 0 漂移。

## 3.6.0 — Tier 0 静态预检 / 内容级硬判据 / 流程陷阱收口

> 这一版来自一次 4 小时 10 分做出 8 分 48 秒成片的真实会话复盘。片子合格，但**返工占了大半时间**：
> 5 次全量 QA、7 次全片重渲、3 轮独立评审、2 遍五道签核。原因是四类「内容级」缺陷全部**出片后才发现**，
> 而每次发现都意味着「改文案 → 重渲 → 重跑 QA（8–10 分钟）」。
>
> 本版把「发现成本」从分钟级压到秒级，并且**没有放宽任何一条门禁阈值**：
> G9 闪烁阈值、G13 相交判据、G11/G12 通过线全部原样；新增的是「结构上可解释的降级依据」
> 与「写剧本阶段就能拦下的硬判据」。selfcheck 125 → 129 条，仓库体检 18 项全绿，金帧像素不变。

### 新增 · scripts/precheck.py：Tier 0 静态预检（0 帧）

- `precheck.py film.json --design work/design.json`：秒级、不依赖 ffmpeg/PIL/numpy，一条命令跑完出片前能查的全部。
- **复用 filmcheck 的契约判定**（`import filmcheck as FC`，不写第二套规则），再叠三项设计/脚本风险：
  深色主题 + `wipe` 转场（擦边帧会被 G9 判单帧闪烁，实测 4 处误报）、`dip` 时长 < 0.2 s、
  同 `type` 连续 > 3 段（版式同质化，只有独立评审看得出）。
- 没有 `design.json` 时输出 `design_absent` 明说「转场/字幕/暗底三项没查」——`skipped ≠ 通过` 在 T0 也成立。
- 新增 `references/precheck.md`；SKILL.md 加「自检纪律（Tier 0–3）」小节（4 行，常驻 4096 / 4200 token）。

### 新增 · filmcheck 三条内容级判据（此前这些缺陷契约全绿）

- **`statement_too_long`（error）**：`type=statement` 的显示文本超过容量就报错。事故：29 段 statement 的 `text`
  超过 24 字，`_draw_statement` 的 `[:24]` 静默截尾，成片末尾缺字；G13 只查「框相交/越界」，
  **查不到框内被裁**，于是契约 0 error、门禁 0 处压盖。
- **`scene_payload_missing`（error）**：显式声明 `stat/chart/compare/process/quote` 却缺
  `stats/series/sides/steps/quote`——绘制器静默退回大字构图。
- **`dup_big_sub`（warn）**：`big` 与 `sub` 相同，绘制器会跳过中部大字、只在底部字幕带画一次；
  不是错成片，但要解释「为什么大字没出现」。
- 容量**单一真源**：`assets/scenes.py` 的 `STATEMENT_MAX_CHARS = 24` + 纯函数 `display_cap(scene)`；
  filmcheck 用正则从源码读（不 import：那边依赖 PIL），读不到退回 24 并 warn 明说容量是猜的。

### 新增 · qatext 框内裁切检测（G13 补盲区）

- `scan()` 对可判容量的场景检查「想画多少字 vs 实际画多少字」，超限记 **error** → G13 fail。
- 旧版 `scenes.py` 没有 `display_cap` 时记 `skipped` 并写明「没查」，不冒充 0 处压盖。

### 改进 · G9 转场边界降级（不放宽阈值）

- `qa_frames.report(transition_windows=...)`：落在转场窗口内、且 `not expected`、`not at_shot_cut`、
  `agree ≥ 0.60` 的闪烁候选降级为 warning，条数记进 `flicker_transition`，文案点名
  「转场边界（t=…，场景起点…s，dur=…s），非单帧闪烁」。
- `render.py` 的 `st_qa` 从设计计划读 `transition.dur` 生成窗口；用 `inspect.signature` 探测旧版 `qa_frames`，不认就不传。
- `FLICKER_THRESH / FLICKER_AGREE_MIN / FLICKER_RETURN_RATIO` 一字未改（6.0 / 0.60 / 1.6）。

### 改进 · designkit：深色主题不再采到 `wipe`

- `DARK_BG_LUMA = 0.18`：候选阶段把 `wipe` 从深色主题的转场池剔除（生成处排除，不是校验处报错）；
  存量「暗底 + wipe」只 `warn` 不 error——老工程不能被打死。

### 改进 · 流程陷阱收口

- **`make.py` 参数透传**：`auto` / `verify` 新增 `--render-arg`（可重复）、`--jobs`、`--qa-quick`；
  白名单在 argparse **之前**手工摘取（否则 `--render-arg --bogus` 会被报成「expected one argument」，
  白名单提示永远到不了用户眼前）；`--script/--work/--out/--stage/--layout/--batch/--preview` 明确拒绝。
- **`propose.py` 不再静默毁掉手改设计**：`--confirm --force-design` 且现有指纹与候选不同时，先备份
  `work/design.overridden-<时间戳>.json` 并打印路径（本版之前实测把 dip 0.6 打回 wipe 0.2，白跑一轮重渲）；
  `--adopt` 成功后打印 `scriptHash=… designHash=…` 供核对。
- **新增 `seal.py`**：交付前把 `film.mp4 / QC-REPORT.md / work/review/ / film.json / FACTS.md / design.json / gates.json`
  冻结进 `--dest` 并写 `MANIFEST.json`（sha256 + size + mtime + contentHash + runId），`--verify` 复验。
  事故：评审期间 `QC-REPORT.md` 被重写，评审者读到不同版本，一整轮结论作废。

### 自检与体检

- selfcheck **125 → 129 条**：126 三条内容级硬判据（含合法剧本不误报的反证）、127 precheck 三态、
  128 容量单一真源、129 make 透传白名单（Windows 路径不被 shlex 吞）与 seal 冻结复验/篡改检测。
  全量：**PASS 129 / FAIL 0 / SKIP 0**。
- `ci_check` 第 12 项新增反向断言：filmcheck 必须保留 `_statement_cap` 与三个判据 code，precheck 必须复用 filmcheck
  且保留 `dark_wipe` / `type_run` / `design_absent`——规则被删了测试会红。仓库体检 **PASS 18 / FAIL 0**，ruff 全绿。
- `golden_frames.py --check` 三帧像素一致（`scenes_sha1` 变了但画面逐像素不变）。

### 兼容性

- 旧 `film.json` 不会因新判据变红：`statement_too_long` 只查**显式** `type=statement`，`scene_payload_missing` 只查显式声明，
  `dup_big_sub` 只是 warn。仓库夹具仍是 0 error（2 条 `dup_big_sub` warn，属有意演示）。
- `qa_frames.report` 新参数有默认值；`render.py` 对旧版 `qa_frames` 自动退化为不传窗口。
- 深色主题**新采样**不再出 `wipe`，同 seed 的部分设计转场会变（仍 ≥4 种）；存量 design.json 不受影响。


## 3.5.0 — 能力档位路由 / 缓存感知上下文 / G16 成本门禁

> 这一版把「适配 DeepSeek V4.1 Flash」落成三件可验证的事，而不是把模型名换成 flash：
> **能力档位**（阶段只说"要什么档"，配置层解析到实现）、**缓存感知上下文**（稳定前缀 +
> 阶段输入契约 + 账本）、**G16 成本门禁**（advisory，不阻断成片但必须给修复建议）。
> 质量层零改动：G0–G15 / R1 的判据、阈值与接线一条没动，selfcheck 124 条与仓库体检 18 项全绿。

### 新增 · providers/flash.js：能力档位 → 实现的解析层

- 三个档位：`fast`（高频/输入重/输出轻）、`balanced`（中长结构化输出/多模态评审）、
  `quality`（主观终审，默认不自动调用）。
- **代码里没有任何模型名**：映射在 `assets/llm-routing.example.json`（或宿主 config.routing），
  provider 只做解析与校验；出现 api_key/secret/token 类键或 http(s) 字面 endpoint 一律拒绝。
- 插件 config 新增 `routing` 键；**不配时技能正文与 3.4.0 逐字节一致**（向后兼容有测试守着）。

### 新增 · scripts/llmroute.py：稳定前缀 / 路由矩阵 / 成本账本 / G16（纯标准库）

- `--print-routing`（含 `--dry-run`）：每个阶段实际走哪个档、哪个实现、契约多少 token。
- 稳定前缀 `assets/llm-prefix.md`：系统提示 + 不变量 + 输出契约 + 禁止项，逐字节一致（**988 token**）。
- 阶段输入契约 `assets/llm-stage-contracts.json`：11 个阶段各 69–122 token，替代"整篇 reference"。
- 成本账本 `work/llm-cost.jsonl`：`--record <stage> --content-hash <hash> --file stage:<契约> --output-file <产出>`，
  输入 token 按声明文件现算、命中按"前缀是否逐字节相同"推导；`--declare-rule-only` 供纯确定性片声明零调用。
- `--projection`：改造前后输入 token 对照（同口径估算，可复现）。

### 新增 · G16 成本门禁（advisory）

- 判据：可缓存前缀占比 ≥ 80%（结构性）、加权命中率 ≥ 80%（≥2 次调用才判）、
  本应规则处理却调了模型 = fail、总 output 超预算（8000 + 2500/分钟）= fail、
  **本版无记录而只有旧 contentHash 记录** = fail（本版记录齐全时旧记录只记 warning——
  账本 append-only，历史存档不该让每次改稿都判红）。
- **fail 不阻断成片**（`gates.ADVISORY_GATES`，`--strict-gates` 也不升级），但 `out/QC-REPORT.md`
  新增「G16 LLM 成本」专节 + **可执行修复建议**；skipped 仍明写"没查"，不当通过。
- 门槛：`--llm-routing` / `--llm-cache-min` / `--llm-output-budget`。

### 文档 / 自检

- 新增 `docs/COST-AFTER-FLASH.md`：改造前后 token 对照、路由命中、G16 阈值标定、质量不退化证据。
- SKILL.md 新增「成本与路由」一节（8 行，控制在 ~200 token 内）。
- selfcheck **121 → 124 条**：122 路由+advisory 接线+数字卡注脚回归、123 G16 报告修复建议、124 稳定前缀与契约完整性。

### 本轮审查后的修复（3.5.0 内，未升版本号）

> 3.5.0 落地后做了一轮自查 + 独立复审，修掉 5 处「写了但不对」的地方；判据一条没放宽。

- **竖屏数字卡注脚画成整数**（`assets/scenes.py`）：`txt = _fit_size(...)` 把**字号**赋给文本，
  于是注脚行显示 "28"、落定时把「1.00 未命中」整行顶掉。改为 `nsize_fit = ...` 按字号绘制；
  selfcheck 第 122 条加源码级回归（只扫代码行、跳过解释性注释）。
- **`llmroute.py --dry-run` 仍写盘**：`--record` / `--declare-rule-only` 在 dry-run 下照样 append，
  试跑一次就污染 G16 输入。现在 dry-run 只计算不落盘（新增 `dry_run` 参数与用例）。
- **`--gate` 不带 `--content-hash` 时误判**：以前把非空指纹记录一律当旧账判 fail，还把
  「不知道本版指纹」报成「你在用旧账」。现在只做结构判据，并在 detail 明写「旧记录判据未执行」。
- **路由配置加载期校验不全**（`index.js`）：补三档齐全、每档 impl 带 id、stages tier 合法，
  与 `providers/flash.js` 同口径——配置错在 `apply` 就炸，不退到异步注入阶段。
- 删掉 `gates.advisories()`（写了没人调用）与 `_sign = state` 别名；G16 报告节改用统一状态源。

### 第二轮全面复审与修复（3.5.0 内，未升版本号）

> 这一轮把仓库按区域拆给四个只读审计（JS 插件层 / Python 核心 / 媒体与 QA / 素材线与文档），
> 在 Windows + Linux 双平台实测，修掉二十余处「看起来对、实际不对」的地方。判据仍然一条没放宽，
> selfcheck 124 条与仓库体检 18 项全绿。

**静默给出错结果（优先修）**

- **`render.py --stage <拼错的名字>` 退 0 且什么都不跑**：单值路径没有做 `STAGES` 校验，拼错时
  穿过所有分支、最后只打印「门禁汇总 pass 0」并 exit 0（多值路径早就在校验，单值漏了）。
  现在单值与逗号多值共用一份白名单，非法值当场退出并列出合法值。
- **设计改了、`--resume` 仍复用旧 scene 分块**：`_scene_chunk_stamp` 读 `script["_theme_fp"]`，
  而全仓只有读取、**没有任何赋值**，于是配色/字幕样式改动不进指纹，旧段被原样拼接（成片沿用
  旧主题却退 0）。`resolve_style()` 现在把 `fingerprint.full` 注入 `script["_theme_fp"]`。
- **单跑 `--stage score` / `--stage audio` 时设计里的配乐参数不生效**：两者都先算
  `music_plan()`、后 `resolve_style()`，设计里的 `audio.music.mode=off` / `gain_db` / `duck_db`
  还没写进 script 就被判定（`--stage all` 反而正确）。现在先解析设计再判配乐。
- **`footage.py --stage accept,typo` 静默吞掉 typo**：side 阶段（accept/explain）在校验未知阶段
  **之前**提前 return。现在先校验再分流；`cut,typo` 与 `accept,typo` 行为一致。
- **`hybrid.py --stage normalize` 把 limited 段当 full-range**：滤镜写死 `in_range=pc`，于是
  render.py 产出的 limited 图文段黑位被抬到约 30（实测同一源 YAVG 23.88 → 36.51，深色背景发灰）。
  现在省略 `in_range` 交给 swscale 按输入 `color_range` 自动判，只约束 `out_range=tv`。
- **`render.py --help` 直接崩**：`--deterministic` 的 help 串里裸写 `+22%/帧`，argparse 二次格式化
  时抛 `ValueError: unsupported format character`。改成 `%%`；`studio.py render --help` 一并恢复。
- **多 stage 重入丢掉数值 0 的开关**：`--stage qa,cues --llm-cache-min 0` 在子进程里被当默认值
  0.80 判 G16。现在只跳 `None/False/空串`，数值 0 原样透传。

**门禁/诊断口径**

- **`pyproject.toml` 的断言条数停在 116**（实际 124），且它不在任何门禁的扫描范围内。
  已对齐 124，并把 `pyproject.toml` 纳入 `ci_check` 第 14 项的文档清单。
- **`providers/flash.js` / `index.js` 的 costGate 校验缺失**：`cacheHitMin: "high"` 会放行并让注入块
  打印「≥ NaN%」，而 `llmroute.py` 是直接报错的。现在两层都按同一口径校验未知键/类型/越界；
  `index.js` 同时补 `stages` 必须是对象。
- **注入块把 `--require-proposal` 说成 `--stage qa` 的一部分**：它只在 `--stage all` / `frames` 生效。
  文案改为「出片时加，交付前另跑 `--stage qa --strict-gates`」。
- **注入块没说清执行侧读哪份路由**：`config.routing` 只渲染成正文，`llmroute.py` 仍读
  `--routing` > `LLM_ROUTING_JSON` > 示例文件。现在明写这条链路与同步命令。
- **`diagnose()` 的 orphanRefs 用裸子串匹配**：正文出现「audio」就以为 `references/audio.md`
  被引用，导致漏报。改为词边界匹配；`--human` 也补上这类条目。

**边界与稳健性**

- **`beatgrid.analyze_samples(x, sr=0)` 抛裸 `ZeroDivisionError`**：公开纯函数按 `ok/why`
  失败路径返回「采样率非法」，不再甩栈。
- **`critic` 把竖屏单帧当联系表**：判据写死 `1.6 ≤ w/h ≤ 2.2`，1080×1920 被当成多帧拼图，
  「文字压出安全区」在竖屏候选上永远不判分（同内容横屏 49 分、竖屏 71 分）。现在竖屏单帧也认。
- **两处裸 `subprocess.run` 无超时**（GIF 生成、review 抽帧）：坏输入会让管线无限挂起，现在
  分别设 300 s / 120 s 并给可读错误。
- **`footage._load_tts` 对畸形 `tts.json` 抛 `TypeError`**：改为指名「顶层必须是数组 / 第几项缺 id、dur」。
- **`--stage edl` 默认只告警不阻断却不说明**：补一行「未加 `--strict-edl`，本次不阻断」，
  `references/footage.md` 也补上 `--strict-edl` 的用法与口径。

**文档 / CI / 自检**

- **`references/` 内 12 处链接写成 `references/x.md`**：在 GitHub/编辑器里会被解析成
  `references/references/x.md`（`ci_check` 因候选含 `SKILL/rel` 而没红）。全部改为同目录相对名。
- **`stagewatch` 把 `frames` 的 inputs 写成 `audio.wav`/`cues.json`**：画面并不读这两个产物，
  重跑声音后 `--stage frames --strict-stale` 会误判过时并提示 `rm -rf segments`（与逐段复用相反）。
  收窄为 `timeline.json`，提示改为 `--resume`（必要时才 `--reset-segments`）。
- **CI 的 Windows advisory job 只装 numpy/Pillow/opencv**：selfcheck 第 47 条（edge-tts 依赖漂移）
  在 Windows 侧**永远 skip**，与文件头注释自相矛盾。改为按 `requirements.txt` 装。
- **`ci.yml` 头部注释与 `pyproject` 注释的数字漂移**：job 数、覆盖清单、「116 条」一并校正。
- **`README.en.md` 明确覆盖范围**：它只覆盖主管线，素材线 / hybrid / G16 / 评审包 / 剪辑交接
  以中文版为准（此前没有这句，读者会以为英文版等价）。
- **`sfx-design.md` 的真峰值精度声明与实测不符**：近 Nyquist 纯音最多低估约 0.8 dB（宽带内容仍在
  ≤0.05 dB）。文档改为如实描述，并说明母带 -1 dBTP 的余量足以吸收。

### 第三轮优化：以「最少 token 做出最好成片」为唯一目标（3.5.0 内，未升版本号）

> 宗旨落成三条可验证的规则：**常驻少付钱**（SKILL.md 有预算门禁）、**每步少往返**（`make.py` 一条命令）、
> **少读文档多靠脚本**（确定性判断从文档搬进代码）。实测：常驻 **10,963 → 3,834 token（−65%）**、
> 插件注入的技能正文 **22,855 → 7,951 字符**，主路径 **20+ 条命令 → 4 条**（`auto` 正常路径只回 5 行），
> 且质量门禁一条没放宽（selfcheck **125 条**与仓库体检 18 项全绿、金帧像素不变）。

**1) 新增 `scripts/make.py`：低 token 编排器（推荐主路径）**

- `next`（只读）：按 `film.json` / `work/` / `out/` 的产物判断"现在到哪一步"，打印**唯一**该跑的命令；
  `--json` 给 agent 直接消费（省掉一轮日志解析）。
- `auto`：问诊 → 提案 → 停（exit 2，打印下一条命令）→ `--candidate A` 确认 → 出片 → 质检；
  正常路径只回 5~10 行（门禁汇总 + skipped 点名 + 报告路径）。
- `new` / `verify` / `fix` / `report`：生成剧本骨架 / 只跑质检 / 最小重跑命令 / 交付摘要。
- **只转发**给 `intake/propose/render`，不改它们的行为；子进程日志全落 `work/logs/`，失败才贴尾巴。
- 自检新增第 **125** 条守着它：next 指错路、失败摘要把 skipped 混进 fail 都会红。

**2) SKILL.md 从 22,954 字符压到 7,857（常驻 10,963 → 3,834 token）**

- 删掉与 references 重复的：八阶段大表、门禁阈值清单、常见故障表、逐 stage 命令块、film.json 示例（改为 `make.py new`）。
- 保留全部 25 篇 reference 的"何时读"指针（一行一篇）+ 14 条铁律 + 一条命令路径。
- 新增体积意识：最重的三篇 reference（frame-qa ~14k / audio ~10k / delivery-gates ~9k）比整个常驻 SKILL.md 还大，
  所以"先 `--budget` 看账、只挑一篇读"写进了目录开头。

**3) 常驻预算变成 CI 门禁（ci_check 第 11 项）**

- `SKILL.md`（正文 + frontmatter）常驻 token 超过 **4200** 直接红，报错里给"下沉到 references 或交给脚本默认值"的方向。
- 当前实测 **约 3,830 / 4,200**（留 ~10% 余量）；cookbook：这一项错了不是让你删内容，是让你把内容搬到该在的地方。

**4) `llmroute.py --budget`：把"这次会话要花多少上下文"变成可查的账**

```
常驻 SKILL.md  3,834 token（正文 3,610 + frontmatter 224）
稳定前缀         988 token
阶段契约合计   1,020 token（11 个阶段）
固定成本合计   5,577 token
最重 reference：frame-qa 14,113、audio 10,220、delivery-gates 8,708
读法：按需读一篇（最重那篇 ≈ 常驻的 395%），别一次全读
```

**5) 删除无用代码 / 简化重复流程（同轮）**

- **删 `scripts/studio.py`（127 行门面）**：`make.py next` 已经承担了"记不住入口时该敲什么"，
  两套入口并存只会让文档、诊断与 token 预算各多一份；`critic/lint/matchstyle/contract` 这些低频动作
  直调脚本（--help 仍是最全说明书）。
- **删 `providers/flash.js` 的三个死导出**（`apply` / `resolve` / `name`）：全仓零调用，
  等宿主 `ctx.llmRouting` seam（0.2.2-rc.5 的 asar 里不存在）的"预留"就是没人跑的代码。
- **删 7 处已无引用的常量/私有函数**（render 的 `st_style`、`_atomic_json_retry`；filmkit 的
  `SUB_MAX_HOLD`、`MUSIC_PLANS`；intake 的 `_default_answers`；reviewpacket 的 `CHECK_BOX`；
  qavmaf 的 `FRAME_COUNT_TOL`；footageqa 三个旧 F2/F3 阈值常量）——都是"定义了但没人读"或
  "旧算法遗留"，删前逐个 grep 过引用数为 0，跑完 selfcheck/金帧无变化。
- **`make.py auto` 默认走快速档**：全量 VMAF（130–180 s）+ ASR（≈40 s）只有交付前才有意义，
  迭代期默认跳过；交付加 `--full` 或 `verify --strict --full-qa` 补回。输出会明写"快速档"，
  避免把迭代片误当交付片。

**6) 文档主路径统一**

- README / README.en / SKILL.md 的最短路径都改成 `make.py` 四步（原分步命令折叠进 `<details>` 或挪到中文蹭参考）。
- `studio.py` 门面加 `make` 子命令；`script-index.md` 补 `make.py` 一行。
- 修正 `studio.py` 里"14 个 stage"的旧数字（实际 17）。

### 第四轮全面审查：删除重复实现、补齐编排契约（3.5.0 内，未升版本号）

> 这轮盯的是"删完之后对不对"：上一轮删了 200+ 行，这一轮把**新写的 make.py** 与**重复的
> stdio/画布前置逻辑**查到底。判据仍是"没证据不写"，全部改动跑过 selfcheck 125 / ci_check 18 /
> 金帧 / 插件入口 / 素材线自检。

**1) `make.py` 的编排契约补齐（低 token 主路径不能靠猜）**

- **问诊 JSON 解析**：`_first_json_line` 只认"整行一个 {...}"，而 `intake --questions --json`
  是多行输出 → 永远解析失败，把"还没问诊"错报成"[intake --questions] 失败（退出码 0）"。
  改为 `raw_decode` 扫描，并从 `work/gates.json` 取 skipped 明细（只加 `--strict-gates` 时
  stdout 才逐条列出，默认只有一句"有 N 项没执行"——那条分支以前永远不生效）。
- **`--json` 的 stdout 只留 JSON**：缺问诊/缺候选两个"需要人"的分支以前打人类文本，
  agent 按退出码判断会把"要用户答题"当失败重试。现在两处都输出
  `{"ok":false,"need":"intake|confirm",...}` 且返回 2，人类提示走 stderr。
- **next 不再把诊断文本当题材**：问诊 `ready/partial` 时，旧实现把"答完了，还没 --finalize"
  拼进 `--brief` ——照抄一句就把 intake 的 `topic` 写坏（实测把正确答案改掉）。现在按状态
  给**占位**命令或 `--finalize` 提示。
- **产线路由**：问诊选 `footage`/`hybrid` 时，auto 不再把人骗进 propose→render，而是打印
  对应脚本的完整命令并退 2（只转发，不改语义）。
- **竖屏**：从 `film.json` 的 `video` 块推 `--layout portrait` 并透传给 propose / render
  （以前竖屏片在 auto 上必挂在"宽高比不符"）。
- **状态机补三种真实情形**：`repair`（成片+QC 在、work/ 缺 timeline，指到重建命令而不是重渲）、
  `done`（五道签核齐且内容指纹一致）、旧签核在内容变化后**必须失效**（回 review）。
- **其余**：`fix` 不再写盘（next/fix/report 的只读承诺）；日志跟随 `--work`；
  `propose --confirm` 补 `--script`（否则 --script 指别处时"剧本改了"的 stale 保护静默失效）。

**2) 27 份重复实现收拢成两个模块**

- **新增 `scripts/stdio_setup.py`**：`reconfigure(encoding=...)` 以前抄了 27 份，且**口径分三种**
  （7 处不判 isatty → 会改掉用户真终端编码；2 处漏 `errors="replace"` → 遇不支持字符直接崩）。
  现在唯一实现：非 tty 才切、带 replace；21 个入口改成一行委托。ci_check 第 5 项新增判据：
  再有"不判 isatty / 漏 errors=replace"的 reconfigure 直接红（AST 按函数定位，不误报字符串）。
- **新增 `scripts/_bootstrap.py`**：`early_layout` 抄了 4 份（render/filmcheck/preflight/propose），
  其中 3 份**没有白名单校验** —— `--layout bogus` 会先灌进环境变量，让 filmkit 在 import 期抛
  traceback，argparse 的 choices 报错永远到不了用户眼前。现在一份实现 + 4 个薄包装。

**3) 兑现"删掉没人跑的代码"**

- 上一轮 CHANGELOG 声称删了 `render._atomic_json_retry`，实际漏删（审计抓到的"文档与代码不一致"）——
  本轮真删。
- 再删 15 个零引用符号：`_stylekit`×2、`clear_text_cache`、`trim_silence_edges`、
  `scenes_anchors`、`beat_at`/`bar_at`/`nearest_beat`、`midpoint`、`is_still`、
  `merge_segments`、`marks_for_scenes`、`_row_edge_energy`、`_str_cores`、`PY`、
  `FRAME_COUNT_TOL`、`WM_STILLNESS_MIN`、`DEFAULT_OUT_OFFSET_FRAMES`，以及 `_reset_ffmpeg_cache`。
  逐个 grep 全仓（含 assets/docs）确认零引用后才删，删完 selfcheck/金帧/素材线全绿。

**4) 文档与契约**

- `make.py` 的 `_gate_summary` 以前按 `gates.json` 的 `gates` 键读 skipped（真实结构是
  `items[]`），于是"没执行（不等于通过）"一行**从未出现过**；且默认模式下 stdout 只有一句汇总。
  现在从同一次运行的 `QC-REPORT.md` 表格取明细，并按汇总数截断/补差额——既不漏报也不虚报。

- `SKILL.md` 的素材线命令写成位置参数（`footage.py footage.json`，argparse 只认 `--footage`）——
  照抄必报错，已修；`--batch` 的"首错全停"与实现相反（实际是"预检不过一条都不跑，开跑后单条
  失败不阻断"），已改。
- `script-index` 的 footage "10 个 stage" → 12；`_ALL_ORDER` 的 score/beats 顺序与真实 dispatch
  相反（正是历史上修过的 G14 慢一轮 bug 的形态），已对齐并在用例里钉住。
- `footage.json` 的 `kind` / `subtitle.family` enum 以前只写在 schema 里、运行期不校验
  （写错族名 filmkit 静默退 sans）——`load_footage` 现在 fail-closed 校验。
- `CUE_ALIASES` 两张表注释自称"两边一致"实际已漂移：改注释为"sfxkit 为准"，并加断言
  同键同目标。

## 3.4.0 — 场景级增量渲染 / 形态 1 一键编排 / 快速 QA / 中部标签

> 接 3.3.1 的复盘（`docs/COST-REVIEW-2026-11-30.md` 第六节「未做」）。这一版把那次留下的一次性
> 等待（改一行文案要重渲 9767 帧 ≈ 100 s）压到**秒级**，并补上形态 1 一直缺的编排入口。

### P1-2 · 分块模型改成「一段一块」，改一句只重渲该段

- 旧行为：分块是固定 N 帧一整块，指纹覆盖**整份** timeline + script + scenes.py。
  改任意一句，全部块失效 —— 24 核 `--jobs 4` 也要重渲 9767 帧约 100 s。
- 新行为（默认）：`_scene_frame_bounds()` 按 `tl.scenes[].start/end` 取整切块，一段一文件；
  `_scene_chunk_stamp()` 的指纹**只含这一段自己的输入**（本段 scene 字段、f0/f1、fps、
  总帧数、scenes.py 指纹、crf/preset/engine）。改一段的卡片文字只重渲那一段。
- 实测（27 段 9767 帧 / 325 s）：全量 72 s → 只改一段时**1 段重渲 + 4 s 跳过检查 → 9.1 s 完成**
  （`rerun 段 3089-3376（本段内容变了）`，`段完成 1/1  5s`）。
- 正确性：跨段连续动效走 `t_global`/绝对帧号，而 f0 与 fps 都在指纹里，所以"本段起点变了"
  必然导致该段失效，不会复用错位帧。A/B 逐帧对比（scene 模式 vs 旧 chunk 模式，11 个采样点，
  含段边界）MAE ≤ 1.6/255，属编码噪声级。
- 回退：`--frame-chunks`（或 film.json 写 `chunk_mode: "chunk"` / 给 `chunk_frames`）回到旧行为。
- `--reset-segments`：计划变化时不再让你手动 `rm -rf work/segments`。

### P1-3 · 新增 `scripts/hybrid.py`：形态 1（素材段 + 图文段）一键出片

- 旧行为：intake 只打印两条命令 + 一句"再 ffmpeg concat"。手拼要自己统一三件事，
  本片实测在这上面花了约 22 分钟、产出 6 个中间 mp4：
  ① 像素格式（素材段常 yuvj420p full-range vs 图文段 yuv420p limited，copy 拼接会偏色）；
  ② 时基（copy 后 `avg_frame_rate` 变成 `28925440/964183` 这种怪值）；
  ③ 音频参数（段各自生成，码率/声道不一致就拼不上）。
- 新链路：`footage.py --stage all` → `render.py --stage all` → 片尾卡（可选 PNG → 静音段）
  → 统一规格（`in_range=pc:out_range=tv` + fps=30 + aac 192k/48k/立体声）→ `filmkit.concat_segments`
  → 拷到 `--out`，并校验"拼接时长 == 分段之和"（差 >0.5 s 直接失败）。
- 无音轨的分段（例如 `--stage frames` 的 silent.mp4）会自动补等长静音轨，让 `-c copy` 能走通
  （不补的话 filmkit 会判参数不一致、降级成 crf20 重编码，多一次有损）。
- `--stage` 支持 all / 单段 / 逗号分隔（改了台词只跑 `graphic,normalize,concat`）。
- intake 形态 1 的"下一步"已改为直接给 hybrid.py 命令。

### P1-4 · `--qa-quick` / `--no-asr`：迭代期别被 VMAF/ASR 拖住

- 旧行为：`--stage qa` 固定跑 G11 VMAF（130–180 s）+ G12 ASR（42 s），一轮 210–273 s。
- 新行为：`--qa-quick` 跳过这两项（G11 记 skipped 并写明 `--vmaf off`、G12 写明
  "本次显式跳过…交付前请重跑完整 qa"），其余门禁照跑。实测同一片 210 s → **53.8 s**。
- `--no-asr` 只跳 ASR、保留 VMAF。交付前的完整 qa 仍是凭据（skipped ≠ 通过）。

### P2-1 · `midcap`：卡片中部标签不再和底部字幕同句

- 事故：中上部标签与底部字幕以前都取 `sub`，于是每段"同一短句出现两遍"（独立评审列为阻断：
  "字幕带被标签占用，旁白原句没上屏"）。
- 新字段 `lines[].midcap`：写了就画中部，`sub` 仍走底部字幕带；**不写则回退 `sub`**
（老剧本逐像素不变）。已进 film schema 与 filmcheck 的 LINE_SPEC。

### P2-2 · filmcheck 增加章节号单调 lint

- 事故：为了让"顺带三条"排在收尾前插行，chapter 写成 06 → 08 → 07，契约全绿、渲染也过，
  成片角标却跳号（独立评审一眼看出）。
- 新判据：`chapter` 首位数必须非降序，倒退记 WARN 并说明"插行时把后面的章节号一起顺延"。

### 其它

- `--jobs` 默认自动、`--cost` 默认开（3.3.1 已落地，本版把文档/帮助文本补齐到一致口径）。
## 3.3.1 — 复盘 3 小时出 6 分钟片：三条 P0 静默错误 + 迭代速度

> 样本：一部 6 分 17 秒的新闻盘点片（hybrid 形态 1：素材段 39s + 图文段 326s + 来源卡 12s），
> 从选题到签核用掉 **3 小时 17 分**；机器真正干活约 45 分钟，其余是返工与等待。
> 逐条复盘见 `docs/COST-REVIEW-2026-11-30.md`。这三条都不是"操作者手误"，
> 而是工具在**该拦的时候没拦**、在**该按主题判的时候自己写死了阈值**。

### P0-1 · `propose.py --confirm` 会无声覆盖手改过的 design.json

- 事故：先用 `--adopt` 把提亮后的调色板重新绑成 confirmed（adopt 的文档自己写着
  "重跑会把他刚改的东西覆盖掉"），随后为了绑剧本指纹又跑了一次
  `--confirm --candidate C` —— 候选设计整份写回 `work/design.json`，
  提亮过的配色被打回原始暗色板。成片亮度从 0.077 掉到 0.043，
  帧级深检的空窗判据整片报 7 段 FAIL，白跑一轮全量渲染。
- 修法：`confirm()` 在写 `work/design.json` 之前比对
  `designkit.design_fingerprint(现有 design.json)` 与 `proposal.json` 里确认时的
  `designHash`；不一致就 `SystemExit`，并给两条出路——
  只重绑剧本指纹用 `--adopt --script`，确认要丢弃手改用 `--force-design`。
- 影响面：CLI 没有 `--force-design` 的老调用**行为改变**（以前静默覆盖，现在报错）。
  这是有意的 fail-closed：静默覆盖丢的是用户手写的外观。

### P0-2 · `--stage review` 按"文件在不在"复用验收帧，成片换了也照用

- 事故：帧名是 `<段号>_<id>_<enter|settle>_<秒数>.png`。改章节号、改卡片文案都不改秒数，
  文件名不变，旧实现 `if os.path.exists(p): continue` 直接复用 ——
  于是评审包里 54 帧全是上一版的画面（帧 mtime 09:23，被评审的 mp4 是 10:17 那版）。
  独立评审者照着错帧写出"帧与段错位"的阻断项，整轮评审作废。
- 修法：抽帧前把 `(mp4 绝对路径, size, mtime)` 写进 `work/review/_source.json`；
  与上次不一致就清空 `frames/` 重抽，并打印"成片变了…作废旧验收帧"。
  一致时打印"复用验收帧（成片未变）"。

### P0-3 · 帧级深检的空窗阈值写死 0.045，不用主题声明的值

- 事故：`designkit` 对暗色主题推导 `qa.luma_max = 0.030` 并写进主题，QC 报告也照它印
  "空窗阈值 luma_max=0.030"；但真正判空窗的 `qa_frames.report()` 用的是模块常量
  `BLACK_LUMA_MAX = 0.045`。**同一份报告里两个口径**：暗底片逐帧均值 0.039–0.053，
  被 0.045 判成"画面空窗"，逼着人把整片提亮重渲（本片为此改了两轮调色板）。
- 修法：`report()` 新增 `luma_max=None` 参数（默认保持 0.045，向后兼容），
  `render._qa_deep` 从主题取 `qa.luma_max` 传进去，并在报告里打印**实际使用的**阈值。
  超窗判据从"绝对暗"变成"相对主题的暗"。

### P1 · 迭代速度（与本片耗时直接相关）

- `--stage` 支持逗号分隔多值（`--stage tts,layout`），与 `footage.py` 口径一致；
  实现是**按依赖顺序逐个重入本命令**，保留每阶段自己的收尾与退出码语义。
- `--jobs` 默认从 1 改为自动（`min(4, max(1, cpu//2))`）：本片 24 核实测 9767 帧
  单进程要 8 分钟级，4 进程 80–125 秒。
- `--cost` 改为默认开启（新开关 `--no-cost` 关闭）：`work/cost.jsonl` 是事后归因的唯一依据，
  以前默认不写，复盘时只能凭感觉估。

### 未做

- 场景对齐分块（改一句只重渲该段）：收益最大但改动横跨 `_frames_plan_stamp` 与拼接校验，
  需 A/B 逐帧一致回归，放到下一版。
- 形态 1（素材段 + 图文段拼接）的一键编排 `hybrid.py`：本片手工统一 pix_fmt/时基/音频码率
  花了约 22 分钟，是下一个高价值缺口。

## 3.3.0 — 全面复审：发布包混入本地产物 / 检查器三处假绿 / G14 判据基本不生效 / ffmpeg 无超时

> 一次全面审查（三路只读审计 + 全量自检 + 端到端冒烟：intake → propose → confirm → stills 真跑通）。
> 基线是「ci_check 18/18 + selfcheck 116/116 + ruff 全绿」，所以下面每条都不是"补测试"，
> 而是"现有的绿是假的"。断言总数不变（116 条），新判据折进对应条目，避免数字漂移。

### P0 · 发布包会混进本地产物

**1. `skills/video-studio/scripts/out/QC-REPORT.md` 被打进 npm 包**

- 事故：`npm pack --dry-run` 的 116 个文件里有一个**未被 git 跟踪**的产物（`render.py --stage qa`
  的输出，已被 `.gitignore` 忽略），而打包检查不但不拦，反而把它算成"必须进包"。
- 根因：`files` 收的是整目录；`t_pack` 的垃圾规则只认相对仓库根的 `out/` 前缀，认不出
  `skills/**/out/`；派生检查"磁盘上有就必须进包"把它反向合法化。
- 修法：`package.json` 加 `!skills/**/out`、`!skills/**/work`；`t_pack` 增加**反向不变量**
  "包内每个文件都必须被 git 跟踪"（用 `git ls-files` 实取，git 不可用时如实记"未核"而不是通过）；
  删掉工作树里那份残留产物。

### P1 · 检查器自己假绿

**2. 第 15 项没有 `return`：只有 assert、没有证据，照样记 PASS**

- 修法：`check()` 现在把**空 detail 当失败**（"没查"不能变"通过"）；第 15 项补真正的一行证据。
  顺带修掉同函数里一条恒真断言（`"GATES=[" in _gates`，而 `_gates` 就是从 `"GATES = ["` 切出来的）——
  改成用正则取整段注册表再断言 F8/F9 在表内。

**3. 断言条数检查对 Markdown 加粗失明：README 写着「**108 条**断言」而 CASES 已是 116**

- 根因：`条`与`断言`之间被 `**` 隔开，claim 正则不命中；该行又没有 selfcheck/自检/回归字样，
  上下文兜底也不命中——一条过时数字就这样静默存活。
- 修法：匹配前先剥掉 `**`/`__`/`*`/反引号（`_strip_emphasis`），再把 README 改回 116。

**4. `docs/compatibility.md` 是生成物，但没人核它属于哪一版**

- 事故：包已是 3.2.0，报告还写着生成器 3.1.0（本次重新生成时当场复现，4 处同时变）。
- 修法：`ci_check` 第 3 项加一条廉价断言——报告里的「生成器版本」必须等于 `package.json` 的 version；
  `compat_report.mjs` 去掉 `shell:true`（DEP0190：带 args 时参数不被转义）与写死的「仓库体检 18 项」
  （改成从本轮 ci_check 汇总行解析，解析不到就不写数字），并依次探测 `PYTHON` / `python3` / `python`。

**5. 必需依赖 edge-tts 从不在 CI 安装，第 47 条依赖漂移体检永远 SKIP**

- 事故：`requirements.txt` 与 README 都把 edge-tts 列为必需，但 CI 只装 numpy/Pillow/cv2/scipy；
  `t_dependency_drift` 在 import 失败时返回 skip，而 selfcheck 的退出码只看 FAIL——
  于是"上游改 `Communicate(boundary=...)` → 词级时间戳静默退化"这条风险从未被 CI 覆盖。
- 修法：skill job 改成 `pip install -r skills/video-studio/requirements.txt`（+ scipy）。

### P1 · 运行时真缺陷

**6. G14（卡点门禁）的两条路径都不判真正要判的东西**

- 事故 A：判的是"有没有 music.wav"而不是"有没有 beat:/bar: 锚点"。走 score 路线的片都有
  `work/music.wav`，但没写卡点锚点时 G14 没有判定对象；旧实现一路往下判 `fail`（"有音乐但
  beat_data.json 不存在"），把"没查"写成"查了没过"——单跑 `--stage qa` 必然踩。
- 事故 B：`bar:` 锚点的容差是 **8 秒**硬编码，而写入端 `filmkit.cue_time` 会把声明里的偏移
  （如 `bar:3+0.1`）算进落点：这类 cue 只差 0.1s，永远落不进 8s 容差；真的偏 5 秒也照样 pass。
  同一函数里 `beat:` 的容差却是 1 帧，两条判据差 240 倍。
- 修法：先读 `cues.json` 统计锚点——没有锚点记 skipped 并写明"非卡点片"；有锚点才要求网格，
  然后**复用同一个 `filmkit.cue_time` 复算声明落点**，容差统一 1 帧。

**7. ASR 回读：没有可对照文本时算出 recall=0 并判 fail**

- `_judge` 是公开纯函数（自检与 `--asr-json` 离线回放都直接调），`tot_ref==0` 时旧代码
  `recall = 0.0` → 低于 fail 线 → 结论"成片旁白与剧本不一致"：把上游数据问题（原稿只剩标点）
  说成成片缺陷。修法：`tot_ref<=0` 记 `skipped` 并写明"没有可对照文本"，与 `report()` 同口径。

**8. ffmpeg/ffprobe 调用没有超时：一个半截素材就能让整条渲染永久挂住**

- 素材线的源来自网络下载，而 `filmkit._run` 是整条链路唯一没有上限的外部依赖（webengine 侧
  早就有 300s）。修法：`_run` 默认 900s 上限（`FILMKIT_FFMPEG_TIMEOUT` 可覆盖），超时转成
  `RuntimeError` 走既有领域错误出口，而不是把 `TimeoutExpired` 漏给调用方。

### P2 · 边角

**9. G7 读 `sub.srt` 不关句柄**：Windows 上杀软扫描窗口里可能短暂锁文件，紧接着写 QC 报告
   会偶发 `PermissionError`，被记成"报告写入失败"。改成 `with open(...)`。

**10. G8 对 `black_segments` 直接 `int()`**：那是**读第三方产物**（qa_frames 报告），旧版本或手改成
   `"0 段"` 时会整条 `st_qa` 崩掉——本该记"判不了"。改成先容错解析，解析不了记 skipped。

**11. `stylekit.py` 只给 stdout 切了 UTF-8**：而它的中文提示全走 stderr，Windows 管道下仍会乱码。
   （同类问题 3.2.0 修过四个入口，这是漏网的一个。）

**12. `node --check` 只查 `.js`**：`tools/*.mjs`（含无任何 job 执行的 `compat_report.mjs`）不在语法检查里。

**13. `pyproject.toml` 里配了 mypy 与 pytest，但没有任何 job 执行它们**：mypy 声明 `python_version='3.9'`
   当前 mypy 已不支持；pytest 的 `testpaths=['tests']` 指向不存在的目录（实测只报 warning、收集 0 个用例）。
   按本仓库"配置存在却不执行比没有更糟"的立场删除，并钉住 ruff 版本（`required-version`），
   避免本地/CI 用不同 ruff 得出不同结论。

### P2 · 文档与代码口径（审计发现的"文档承诺了、代码里没有"）

**14. README 写着渲染器有 `--deterministic`，但 `render.py` 根本没有这个开关**

- 事故：`--engine web` 的确定性只有环境变量 `WEBENGINE_DETERMINISTIC=1` 一条路；照 README 给
  `render.py` 传 `--deterministic` 会直接 argparse 报错。
- 修法：`render.py` 新增 `--deterministic`，一路透传到 `st_frames` / `_st_frames_web` →
  `webengine.render_full(deterministic=...)`，`cues` 阶段的页面导出（`export_cues`）也走同一开关
  ——同一份页面导出的时间点必须与帧渲染同口径。

**15. 英文入口页的断言数停在 108，且校验器抓不到**

- `README.en.md` 两处写着 108 assertions（中文版与 CASES 都是 116）。根因：英文正则要求
  `N self-check assertions` 连写，`(**108** assertions)` 既不连写又被强调符隔开。
- 修法：剥强调符后按 `N assertions` 匹配（只在该行讲 self-check/assertion 时才认），改回 116。

**16. 素材线口径一份文档内部打架（10 vs 12 个 stage、F1–F8 vs F1–F9）**

- `references/script-index.md` 写 "10 个 stage…F1–F8"，同文件另一行与 SKILL/README 都写 12 个/F1–F9；
  `ci.yml` 三处注释同样停在 F1–F8，另有一处写"16 项汇总"（实际 18 项）。全部按代码对齐。

**17. 门禁清单少列 G14/G15/R1，G13 的指针指到了一页没有 G13 的文档**

- README 中英的"五道新闸"停在 G13；`SKILL.md` 把 G13 指到 `delivery-gates.md`，而那一页自述
  只讲 G0/G10–G12（G13 真身在 `frame-qa.md` 与 `qatext.py`）；`quality-gates.md` 的记法停在 G4–G13。
- 修法：中英 README 列全 G0/G10–G15 + R1；SKILL 把 G13 指到 frame-qa.md；quality-gates 与
  delivery-gates 的标题/导语按**实际覆盖范围**重写（delivery-gates 现在如实列出 G0/G11/G12/G14/G15/R1）。

**18. 插件页（`locale/*.json`）与 `SKILL.md` 的 25 条故障速查数字过期**

- 插件页描述仍是单产线（"用代码从零生成"），与两产线现状不符；SKILL 写"完整 22 条"，实际 25 条。

**19. CI 的 Actions 停在 v4/v5，每轮都报 Node.js 20 弃用注解**

- 已升到 `checkout@v7` / `setup-python@v7` / `setup-node@v7`。升级前先在临时分支用
  `workflow_dispatch` 真跑了一轮完整 CI（6/6 job 全绿，含 py39 与 Windows advisory）再合入，
  避免把"猜它能跑"直接推上 main。

### 验证

- `python tools/ci_check.py -v` → 18/18；`python skills/video-studio/scripts/selfcheck.py` → 116/116；
- `python -m ruff check .` → 全绿；`npm pack --dry-run` → 无 out/work 产物；
- 各模块 `--selftest`（sfxkit 16 / scorekit 19 / qa_frames 22 / musicgen 26 / qaasr 15 / qavmaf 11 /
  webengine 36）与产线自检（footage 16 / matchstyle 5 / audio_similarity --strict / 无 scipy 兜底）全绿；
- 端到端：`intake --finalize → propose → --confirm → render --stage stills` 真跑出设计、时间轴与 2 张静帧（31.93s / 958 帧 / 4 段）；
- 实测 G14 四态：无锚点→skipped、有锚点无网格→fail、网格好+锚点对→pass、锚点偏 200ms→fail（旧 8 秒容差会放过最后一种）。

## 3.2.0 — 素材线实测复审：日志乱码 / 静帧死图 / 门禁永远 skipped / 改一镜跑全片

> 全部来自一次真实出片会话（12 分 35 秒 / 178 镜 / 55 个 Commons 素材源 / 1920x1080@30）。
> 没有新玩法，只修这次真踩到的坑，并把「没查」和「通过」分清楚。

### P0 · 会静默出错或白干活

**1. 素材线日志重定向到文件后整段乱码（cp936）**

- 事故：`--stage all > run.log` 跑完 568s，日志里所有中文都是乱码，只能靠 `grep -E "^\[F"` 猜结论——
  而这正是"出了事故要复盘"最需要日志的那一刻。
- 根因：所有 `log()` 走 stderr，而 `footage.py` / `jianying.py` / `sfxkit.py` / `shotcards.py`
  没有 `_setup_stdio()`（render.py / filmcheck.py / estimate.py 都有）。
- 修法：四个入口补 `_setup_stdio()`（isatty 时不动终端编码）；`webengine._setup_stdout` 扩到 stderr。

**2. `--stage probe` 在全源缺失时返回 0**

- 事故：56 个源漏了 22 个，probe 打印 `[missing]` 后照写"全部完成"，exit 0。
- 修法：全缺时 `SystemExit`（连"素材能不能用"都答不了，不能报成功）；部分缺记 warn 留给 fetch 拦。

**3. 图片源是"死图"：一张图铺满 3–7 秒完全不动**

- 事故：178 镜里大量静帧，最长那镜 6.8s 画面零变化，违反"每 3–6 秒要有视觉变化"。
- 修法：新增 `treatment.motion`（`in` / `out` / `pan-left|right|up|down`，`from`/`to` 为 zoom 倍数），
  只对图片源生效，按**本镜帧数**推进（同镜重渲必然同结果）。平移强制 zoom 1.12 余量——
  zoom=1.0 时 `iw-iw/zoom=0`，画面一点都不动（实测首末帧 0 像素差异）。
  没给帧数（抽帧预览）时**不加**运动，宁可不动也不动错。

**4. 全片一套 treatment，混分辨率素材必被误裁**

- 修法：新增 `sources[].treatment`，浅合并到全片 treatment 上；未知键直接报错（写错的键不能静默失效）。

### P1 · 门禁语义：把"没查"和"通过"分开

**5. F2/F3 对干净素材永远 skipped**

- 事故：自己渲染的 55 个分镜可证明没有烧录字幕/水印，但 F2/F3 没有区间可判 → 永远 skipped，
  `--strict-qa` 下还会把干净片判死。
- 修法：新增 `sources[].clean = {burned_subs|watermark: bool, why}`。
  声明干净 → F2/F3 **pass** 且实测值里写出 `declared_clean` + `clean_why`；
  声明缺 `why` → **fail**（没有理由的"我核实过"不是证据，是免检条）；
  同时声明 clean 与区间 → **fail**（自相矛盾）；
  什么都没声明 → 仍 skipped（如实降级）。

**6. F6 阈值与默认音量是脆平衡**

- 事故：`env_gain=0.12` 时实测 12.1 dB（阈值 12），换批素材就翻红。
- 修法：默认降到 0.05（环境层只负责"别让画面死掉"）；阈值不变（真听不清就该红），
  余量 <2 dB 时在 detail 里明说。

**7. `--stage` 只能单值：改一镜要跑四遍或整条 all**

- 事故：修配图时跑了 3 遍完整的 cut→mix→assemble→qa（每遍约 230s + qa 180s）。
- 修法：`--stage cut,mix,assemble`（按依赖顺序归一，不按书写顺序）、`--from cut`（跑到尾）。

**8. 帧级深检只能靠环境变量关**

- 修法：`--no-deep`（省约 55s；改台词后想快速看门禁时用）。

### P2 · 体验与文档

**9. 联系表 1920×13320 一张图，看图工具读不动**

- 修法：超 5000px 自动另存 `footage-sheet-0.png / -1.png …`（原图保留），报告里列出分页。

**10. probe 对每个源都建议 crop（纯噪声）**

- 事故：56 个源全是 1920×1080 无字幕无台标，probe 照样打 112 行"裁顶部 86px 水印带/底部 130px 字幕带"，
  还诱导人把裁切写进 footage.json（真写进去就是白裁）。
- 修法：只有源与输出**比例不同或尺寸不足**时才建议；同比例够尺寸的源合成一行汇总。

**11. `estimate.py` 不支持素材线**

- 修法：`--footage footage.json` 走素材线口径（按镜数/分钟缩放），总时长乘以实测标定系数
  （阶段之和 415.7s vs `--stage all` 墙钟 568.1s = 1.37，只累加阶段会低估 27%）。

**12. 缺 `accept` / `explain`**

- `--stage accept`：直接算指纹写 `footage-signoff.json`（省得手抄 16 位指纹抄错，抄错了 F7 只会说"内容已变"）。
- `--stage explain`：只报哪些阶段过时、为什么、该跑什么（改 treatment 时 tts/edl 是好的、cut 之后全废，
  以前只能凭记忆猜）。

**13. 文档补漏**：`sources[].path` 的解析基准（相对 footage.json 所在目录，不是 cwd）、
`credit.at` 可省、clean / motion / 按源 treatment 字段、active stage 列表。

### 回归

- `footage_selftest.py`：**10 → 16 条**（编码、probe 退出码、按源 treatment、运动预设、
  clean 三态、--stage 归一），全部离线。
- `selfcheck.py`：116 条不变（这批改动不影响零素材线）。
- 真实回归（本会话那份 12 分 35 秒 / 178 镜 / 55 源成片，隔离目录重跑 qa，不动交付工程）：
  加 `sources[].clean` 后 **F2/F3 由 skipped 变 pass**（`57 个源声明 clean（无烧录字幕）`），
  结果为 **PASS 8 / FAIL 0 / SKIPPED 1**（唯一 skipped 是 F7 未签核——隔离目录没复制签核文件）。
  F6 同时如预期打出"余量仅 0.1 dB"提示（该成片是改默认值之前渲的，仍用 env_gain=0.12）。
- `--from qa --no-deep` 实测只跑 qa 且跳过深检（该次 200s：全新目录、联系表逐镜抽帧无缓存；
  同一片子带深检的一次是 166.8s——所以 estimate 把 qa 记成保守区间而不是常数）。

## 3.1.1 — 素材线复审：让「晚段图层静默消失」和「门禁没跑」都能被看见

> 全部来自一次真实出片会话（10 分 48 秒 / hybrid 形态 3 / 190 镜）。没有新玩法，
> 只修「产出错了而日志说成功」的几处，并把承诺过却没实现的声音行为补上。

### P0 · 会静默产出错误成片

**1. `compose.py` 晚段图层被 ffmpeg 静默丢弃**

- 事故：190 镜、648s 的成片后半段，章节卡 / 命令条 / 片尾卡全没出现；日志照写「39 层已叠」，
  `overlay_audit.json` 记 0 error。
- 根因：图层定位用 `trim=0:span,setpts=PTS-STARTPTS+start/TB`。在 concat 出来的底片
  （帧间隔不规则）上，偏移 ≥ 约 289s 的图层会被丢弃：实测 285s 仍在（中心亮度 51.2 vs 基线 69.9），
  289s 消失（70.6 ≈ 基线）。
- 修法：`loop=loop=-1:size=1:start=0` + `trim=start:end`（在图层自身时间轴上切窗）再平移。
  实测 289s 恢复（45.8 vs 基线 69.9）。

**2. `compose.py` 帧级深检的切点传错了时间**

- 事故：`--shots` 取 `r["start"]`（旁白起点），真实硬切在 `shot_start`，差恒为 `lead`（0.30s）；
  `qa_frames` 白名单窗口只有 ±0.12s —— 190/190 切点全落窗外，`deep.json` 的 `at_shot_cut` 恒为 0，
  切点降级机制等于不存在。
- 修法：取 `shot_start`；并把 `work/cues.json` 透传给 `qa_frames`（否则登记过的视觉事件照样记 error）。

**3. `check_edl` 把图片源当视频源判越界**

- 事故：19 句静帧素材全部报「越界：at=0.0 + len=3.0 > 源时长 0.04」，静帧线不可用。
- 根因：probe 给图片的 `dur` 是单帧 0.04s，而 cut 用 `-loop 1` 铺满本镜；文档明写「图片源不参与越界」。
- 修法：`is_image` / `IMAGE_EXT` 源跳过越界判定，视频源照旧拦。

**4. `footage.py --stage qa` 不跑帧级深检**

- 事故：素材线交付报告只有 F1–F9 + 容器级质检，没有闪烁/空窗/同步，而 SKILL 说深检会继承。
- 修法：qa 阶段补跑 `qa_frames`（切点用 `shot_start`、有 cues 就带上），结果写进
  `footage-gates.json` 的 `deep` 字段并打印 `[deep]`；`FOOTAGE_SKIP_DEEP=1` 可关。

### P1 · 口径与体验

**5. 出片没钉 CFR**：concat 底片帧间隔不严格，实测 `avg_frame_rate=29.898`。
输出加 `-r fps -fps_mode cfr`，现为 `30/1`。

**6. 片尾出处卡会压最后一句字幕**：默认 `at = total - 2.6`，末句常到 `total - 0.8`，实测重叠 1.8s。
现在 `c_start` 夹到「末句字幕结束 + 0.2s」之后；**片尾留白不足时直接报错**并给出三种最小修法，
不再静默叠字。

**7. `music_gain` 默认值与 F6 自相矛盾**：默认 0.10 在 BGM 约 −9.4 dBFS 时只能给出约 9.4 dB 的
旁白/间隙差，而 F6 要求 ≥12 dB（实测 6.0 dB，降到 0.034 才 13.9 dB）。默认改 **0.05**，
schema / 模板 / 文档同步。

**8. 素材线没有旁白侧链**：SKILL「声音三层」与 audio.md §13.2.1 承诺「人声处再压 6 dB」，
`footageedit.mix_tracks` 此前没有 ducking。现在旁白/环境/配乐拆三条总线，用人声包络
（30ms 起落）对配乐与环境做侧链，`audio.voice_duck_db` 可调（0 = 关）。

**9. F2/F3 在「没裁切」时永远 skipped**：全幅无裁切是最常见情况。现在没写 `treatment.crop` 时
按**源整帧**算可见区（宽高取 `work/sources.json`）——声明了字幕带/水印就必然可见 => fail，不是 skipped。

**10. `--strict-qa` 与 `--strict-gates` 口径不一致**：前者只把 fail 当失败。现在两者一致
（skipped 也算失败），报告同时打印 `FAIL n / SKIPPED n`。

**11. F5 与 F8 的「源」不是一个东西**：F5 数 `sources` 记录、F8 数 EDL distinct。
F5 现在写明「N 条 sources 记录…成片实际用到 M 个（见 F8）」。

### P2 · 防回归

`tools/footage_selftest.py` 新增三条断言：图片源不误判越界、出处卡不压末句字幕
（含「留白不足必须报错」）、晚时间点图层不消失。PASS 7 → 10。

---

## 3.1.0 — 十处「看起来对、其实没查到」补上：layout 陈旧闸 / process 压盖 / strict 可过 / 网格绑音乐 / 终检签核

> 这一版的十个点全部来自**一次真实出片会话**的复盘：拍一条 3 分 24 秒的介绍片，
> 过程中踩到的每个坑都有复现路径。没有新玩法，只有两类事：
> **让静默错误现形**（改画面只跑 layout 会交付旧图、换 BGM 拿旧网格判 pass），
> **让证明链闭合**（strict 门禁在默认引擎下永远过不了、独立终检的结论无处可签）。

### P0 · 会让人拿到「错但看起来成功」的结果

**1. 改画面字段只跑 `--stage layout` 会静默沿用旧 `tts.json` 快照**

- 事故：把 l08 从 `chart` 改成 `stat`（`series` → `stats`）、l19 的 `steps` 改字之后只跑
  `--stage layout`，`timeline.json` 里仍是 `type=chart` / 旧 `series`，`stills` 也照出旧图，
  退出码 0。看起来全绿，交付的是旧内容。
- 根因：`st_layout` 的 line 数据来自 `work/tts.json`，而 tts.json 存的是**整条 line dict**
  （含 `type/items/stats/steps/series/big/kicker/sides`）。于是「只影响画面、不影响语音」
  的字段一改，layout 就用上一轮 tts 时的旧值。
- 修法：`VISUAL_LINE_FIELDS` 定为单一真源，`st_layout` 把剧本的画面字段**合并**进
  tts.json 的 line 快照（并打印合并了哪些行）；只有 `text` / `kind` / 行集合这类
  **影响声音**的漂移才 `raise SystemExit` 要求重跑 tts。
- 为什么不是一律失败（第一版就是这么写的，被 `change-impact.md` 打回）：画面字段对
  音频零影响，合并是**完整**修复；一律失败会让「只改一句字幕」也逼人重合成语音，
  与文档承诺的「TTS 可复用」矛盾。

**2. `type: process` 在内置渲染器里结构性压盖，G13 恒 fail**

- 事故：一段 process 报 24 条 `文字压盖 43%：'PACKET.md' 与 '· 01'`，只能被迫降级成 `list`，
  丢掉流程轴的表达力。
- 根因：标签写死基线 `y=470`（字号 `body-4` → 占 470–512），序号画在 `ay-66=494`
  （字号 `lsize*0.8` → 占 494–528），纵向**相交 18px**。任何带 `steps` 的段都会中招。
- 修法：标签基线改由 `ay` 推导（不再写死 470），并把**序号与标签排在同一行**（序号在左，
  整组按中心居中）。这是唯一从构造上不产生第二个纵向带的做法——实测排除了三种候选：
  轴上方（与标签相交 18px）、轴下方（与说明文字相交）、轴线左侧（被 2px 轴线穿过字身，
  出图就是「· 0」被圆点盖住）。同一行排布下轴线与说明文字都不共享它的纵向区间。
- 重录 `golden_frames_compose.json` 的 process 帧基线。

**3. `--strict-gates` 在默认引擎（pil）下永远不可能通过**

- 事故：默认产线跑完是 `pass 15 · fail 0 · skipped 1`，那 1 个 skipped 就是 `G0` 的
  `web_page`；而 `--strict-gates` 把 skipped 当失败 —— 默认路径下的「交付前强制门禁」
  这个能力等于不存在。
- 根因：`preflight._check_web_page` 对 `engine=pil` 记 `skipped`（理由就写着「不适用」），
  与「没执行」共用同一档语义。
- 修法：`_run_preflight` 引入 N/A 概念 —— 非 web 引擎的 `web_page` 从 `skip_items` 摘出，
  detail 里写 `web_page=n/a（engine=pil，不适用）`。不适用的项不算「没执行」。

### P1 · 门禁口径与交付可信度

**4. 节拍网格不绑定当前 `music.wav`（3.0.0 列的「已知未修」，本轮实测命中）**

- 事故：`--stage all` 时 `cues` 在 `score` 之前跑，用的是上一轮遗留的 music.wav；它写出的
  `beat_data.json` 来自旧音乐，随后 `score` 重生成了 music.wav，G14 却拿旧网格判 `pass`
  （53.00 BPM / 残差 5.0ms）—— 那种 pass 毫无意义。
- 修法：`_file_fp()` 算 music.wav 的 sha1，网格写盘带 `musicFp`；读缓存时比对，不一致就重算；
  G14 校验 `musicFp != 当前指纹` 直接 fail（点名「先跑 --stage beats」）。

**5. 独立终检的「结论」没有签核落点**

- 事故：`--stage review` 只产评审包；`R1` 的 detail 自己写着「要人/评审 agent 看过才算过」，
  但系统里没有任何地方记录「谁看过、结论是什么」。最后只能把结论塞进 `release` 的 note，
  撑不住审计。
- 修法：`gates.GATES` 增加第五道闸 `review`，`GATE_ORDER` 变成
  `style → stills → facts → review → release`；`--stage accept --gate review` 要求
  `work/review/PACKET.md` 真的存在（不许空口签核）。

**6. 评审包的门禁摘要是「生成那一刻的快照」，会漂**

- 事故：`PACKET.md` 在签核之前生成（写 `pass 13` / `signoff 未签`），签核发生在之后 ——
  评审者读到旧摘要，据此把已经修好的事报成阻断项。
- 修法：PACKET.md 把那一节标题改成「本包生成那一刻的快照」，写明快照时刻，并把
  `out/QC-REPORT.md` 指成唯一权威。

**7. 「不少于 N 分钟」只是打印，不进门禁**

- 事故：layout 打印 `下限时长 180.0s / 实际 204.29s`，纯 stdout；台词删到 2 分钟不会有任何
  门禁红，交付凭据里也查不到这条要求。
- 修法：新门禁 **G15**：读 `design.structure.target_sec`，实测时长 < 下限 × 0.97 → fail
  （差的秒数写进 detail）；没设 target_sec → skipped 并写明「这次没有时长下限要求」。

### P2 · 体验与稳定性

**8. `statement` / `quote` 的逐字显现是「整字硬跳」，逼近 G9 闪烁阈值**

- 事故：t=166.5s 的「跳过 ≠ 通过」逐字显现，`sign_agree=0.62`，阈值 `0.60` —— 差 0.02
  就被误判成闪烁，只能把该段 `statement` 换成 `hero` 绕过去。
- 修法：最新显出来的那个字按小数部分做 alpha 渐入（`shown_f - shown`），保留「写出来」的
  节奏，也不制造单帧阶跃。

**9. `--stage stills` 的默认帧与手挑帧混放同一目录**

- 事故：`work/stills/` 里同时有 `l08_008.3.png`（每段中点）与 `l08_003.0.png`（`--stills`
  指定），文件名只差时间戳，实测两次看错版本，对着上上轮的旧图改画面。
- 修法：手挑帧落 `work/stills/adhoc/`，并在 stdout 明说「与母版静帧分开」。

**10. 「怎么派评审」的经验没有固化成产物**

- 事故：派了两个干净上下文评审者，第一个跑 45 分钟零输出被中断；换成「只看联系表 +
  4 张关键帧 + 5 个问题」的收敛版本，15 分钟给出完整结论。
- 修法：新增 `scripts/reviewbrief.py`，`--stage review` 顺手产出
  `work/review/REVIEWER-BRIEF.md`（范围 / 5 问 / 输出格式 / 15 分钟时限）。

### 自检与体检

- selfcheck **110 → 116 条**：新增 111 画面字段陈旧闸 / 112 节拍网格绑 music.wav /
  113 strict-gates 在 pil 下可过 / 114 process 构图不压盖 / 115 时长下限 G15 + review 闸 /
  116 评审任务单与手挑静帧分目录。
- ci_check 仍 **18 项**（依赖白名单补 `reviewbrief`，第 14/17 项计数与文件结构跟进）。
- 文档口径同步：`110 条` → `116 条`（SKILL.md / README / README.en / marketplace-entry /
  ci.yml / references，共 9 处）。

### 第五个：`--stage all` 的顺序让节拍网格永远慢一轮（自查中发现）

- 现象：`--stage all` 跑完，G14 报「work/beat_data.json 不是当前 music.wav 的网格」。
  只在**内容变更后的首轮**复现，第二轮就正常——最容易被当成偶发而忽略。
- 根因：`all` 的顺序是 `cues → score`。`cues` 会顺手触发一次节拍分析（卡点片一条命令
  跑完的设计），而那时 music.wav 还是**上一轮的**；`score` 随后重生成音乐（内容指纹
  变了 → 配乐种子变了 → 字节变了），于是刚写下的网格与当前音乐对不上。
- 修法：`all` 里把 `score` 排到 `cues` 之前（两者没有相互依赖：score 只读 script，
  cues 只读 script + timeline）。这样 cues 解拍时用的就是这一版的音乐，网格一次建对。
- 这个缺陷不是 v3.1.0 引入的（顺序一直在），但**直到这一版给网格加上 musicFp 指纹**
  它才有办法被看见：过去旧网格会被静默复用并判 pass。
### 发布前自查（这一版自己改出来的四个问题，全部已修）

> 写在这里的理由和 3.0.0 那段一样：不写就成了下一轮的假绿。

**① `statement` 渐入把每行最后一个字弄丢了（我引入的回归）**

- 现象：整句显完、画面静止之后，最后一行仍少一个字（实测「最后一公」少了「里」）。
- 根因：把 `int(shown_f)` 当「要画的字数」，又只在 `frac > 0.02` 时画尾字 —— 分界正好
  落在整数上（也就是「显完」那一帧）时，尾字**永远不画**。
- 修法：`n_full = int(shown_f)` 与 `frac` 分开算：前 `n_full` 个字按 1.0 画，分界那个字
  按 `frac` 淡入。两个状态（进行中 / 已显完）都完整。

**② `layout` 陈旧闸误伤「只改字幕」的便宜路径（我引入的回归）**

- 现象：`sub` / `chapter` 也在视觉字段表里，改一句字幕就被要求重跑 `--stage tts`。
- 与文档冲突：`change-impact.md` 明说改字幕走 `layout → frames → mux → qa`、TTS 可复用。
- 修法：见上面第 1 条的合并语义（画面字段合并、声音字段才失败）。

**③ G15 没设下限时记 skipped，`--strict-gates` 会误杀**

- 现象：本来就没声明「不少于 N 分钟」的片，G15 记 skipped，strict 下算失败。
- 这与刚修的 G0 `web_page` 是同一类语义错误：**不适用 ≠ 没执行**。
- 修法：没设 `target_sec` → `pass` + detail 写明 `n/a`；写了非数字 → `fail`（配置错误必须红）。

**④ `--stills` 分目录后，只跑手挑静帧的工程签不了 stills 闸**

- 现象：联系表跟着落进 `stills/adhoc/`，而签核证据只认 `stills/_sheet.png`。
- 修法：签核证据列表补 `stills/adhoc/_sheet.png`。

四处都由新增的自检断言 111/115/116 钉住（断言也同步改成了新语义，不是只改代码）。

**⑤ `--stage all` 的顺序让节拍网格永远慢一轮**

- 现象：改完内容后首次 `--stage all`，G14 报「beat_data.json 不是当前 music.wav 的网格」；
  第二次又好了 —— 最容易被当成偶发。
- 根因：`all` 的顺序是 `cues → score`。cues 会顺手触发节拍分析（卡点片一条命令跑完的设计），
  而那时 music.wav 还是上一轮的；score 随后重生成音乐（内容指纹变 → 配乐种子变 → 字节变），
  刚建好的网格立刻与当前音乐对不上。
- 修法：`all` 改成 `score → beats → cues`（三者无相互依赖：score 只读 script，beats/cues
  只读 script + timeline）。这个顺序缺陷一直都在，但**直到给网格加上 musicFp 指纹才看得见**：
  过去旧网格会被静默复用并判 pass。

**⑥ 签核条目的分母是写死的 4，加第五道闸后报告打出「5/4」**

- 现象：QC 报告「人工签核 | pass | 5/4 道闸已签」——分母没跟着闸数量走。
- 根因：`_LEDGER.ok(..., "%d/4 道闸已签" % len(GATE_ORDER))`，分子用常量、分母写字面量。
- 修法：分子分母同源于 `GATE_ORDER`；新增断言钉住「代码里不许出现写死的 4」
  （只查代码行，注释里提到这个数字不算问题——第一版断言连注释一起查，自己把自己判红了）。

另外同步修的文档漂移：`render.py` 模块文档的 `--gate` 列表漏了 `review`；
`delivery-gates.md` 仍写「四道签核闸」；`SKILL.md` / `README.md` 的 `--stage all` 顺序
还停在 `cues → score`。
### 真实回归（不是只跑自检）

- 用一条真实工程（3 分 24 秒、20 段、1920×1080@30）重跑全链：G13 从 24 条压盖降到 **0**、
  G9 从 **fail** 降到 0 条问题、G14 与 G15 进入矩阵。
- 陈旧闸**实测触发**：故意把 l19 的 `type` 改成 `process` 后只跑 layout → 退出码 1 并点名
  哪一行不一致；改回后 layout 恢复正常。
- `--strict-gates` **实测通过**：`pass 14 · fail 0 · skipped 0`，退出码 0（改前恒为 1）。

---

## 3.0.0 — 全面审查：修 20 处真缺陷（含 3 处「门禁配了但从不执行」）+ 断言 108 → 110

> 这一版没有新功能，只有一件事：**把「看着绿、其实没查」的地方补上**。
> 3.0.0 是主版本号，理由不是接口破坏，而是**校验口径变严**：几处过去记 pass 的结论
> 现在会如实记 skipped（部分素材没声明、有段采集帧渲染失败、某些段采集不到文字框），
> 按旧报告做交付判断的人需要重新读一遍门禁语义。既有产线命令、film.json 契约、
> 渲染主链一个都没改。

### 起因：CI 红在一个「整行被注释吃掉」的缺陷上

- **render.py 的 def st_cues(...) 被上一版的行尾注释吞掉**：# ---- 提示点 与
  def st_cues 挤在同一行，于是这个定义成了注释的一部分、它的函数体降级成 st_beats
  里 return 之后的不可达代码。**模块照样 import 成功、ast.parse 通过、108 条自检全绿**，
  但 --stage cues 一跑就是 NameError（提示点/音效全丢）。CI 的 ruff（F821）先发现了它。
- 新增自检第 109 条盯这类结构损坏：render.py 里**每个被调用的 st_* 必须真有模块级定义**、
  函数体不能只有 docstring、STAGES 里每一项都要有分发分支。用 AST 静态核对，不跑渲染。

### 门禁「配了但从不执行」三处（影响最大）

- **G11 全片 VMAF 在 CI 上整年记 SKIP**：filmkit._ffmpeg_candidates() 把硬编码路径
  （/usr/bin/ffmpeg）排在 PATH **之前**。CI 明明把带 libvmaf 的静态构建装进了
  /usr/local/bin，却永远先命中 apt 那个不带 libvmaf 的构建——「装了却没生效」。
  现在顺序是 显式指定 → 向上搜索 → **PATH** → 硬编码兜底，并新增自检第 110 条按源码位置
  钉住这个顺序（不按本机解析结果：本机两者常指向同一文件，去重后看不出顺序）。
- **G13 版式文字冲突在单跑 --stage qa 时永远 skipped**：qa 分支没有注入 _style，采集要真的
  重渲关键帧，scenes._plan() 于是 fail-closed 抛错 → 整条门禁静默降级。现在 --stage qa
  会先解析一次 design（失败只 WARN，G13 自己记 skipped 并写清原因）。
- **体积门禁在 Ubuntu runner 上是空检查**：t_size 用**绝对路径**的 parts 与 SIZE_SKIP_DIRS
  取交集，而 GitHub 工作区是 /home/runner/work/<repo>/<repo>——work 就在路径里，于是每个
  文件都被过滤掉、checked 恒为 0，却依旧报 PASS。现在用相对路径判定，并新增
  assert checked > 0（「一个文件都没查到」必须失败，而不是静默通过）。

### 三处「部分查了 = 全绿」改成如实降级

- **F2/F3 素材治理**：5 个源里只有 1 个声明了烧录字幕带/水印框时，过去整条记 **pass**
  （其余 4 个等于没查）。现在 checked < len(srcs) 记 **skipped**，并点名没声明的源 id。
- **G13 采集**：某段 draw_frame 抛异常过去混进 skipped，其他段 0 错就整条 pass。现在渲染
  失败单独记 failed，存在失败段时整条记 skipped（这些段的压盖无法证明）。
- **compose 声明了 subtitle 却找不到文件**：过去静默不烧字幕、退出码 0，成片里没字幕而
  报告里没痕迹。现在按契约错误 exit 2（与「缺图层 png」同口径）；未声明 subtitle 时明确
  打印「本次不烧字幕」（干净画面是合法用法，不是错误）。

### 内容指纹与签核

- **content_hash 不含画幅档**：横屏签过 release 的片，改 --layout portrait 重出后旧签核
  仍显示「已签」——而画布尺寸/安全区/字幕带/字号档全变了，是另一次交付。现在指纹纳入
  layoutkit profile（key/W/H/SAFE/SUB_BAND/TYPE_SCALE），自检第 94 条追加断言
  「横竖屏指纹必须不同」。

### web 引擎（浏览器逐帧）

- **显式 window.DURATION = 12.0 被当成兜底值丢弃**：film.js 用「数值是否等于
  defaultDuration」判断显式性，而 render.py 的报错文案教的正是「把页面里的 window.DURATION
  改成 12.000」——照做会被静默忽略，怎么改都修不好。现在 engine.js 给兜底值打
  __DURATION_DEFAULTED__ 标记，film.js 按标记而不是按数值判定。
- **「一闪而过」判据被采样步长量化**：判据用「点数 × 步长」，真实 0.45–0.55 s 的文字只被
  采到 3 个点、算成 0.60 s，**永远报不出来**（文档写的是「< 0.6 s」）。现在按**最长连续
  可见段**计算（(maxRun-1) × dt 为下界），0.45–0.55 s 能如实报出，0.6 s 及以上不误报。
- **index.html 里「取消下面这行注释」不可操作**：那行 script 被整段包在 HTML 注释里，
  按字面做没有可编辑的对象。现在改成行内 /* … */，删掉注释符即可生效。

### 素材线画面治理

- **没写 treatment.crop 时画面被强行拉伸**：缩放宽高错误地取了**输出画布**尺寸，于是
  4:3 档案片、竖屏手机素材、2.39:1 宽银幕全被拉扁变形，而 docstring 承诺「不拉伸」。
  现在改用 ffmpeg 的 force_original_aspect_ratio=decrease + **居中** pad（contain 语义），
  既不需要调用方提供源宽高、也没有取整误差；有 crop 时仍按取景窗比例缩放。

### 其它真实缺陷

- **qa_frames.loudness_curve 无超时**：全文件唯一没设 timeout 的子进程调用，坏音频/网络盘
  会让 --stage qa 永久挂住。现在 300 s 超时并转成可读错误。
- **voicekit 只认 shutil.which("ffmpeg")**：与全仓「FILMKIT_FFMPEG 优先」口径相反，按文档
  用环境变量指定 ffmpeg 的用户在这里会被静默降级（测不出响度却不报错）。
- **asset_license --json 的 stdout 不纯**：与 --ledger/--credits 同用时多打印「台账: …」等行，
  任何按 JSON 解析 stdout 的调用方直接 JSONDecodeError。现在这些提示走 stderr。
- **audio_offset 测不出时仍给具体偏移**：两段全静音时每个 lag 的相似度都是 0，第一轮就
  「胜出」，于是回报 -200 ms 这种看起来完全正常的结论，而 ok=false 与它并存。现在
  ok=false 时三个偏移字段一律 null；「测不了」统一退出码 2（原来裸 SystemExit("...") 的
  进程码是 1，会被当成「偏移不合格」）。
- **scenes_hybrid_selftest 第 6 条断言的是常量 True**（永远 PASS），而且这个脚本**从未被
  任何 job 调用**。现在它真造「素材目录不存在」的场景并断言退化不崩，且接进 CI 的 repo job
  （只依赖 numpy/Pillow）。

### 自检与体检

- selfcheck **108 → 110 条**：新增第 109 条（stage 函数完整性，AST 静态核对）、第 110 条
  （ffmpeg 解析优先级）。
- 第 94 条（场景代码进内容指纹）追加「横竖屏 contentHash 必须不同」。
- ci_check 仍 **18 项**，但第 7 项（体积）新增「至少检到一个文件」的断言。
- CI 的 repo job 新增一步 scenes_hybrid 自检。
- 文档口径同步：108 条 → 110 条（SKILL.md / README / README.en / marketplace-entry /
  ci.yml / references 共 16 处），docs/compatibility.md 按 3.0.0 重新生成。

### 收尾阶段又抓到的三处（把 CI 真正跑绿的过程中暴露）

- **selfcheck 第 54 条「4 处真值一致」实际只比了 3 处**：schema 路径多写了一级 `..`，
  解析到仓库父目录、`os.path.exists` 为假，异常又被 `pass` 吞掉——于是
  `schemas/film.schema.json` 的场景类型枚举**从没被校验过**。现在路径修正，且四处缺一即
  FAIL（旧的 `len(got) < 3` 记 skip，等于「少一处也算过」）。
- **filmcheck 把 `beat:2` / `bar:3` 当成场景 id**：合法卡点片被 `--strict` 判
  `cue_id_missing` 而红（`filmkit.cue_time` 明明支持这两种锚点）。现在归为独立类型，
  只校验写法。
- **含 `-` 的场景 id 无法被 cue 引用**：schema 的 id pattern 明确允许 `-`，但两处解析都
  按「第一个 +/−」切分——`shot-01` 被切成 `shot`，`shot-01+0.2` 直接 `float` 抛错。
  现在 `filmcheck._cue_ref` 与 `filmkit.cue_time` 都改成按**已知 id 最长前缀**匹配。

### 已知未修（本轮审查发现、但不在本次改动范围）

> 写在这里是为了不让「审查过了」变成下一轮的假绿。以下都有实测复现路径，按影响排序：

- **竖屏逐类停留触顶（cap）只重排 start/end**，voice_start/voice_end/words_abs 仍停在
  未封顶的偏移上：长竖屏片（如 60 段 × 3 s）会有一批字幕窗口反挂、旁白越界被静默丢弃。
- **局部 stage 会覆盖交付报告**：内容指纹不一致时本轮账本只有几条，但报告结论仍写
  「所有门禁本次都执行且通过」。
- **--resume 在 segments/_plan.json 丢失时复用同名旧分块**（帧数不变，时长校验也过）。
- **批量模式各片共用 out/QC-REPORT.md**，最后一份覆盖前面全部。
- **G14 卡点门禁对 beat: 锚点的偏移一律 fail、对 bar: 却用 8 秒魔数容差**；
  beat_data.json 也不校验是否对应当前 music.wav（换 BGM 不重跑 beats 会拿旧网格判 pass）。
- **preflight 字形检查只扫 7 个字段**（漏 by / stats.label / series.label / steps.label /
  sides.*），这些字段都会真的上屏。
- **reviewkit 音轨偏移「坏值必须报错」有三处漏网**（两个帧键静默后者覆盖前者、
  NaN/inf 通过、bool 当数字）。

---

## 2.10.0 — 交接：镜头配方卡 + 剪辑清单 + 剪映草稿 + 素材授权

> 这一版全是**交接物**：片子还是那样出，但"交给别人继续做"这件事被做成了可执行的东西。
> 既有渲染主链零改动（第 108 条断言盯着这四条口径）。

### 镜头配方卡（scripts/shotcards.py + references/shot-cards.md）

- 10 张按**意图**命名的卡（开场钩子/数字定格/要点清单/左右对撞/顺序推进/金句停顿/
  引语出处/数据条/章节换气/收尾落点），每张给构图、长度区间、字幕位、动效曲线、
  音效落点，外加一条**误用说明**（"这么做过之后发生了什么"）。
- 卡只引用已有枚举：构图必须在 `grammar.SCENE_TYPES`、音效必须在 `sfxkit.REGISTRY`、
  动效必须在 `designkit.EASES`——自检第 108 条把它们钉在一起，改枚举后卡库指向不存在
  的东西会立刻红。
- `apply()` **只填没写过的键**：卡是默认，人是终裁。覆盖手写的 `type` 会让"我明明改了"
  变成玄学。
- 不照搬任何"124 张卡"式清单：卡多到一定程度就不叫参考，叫噪声。

### 剪辑交接清单（scripts/editlist.py + --stage editlist）

- `work/editlist.json` + `work/EDITLIST.md`：逐镜 in/out（成片绝对秒）、帧号、时长、
  旁白原文、落在该段内的音效提示点（相对段首）。
- 时间真源只有一个（timeline.json）：按表剪出来的顺序与成片**逐帧一致**；对不上是表错了
  而不是成片错了——所以它也进交付证据。

### 剪映草稿导出（scripts/jianying.py + --stage jianying）

- 只写**干净画面**（无字幕无音效）+ 独立文本轨：烧进画面的字幕在剪映里抠不掉，
  而人第一件事往往就是改字幕。
- 时间统一换成**微秒整数**（timebase 1e6），字号换成**画布高度百分比**——剪映字号不是
  像素，直接抄 46px 会让 9:16 与 16:9 观感差一倍。三个换算函数是单一换算口。
- `pyJianYingDraft` 是可选依赖：缺了照样输出 `draft_plan.json`，并明确打印 `[降级]`
  与安装命令，**不假装成功**。
- 配套新增 `--no-subs`：帧上不烧字幕，出「干净画面」plate 给剪映当素材盘；
  `sub.srt`/`sub.ass` 照旧写，所以这版成片仍然「有字幕但不烧进画面」。

### 外部素材授权（tools/asset_license.py）

- 登记 `film.json` 的 `assets.audio`（path/title/author/source/license），五种缺项直接
  fail；不认识的授权名也 fail（不默认放行）；`CC-BY-NC-*` 声明可商用属自相矛盾，fail。
- 可生成片尾 CREDITS 文本与 markdown 台账；与 F5（画面素材溯源）同口径：
  **没出处就不能交付**。

### 自检与体检

- selfcheck **107 → 108 条**：新增第 108 条盯卡库指向真实枚举、apply 不覆盖手写值、
  授权判据四分支、剪辑清单帧号自洽、剪映微秒与字号换算、缺 plate 时必须降级。
- ci_check 仍 **18 项**（白名单补 `pyJianYingDraft`（可选）/`shotcards`/`editlist`/
  `jianying`/`asset_license`；README 结构块补 4 个脚本 + 2 个工具 + 2 篇参考）。
### 审查修复（2.10.0 发布前自查）

- **`--stage all` 顺序**：`editlist` 曾排在 `cues` 之前 -> 交付出的剪辑表音效列全是「—」；
  现排在 `qa` 后。`jianying` 移出 `all`（它要 `--no-subs` 的干净画面，塞进去只会每次降级）。
- **`shotcards.apply()` 写非法字段**：曾把 `min_dur` 写进 scene dict——那是 `design.pacing.*`，
  不在 `lines[]` 白名单里，`filmcheck` 会当场报未知键。现在只写 `type`，时长作为建议值返回。
- **`asset_license` 相对路径**：曾按 cwd 解析素材路径 -> 从仓库根跑时每条都误报「文件不存在」；
  现按 `film.json` 所在目录解析。
- **`beatgrid` 段落切分**：曾只在测出节拍的分支里算 `sections` -> 氛围乐/纯人声的 `sections`
  永远为空。现与节拍解耦（能量曲线本来就不依赖鼓点）。
- **`--no-subs` 覆盖不全**：QA 参考帧与静帧仍在画字幕 -> 锐度比拿「有字幕的参考帧」比
  「无字幕的成片」。现在三处同一判据。
- **`refscan --max-shots` 截断**：`cuts` 没跟着截，`shots.json` 里「N 切点 / M 镜头」自相矛盾；
  截断逻辑抽成纯函数 `truncate()` 并进自检。
- **重复/未用参数清理**：`editlist.build`、`jianying.build_plan`、`st_jianying` 三个用不到的
  `script` 参数删掉（留着会让调用方以为改剧本能影响结果）；剪映降级提示不再重复两遍；
  草稿落点说明改对（`pyJianYingDraft` 写进剪映自己的草稿根目录，不是 outdir）。
- **文档同步**：`render.py` 的 stage 数 14 -> 17；G14/R1 进 SKILL 与 quality-gates 的门禁清单；
  RERUN_HINT 补 `editlist`（改 cues/layout/tts 后剪辑表也会过时）。

### 多语言：中文为主，英文入口页

- 新增 `README.en.md`：英文入口摘要（概览 / 痛点表 / 安装 / 用法 / 目录 / 环境 / 兼容性 / 自检）。
- `README.md` 顶部加语言切换行（`中文 | English`），英文页明确写"中文版为准"——两版不等价，
  英文版是入口，细节与最新变化都在中文版。
- **不做全站翻译**：SKILL.md / references / CHANGELOG 仍只有中文。理由是这些是给 Agent 读的
  操作说明，两份同构文档必然漂移，而漂移的操作说明比没有英文版更危险。
- ci_check 跟着加三条：英文页徽章必须与 `package.json` 版本一致、两页必须互链、
  英文页也参与文档路径 / 命令行开关 / 断言条数扫描（英文页写错 `--flag` 同样会红）。
## 2.9.0 — 卡点：BPM 网格实测 + beat 锚点 + 动效成套 + 参考片逆向

> 这一版解决"节奏对不对"和"动作像不像一个片子"。三条新增都**不改渲染主链**：
> 一条纯函数分析模块、一组 cue 锚点语法、一张动效口音表、一个只读工具。
> 既有 10 类构图 / 106 条断言的行为零变化（第 107 条断言盯着这批新口径）。

### 节拍网格（scripts/beatgrid.py，纯 numpy）

- `--stage beats` → `work/beat_data.json`：BPM / 相位 `t0` / 逐拍逐小节时间表 /
  kick-snare-hihat 命中 / 0.5s 能量曲线与段落（breakdown·body·climax）。
- 算法：三频段 STFT 能量 → 正差分 onset → 自相关给**候选**周期 → 等距网格
  **最小二乘回归**定稿。为什么不信自相关峰值：它受倍频/半频干扰；回归不会。
  实测 90/120/128 BPM 误差 <0.02 BPM、残差 2.65–3.07ms。
- 不装 librosa：为一件"求节拍"拖进 numba/llvmlite 不划算，零依赖是这条技能线的硬口径。
- 静音/无鼓点明确返回 `ok=false` 并给原因，不硬凑一个 BPM。

### beat 锚点（filmkit.cue_time）

- `beat:12` / `beat:-1` / `beat:12+0.05` / `bar:3` / `bar:3.5` 五种写法。
- 为什么值得单开语法：卡点片上"第 12 拍"才是人说话的语汇。写 `abs:6.05` 换 BPM 后全错，
  而且没人看得出它原本是哪一拍。
- 没跑 beats 就写 `beat:` → 明确报错（不静默落到 0 秒）。
- `cues.json` 每条落盘 `at` 原串：它是**声明**，G14 靠它区分卡点锚点与旁白锚点。
- `--stage all` 里 cues 排在 score 之前，所以 cues 会自己触发一次分析（`_beat_payload`），
  卡点片一条命令跑完。

### 新门禁 G14：卡点（--stage qa）

- 无音乐无网格 → skipped；有音乐没网格 / `ok=false` / 残差 >30ms → fail；
  `beat:`·`bar:` cue 离最近拍 >1 帧 → fail（列出偏差毫秒）。
- 卡点错位不会让画面糊、也不会让响度不对——它只是"看着不对"，既有门禁一条都量不到。

### 动效预设（designkit.motion_for / MOTION_PRESETS）

- 原来 ease / enter / push / breathe 各自独立随机，会拼出"outBack 弹跳 + 0.3Hz 极慢呼吸"
  这种自相矛盾的组合——每个参数都合法，合起来不像同一个片子的动作语言。
- 现在按 (energy, tone) 取一套配套口音（9 套），energy 由 mood 推，与配乐 BPM、pacing
  用同一个 mood；套内只做小抖动（breathe ±10%、enter 终点 ±0.05）。

### 参考片逆向（tools/refscan.py）

- `--video 参考片.mp4` → `sheet.png`（切点帧联系表）、`shots.json`（逐镜 start/dur/motion/
  luma/sat）、`REVERSE.md`（三列表：**手法 | 参考片实现 | 要不要抄** + 实测指标 + 节奏趋势）。
- 只量可量化的画面信息，不量声音、不联网、不改参考片。取舍那一列是重点：抄不动的
  （拍摄/表演/版权素材）必须明说放弃，而不是在设计上假装有。

### 自检与体检

- selfcheck **106 → 107 条**：新增第 107 条盯网格精度与确定性、beat 锚点五种写法与坏值
  报错、cue 落盘 at、动效预设成套与覆盖、refscan 要素齐全。
- ci_check 仍 **18 项**（依赖白名单补 `beatgrid`；README 结构块补 2 个新文件 + 1 篇新参考）。
## 2.8.0 — 独立终检：每镜验收帧 + 评审包 + 音轨偏移实测

> 这一版只补「交付前怎么证明真的看过了」，不碰渲染主链：新增全部是**独立的纯函数模块 +
> 一个只读 stage + 一个实测工具**，既有 10 类构图 / 105 条断言的行为零变化（第 106 条断言盯它）。
>
> 起因：门禁能查画质，查不出「这张图是不是这一段该有的样子」，也查不出「评审到底有没有发生」。
> 制作者自查存在确认偏差，所以把**成片 + 逐镜关键帧 + 门禁摘要 + 可逐条打勾的清单**打包出去，
> 交给干净上下文的评审者。

### 每镜固定验收帧（scripts/reviewkit.py）

- `--stage layout` 在**时间轴定稿的最后一刻**（hold 之后）为每段算死两个帧号：
  `enter`（动作已起、未落定）与 `settle`（关键信息已在画面上），写进 `timeline.review`。
- 不取 start/end 本身：start 那帧往往是上一段的尾巴，end 那帧压在下一段第一帧。
- 极短段（1.2s 的过渡句）也出两张：夹紧到 `[start, end-1]`，0 长段不崩。
- **帧号只有一个来源**：评审包、回归、人工复核读的是同一份，不存在"这次抽哪帧"的第二种说法。

### 独立终检评审包（scripts/reviewpacket.py + `--stage review`）

- 产物：`work/review/PACKET.md`（评审者唯一入口）、`packet.json`（指纹/段数/帧来源/门禁摘要）、
  `frames/`（每段 enter/settle 各一张）、`_sheet.png`（联系表）。
- **帧从成片抽**，不是重渲：评审要看交付出去的那一版；成片缺失直接拒绝，不降级。
- 检查清单七组 P/B/V/S/D/A/Q（22 条），每条标了证据位置；找不到证据必须写「无法验证」。
- 清单写在代码里（`REVIEW_GROUPS`）而不是文档里——清单最容易腐化的方式是越改越短而没人发现，
  第 106 条断言盯着「组数 = 7、条目数 ≥ 22」。
- 新门禁 **R1**：0 张帧 = fail，少于 2×段数 = fail；齐了记 pass 但注明「要人/评审 agent 看过才算过」。
- 不并进 `--stage all`：评审包是交付前的一次独立动作，进 all 就不独立了。

### 音轨偏移实测（tools/audio_offset.py + `mux.audio_offset_ms`）

- AAC 编码器会在音轨头留 priming 帧，mux 后的音轨相对母带有系统性偏移；不补这一项，
  「音画同步」门禁会稳定偏向同一侧，然后被误判成 cues 打错——修 cues 永远修不好。
- `tools/audio_offset.py` 不做假设：拿**交付的 mp4** 跟**混音母带**各算一条 20ms 短时 RMS 包络，
  ±200ms 内做归一化互相关，峰值处抛物线插值到毫秒级。实测合成用例：源信号推迟 40ms → 测出 40.04ms；
  相同信号 0.00ms；无关信号相关度 0.205 → 明确拒绝给结论（退出码 2，不瞎填）。
- 符号约定：**正值 = mp4 里的音频比母带晚**（听起来晚了），要把它整体提前。
  `--stage audio` 按这个语义平移，默认 0 = 一个采样都不动。
- film.json 三种写法都认（`mux.audio_offset_ms` / `mux.audio_offset_frames` / `audio.out_offset_frames`），
  坏值报错而不是静默当 0。

### 判例式审美准则（references/aesthetic-rules.md）

- `quality-gates.md` 有阈值，这里补「为什么这条存在、违反了长什么样、怎么自己检查」。
- 每条 = 规则（一句可执行的话）+ 判例（真实返工经过）+ 自检（可回答的问题），缺一条不许进。
- 编号体系 R/Q/S/C/P **一经发布不重排**，新增只往后追加；可以被有意识地违反，但必须记档。
- `--stage review` 的清单就是按这套编号组织的。

### 自检与体检

- selfcheck **105 → 106 条**：新增第 106 条盯验收帧确定性/夹紧、清单组数与条目数、
  偏移三种写法与坏值报错、信号平移长度不变且 0 不复制。
- ci_check 仍 **18 项**（依赖白名单补 `reviewkit/reviewpacket/audio_offset`；README 结构块补 5 个新文件）。
- 不用 scipy / ffmpeg 也能跑：评审包拼装与帧号计算全在纯函数层，抽帧才需要 ffmpeg。

## 2.7.4 — 正文瘦身 70% + 可诊断性 + 加载时配置注入

> 技能正文 1350 行 → 313 行：只留铁律 / 五步上手 / 目录，其余 32 段原样迁入 references 并标注来源；
> 每次加载 token 31942 → 9574（−70%），reference 内容改为按需加载。
> 新增 diagnose()（技能 / 可见 / 降级 / 悬空引用 / 孤儿引用 / 目录 token / 宿主版本）与 npm run diagnose，
> 把「装了没生效」变成可查的问题；插件配置（mode / optionalModules / strictGates）改为加载时注入，
> 不写进 SKILL.md 源文件。
>
> 门禁：ci_check 18 项、selfcheck 105 条、npm run diagnose 全绿；新增 tools/diagnose_selftest.mjs（29 条断言）。

## 2.7.3 — 全面审查：13 个域各查一遍，修掉一批静默假绿与「文档说了代码没做」

> 这轮把仓库切成 13 个互不重叠的审查域（渲染编排 / 绘制与排版 / 设计 DSL / 提案与问诊 /
> 音频与声线 / 质检门禁 / 素材线 / web 引擎与插件入口 / 仓库工具 / schema 契约 / 文档与体检），
> 每域独立排查、独立验证、只改自己那几份文件。主线只有一条：**凡是「查了但其实没查」的地方，
> 都必须让它在报告里现形**——门禁假绿、静默丢弃、旧签核不失效、文档承诺未实现，四类各修掉一批。
>
> 总数：**selfcheck 100 → 105 条**，**仓库体检 16 → 18 项**（新增「包面清单完整」「文档命令行开关一致」）。
> 另重命名剪影门禁 **G13 → S13**（S = silhouette 离线检查，不进账本）：账本里的 `G13` 是 v2.7.2 新增的
> 版式文字冲突，两套编号撞名会让 QC 报告里的 `G13` 指代不明。

### 渲染编排（render.py）

- **`--batch` 三个真 bug**：① 无条件给每条补「剧本同目录 scenes.py」，文件不存在时子进程直接退出——同样剧本单跑
  却会回退技能内置渲染器；② 不同目录同名剧本算出同一 `work`/`out`，后一条覆盖前一条成片、两条都报 OK；
  ③ `--jobs/--resume/--force-tts/--force-music/--strict-stale/--no-gate/--require-proposal/--strict-scenes`
  解析后静默丢弃。现在：`scenes` 只在真实存在时才传、`work`/`out` 撞车开跑前报错、可逐条成立的开关透传子进程；
  `--out/--work/--script/--scenes/--note/--by/--verdict/--stills` 这类逐条概念给了就报错。
- **`--force-music` 会误删已交付配乐**：它原先位于 stage 分发之前，`--stage explain`（只读）或 `--stage qa` 都会先删
  `music.wav`/`score.json`。现在只在 `all`/`score`（且非 `--preview`）时清理，其余打印「跳过清理」并保留文件。
- **`--preview` 三个静默面**：`--engine web` 悄悄走 PIL（预览与成片不同引擎）、与单 stage 同给时吞掉那个请求、
  秒数为 `0/0.001/nan/inf` 时渲 0 帧却 return 0。现在三者都显式报错并给修法。
- **`--layout` 非法值不再灌进环境变量**（原会在 import 期抛 traceback，argparse 的 choices 报错永远到不了用户眼前）。
- **`_finish_gates` 合并上一轮账本**：单跑 `--stage style/frames/mux/stills` 原先会把自己那一两条门禁直接写盘，把上一轮
  `--stage all` 的 G4–G13 整份覆盖成「本次只查了 1 项」（实测 15 条 → 2 条）。现在写盘前先按内容指纹合并旧条目、
  本轮同名项后写覆盖；`--stage style` 分支里那处「先 write_json 再 finish」的提前落盘也已删除（它让合并只能捡回半成品）。
- **G13 门禁自身失败记 fail**（与 G11/G12 同口径）：原来裸抛会让 `--stage qa` 在写报告前整个崩掉，报告里连
  「这项没查成」都没有。
- **G0/G9 的 skipped 不再冒充 pass**：预检里逐项 `skipped`（tts 没跑、字形范围不完整…）原先只看 errors 就记 pass；
  深检自身抛错原先 detail 固定写「没有 qa_frames.py 或深检失败」，把「没装模块」与「解码 0 帧」混成一句。现在前者
  降级成 skipped 并点名哪几项没执行，后者把真实异常串带进 detail。
- **qa_text_safe 按本片设计参数量**：`draw_subtitle` 用 `visual.subtitle`，而安全区自查仍按模块默认 46px/2 行量——
  设计放大字号或 `max_lines=3` 时，字幕出带查不出来。两处调用点改为传 `subtitle_kwargs(plan)`。
- **web 断点续跑计划变化时**给一行中文 +「删块重渲 / `--no-resume`」，不再甩 ValueError traceback。

### 绘制与排版（filmkit / previewkit / qatext）

- **G13 判据顺序反了**：`gate_result` 先判「skipped 且 checked==0」再判 errors，于是「首帧查到压盖、次帧渲染崩」被记成
  **skipped**，压盖证据整条消失；`checked>0` 但 `boxes==0`（采集钩子失效/框全被裁）还记 **pass**。现在顺序是
  errors → checked==0 → boxes==0 → pass，零框单独记 skipped 并写明原因。
- **预览与成片两套字幕/两套排轴**：`previewkit` 画字幕不传 `visual.subtitle`、排轴不读 `design.pacing`，同一剧本预览
  19.0 s、成片口径 20.5 s，还会画出成片里被降级的构图。现在两处都走同一份参数（预览帧与成片参考帧逐字节相等）。
- **`wav_write` 写坏 WAV**：一维单声道数组 + 显式 `channels=2` 会写出「2 声道、时长减半」的坏文件（4800 采样写成
  2ch/2400 帧），与二维数组 channels 不符时抛错的行为不对称。现在一维且 `channels!=1` 直接 `ValueError`。
- **ASS 字幕 MarginV 竖屏跑到遮挡区**：原硬编码 56（横屏 SUB_BAND 贴底尚可），竖屏底边 1616 时会把字幕放到 y≈1864 的
  系统 UI 遮挡区。现在 `max(56, H - SUB_BAND[3])`——横屏仍 56（逐字节不变），竖屏 304。
- **FrameSink 的 BrokenPipeError 顶掉真死因**：ffmpeg 中途退出时只看到「Broken pipe」。现在先排空 stderr、取 exitcode，
  抛带 ffmpeg 报错的 RuntimeError（实测能看到 `x264 [error]: invalid preset`）。
- **超长字幕静默丢字**：`fit_sub_lines` 降到最小字号仍装不下时返回全部行，`lines[:max_lines]` 直接截掉（100 字丢 10、
  150 字丢 60）而 qa 只是 WARN。现在按「文本+行数+字号」每句只告警一次，写明丢弃字数与修法。

### 设计 DSL / 场景语法 / 叠加层（designkit / stylekit / grammar / compose）

- **avoid 气质只排同值**：「不要明亮」只排 `light`，同属浅底侧、色相带色的 `bright` 仍会被采出来
  （`_required_lightness` 早已把两者当同一侧，两处口径不一致）。现在整侧排除，且 must×avoid 同侧在**采样前**点名互斥。
- **NaN/inf 骗过所有数值门禁**：`_is_num` 接受 NaN/inf，`lo <= nan <= hi` 恒为 False，于是 `pacing.lead=NaN` 一路写进
  plan（`json.dump` 输出非法 `NaN`）。现在 `math.isfinite` 硬校验，超长整数也接住。
- **字幕字色可以不可见**：`visual.subtitle.color` 不在 theme_lint 的 ink/muted/dim/accent 里，`color≈bg` +
  `plate_alpha:0` 时全部门禁全绿、字幕实际看不见。现在按**真实背板**（bg2 以 plate_alpha 合成）算对比度，只在显式
  写 color 时触发（采样器不产该字段，老设计与金帧零变化）。
- **`audio.music.mode: off` 被丢弃**：校验通过但不进 plan，`filmkit.music_plan` 仍按 bpm 出配乐——写「不要配乐」照样有。
  现在 plan 透传 `off`/`file` 两种模式。
- **compose 三个契约漏洞**：`at: 0.0` 被真假值判断当成「缺时间窗」直接 exit 2；`bind` 前缀写错（`shot:s02`）时整层
  **静默丢弃**、退出码仍 0；`at` 写成字符串会在解析窗口时才抛 traceback。现在 `at is None` 判存在、未知 bind 报契约
  错误并点名层号、`bind/at/dur` 类型提前校验。
- **grammar 假降级 + 缺 UTF-8 stdio**：`statement` 是降级表底（DOWNGRADE→自己），只要进过循环就返回「已降级」，
  storyboard 的 reason 写出「降级 statement -> statement」；`__main__` 分支没有 `_setup_stdio()`，Windows 管道下中文
  乱码/`×` 直接 UnicodeEncodeError。两处都已修。
- **`theme_lint({})` KeyError**：契约是「返回问题列表（空=过）」，却直接下标取颜色键——坏主题从「一条问题」变成崩溃
  （`golden_frames.py` 会传空 dict）。现在入口先做 11 个颜色键的结构自检。

### 提案 / 问诊 / 素材画像（propose / intake / matchstyle / critic）

- **`--adopt` 能把草案升成 confirmed**：draft 提案（无 `chosen`）也会写 `status=confirmed`，而 `proposal_state` 仍判
  draft——打印「闸不会再报 stale」是假绿。现在只有已确认提案才允许 adopt，否则退出并给「先 --confirm」的命令。
- **旧 rev 快照被覆盖**：`rev = prev.rev+1` 只读 `proposal.json`，它损坏后重跑算出 rev=1，`makedirs(exist_ok=True)`
  把 `proposals/rev1` 连同候选图静默重写。现在 `_next_rev()` 取「proposal.json 的 rev」与「已有 revN 快照」的最大值 +1。
- **台账并发丢历史**：读-改-写无锁，8 进程并发 `--confirm` 实测只剩 5 条；坏 JSON 被当空表，下次 confirm 直接覆盖整本
  （500 条历史静默清空）；固定 `.part` 临时名并发互相截断。现在加跨进程写锁（O_EXCL + 超时 + 残留锁回收）、坏台账
  先 `os.replace` 备份成 `.corrupt-<ts>` 再重建并告警、临时名带 pid+序号。
- **`--json` 纯度被打穿**：台账撞车告警、`已记录 N 条答案`、`--set/--defaults/--finalize` 的提示都是无条件 `print`
  到 stdout，`json.loads` 直接失败。现在这些行按 `json_out` 走 stderr。
- **`proposal_state` 承诺的 `broken` 档不存在**：坏 `proposal.json`/坏 `design.json` 时 `_load_json` 抛 SystemExit，
  任何直接调用方当场退出。现在捕获后返回 `("broken", 详情)`。
- **只读命令被坏文件卡死**：`intake.py` 无条件 `_load(intake.json)`，文件坏时连 `--questions`/`--recommend`（正是修复
  第一步）都退出。现在只读路径按空单继续并在 stderr 说明。
- **critic 全图失败仍 exit 0**：逐图记 error 行后照样返回 0，`propose.py --critic` 把「一次没评成」当成功。现在全行皆
  error 时退 2。
- **matchstyle 把坏 JSON 说成「文件不存在」**：`edl.json` 写坏时静默退化均匀抽样、还让人去补一份本来就存在的文件；
  `--apply` 对坏 `design.json` 也报「先用 --confirm 冻结设计」。现在区分 ok/absent/broken，坏文件给专属提示；
  顺带修 `--n-frames 0` 的 ZeroDivisionError。

### 音频与声线（sfxkit / scorekit / musicgen / voicekit）

- **极短段平铺死循环**：`_tile` 在段长 `m <= xf` 时 `hop = m - xf <= 0`，`while pos < n: pos += hop` 永不前进
  （实测 `_tile(zeros((16,2)), 48000)` 超时挂死）；m<16 时还会越界报错。现在窗口缩到 `m//3`、`hop = max(1, …)`，
  且 m>=32 与修前逐样本 bit-identical（无契约回归）。
- **bpm 无区间会 OOM/卡死**：`bpm=1e-9` 实测 `MemoryError: Unable to allocate 8.39 PiB`，`bpm=1e9` 25 s 不返回。
  现在 `10 <= bpm <= 1000` 两处硬校验（musicgen / scorekit 同口径）。
- **极短信号 `analyze` 越界**：`f[searchsorted(cum, 0.85)]` 在补零到 256 点后仍可能等于 `len(cum)`。现在夹到末位。
- **PCM_16/PCM_32 有 −0.5 LSB 直流偏置**：这两种位深走 `astype`（向零截断）而 PCM_24 走 `np.round`。现在三种位深统一
  `np.rint`（实测 0.5 存回 0.49996948 → 修后 dc_bias≈1e-16）。
- **声线校准缓存里的 NaN 会污染整段旁白**：`rms_db` 写成字符串 nan 能过 `float()`，命中后 `gain_db=nan` 按「测过」使用，
  坏值还会被写回缓存固化。现在非有限值视为「没测过」，落盘前拒绝非有限值。
- **`voicekit.spec_key` 与 `filmkit.tts_key_v2` 的 trim_db 口径不一致**（`%.1f` vs `round(…,3)`）：默认值哈希相同，
  `trim_db=0.12345` 就分叉。现在统一 `round(...,3)`，四组对拍哈希全等且默认口径字节不变（老缓存不吃亏）。

### 质检门禁与账本（gates / stagewatch / qa_frames / qavmaf / qaasr / preflight）

- **空指纹签核被判「内容一致」**：`str(rec.hash) != str(current)` 在两边都是空串时判相等，QC 报告写 pass——签核绑指纹
  的承诺被空值绕过。现在空指纹拆成两条独立判据（签核自身空 → skipped；当前算不出 → skipped）。
- **内容指纹漏掉设计**：`content_hash()` 只含 script/scenes/engine，改了配色或版式几何（画面真变了）旧签核仍有效。
  现在加 `design`（work/design.json 字节 sha1）与 `design_engine`（designkit/stylekit/grammar 源码指纹），实测只改
  `visual.palette.bg/ink` → 旧 `stills` 签核变 skipped+stale，跨进程连跑 3 次 hash 全等。
- **manifest.json 损坏时新鲜度检查假绿**：`load()` 有 `broken` 标记但 `check()` 直接忽略，stages 为空、一句话不报，
  `--strict-stale` 也过。现在 `manifest-broken` 是硬问题（「新鲜度检查没有执行」），`snapshot()` 写回前清掉标记。
- **qa 阶段不看上游**：`STAGE_IO["qa"].inputs` 为空，重跑 `frames`/`audio` 后 qa 的联系表与深检被当新鲜。现在 qa 的输入
  是 `silent.mp4 / audio.wav / cues.json / timeline.json`（成片两路来源 + 同步对照 + 排轴）。
- **`--require-sync` 覆盖环境变量**：CLI 用 `store_true`（缺省 False）并原样传给 `report()`，把 `--help` 承诺的
  `QA_REQUIRE_SYNC` 覆盖掉——同一开关两条路径语义不同。现在 `default=None`，由 `report()` 自己读环境变量。
- **解码出 0 帧仍报「质检通过」**：闪烁/空窗/同步三门全空 → errors 为空、CLI 退出 0，实际一帧没看。现在帧数 <=0 直接
  `RuntimeError`（render 的 G9 退化为 skipped 而非 pass）。
- **ffprobe / ffmpeg 子进程无超时**：坏文件或卡住的 ffmpeg 会挂死整道门禁。qa_frames 两处加 `timeout=120`、
  qavmaf `_run` 默认 `timeout=300`，超时合成为失败结果继续走既有 fail-closed 分支。
- **账本坏条目被说成「查了没过」**：结论先命中「fail N 项」，把「账本坏了」误导成判据问题，`elif bad_items` 成死分支。
  现在真 fail 用 `counts[FAIL]-bad_items>0` 判，损坏单独走「未判定（这不等于通过）」。
- **归档/耗时写失败静默**：`archive_run` 与 `append_cost` 的 `except OSError: pass` 改为收集原因（render 打 WARN、
  `_stage_end` 的 WARN 分支接住），`--accept` 空指纹时明确提示「这条签核不会算通过」。
- **Windows 管道 GBK**：gates/stagewatch/matchstyle_selftest 入口缺 `reconfigure`；qa_frames/qavmaf/qaasr 的
  `reconfigure` 在 `parse_args` 之后（`--help` 与参数错误路径仍是 GBK）。现在统一前移到入口/argparse 之前，
  库 import 不污染调用方 stdout。

### 素材线（footage / footagekit / footageedit / footageqa）

- **图片素材整条线必挂**：图片源不加 `-loop 1`，`-frames:v n` 只输出 1 帧 → 每镜 1 帧碎片、成片 0.13 s、assemble 报
  「音视频不一致」。现在图片源加 `-loop 1`、无音轨源不抽 wav 并记 `audio=None`。
- **切片失败静默产出短片段**：`filmkit._run` 不检查 returncode，素材比镜头短时静默产出短片段或 0 字节，concat 失败还在
  日志写「0.00s」。现在 cut/concat 判 rc + 输出存在 + 逐镜量时长，偏短点名「素材比镜头短」。
- **混音丢整条音轨**：`add()` 对缺失文件直接 `return`，旁白/环境声整条消失而 QC 只比总线长度看不出来。现在缺省
  `required=True` 抛错并点名轨道（`audio=None` 表示「本来没有」，不算缺失）。
- **F1/F2/F3/F6 四处假绿**：F1 在缺 sources.json / 源没探到 dur 时越界判定根本没执行却记 pass；F2/F3 声明了
  burned_subs/watermark 但解析失败或区间非法时被当「没声明」仍 pass；F6 取「相邻两句之间」的间隙，而时间轴保证首尾
  相接（间隙恒 0）→ 结构上永远 skipped。现在：F1 缺数据记 skipped（写明「先跑 probe」）、F2/F3 非法声明 = fail 并
  点名源、F6 改量「本镜窗口内无旁白的部分」（门槛 0.25 s，实测 27–32 dB pass）。
- **F4 对「成片不存在」记 skipped**，且拿容器时长给缺失那一路兜底 → 无声成片 video==audio → **pass**。现在成片不存在 /
  探测不到流 / 缺音频流或视频流 / 读不到流时长全部 fail。
- **F7 签核指纹覆盖不全**：只含 title/treatment/subtitle/lines/shot/EDL，改配乐音量、`licensing` 或片尾出处卡旧签核
  照样有效。现在指纹含 title/treatment/subtitle/video/audio/pacing/credit/licensing/sources/lines/EDL，规范化序列化
  （dict 排序、list 保序、float 归一到 6 位、`1` 与 `1.0` 同值；path/url 不进指纹——换机器不该失效）。
- **F9 三处**：安全宽与写入端不同口径（边距大时误报全超宽）、docstring 承诺的「不越底边」没实现、pass detail 谎称
  「已按 filmkit.fit_sub_lines 折行」。现在同口径、新增越底边判据（MarginV + 行数×1.2×字号 > 画布高）、detail 写真实机制。
- **concat 列表不转义单引号**：Windows 目录带撇号时会让 ffmpeg 列表提前闭合（叠加「切片失败静默」时完全没声）。现在按
  ffmpeg 官方写法把单引号转义成 `四字符序列`（详见代码注释）。
- **ASS 时间戳 `0:00:60.00` 非法**：百分比格式化把 59.996 打成 60.00。现在先取整到厘秒再拆 h/m/s。
- **不可识别素材**：`probe_file` 对 0 字节 / HTML 错误页返回 dur=0（`check_edl` 因假值跳过越界，到 cut 才炸）；HTTP 200
  的错误页（<1 KB）还会静默落盘成 `dl/xxx.mp4`。现在 ffprobe 读不出流直接报错，产物 <=1024 字节删 `.part` 并报错。

### web 引擎与插件入口（webengine / index.js）

- **断点续跑只按「块文件存在」复用**：改了页面画面、帧率、chunk_s、crf、preset 后旧块被静默拼进新片（实测把 30fps
  旧块当 60fps 片的块复用，日志照打 60、exit 0）。现在块目录落 `_plan.json` 指纹（页面资源/帧率/区间/块长/crf/
  preset/画布/style），不一致即拒绝复用并指路「删块重渲 / --no-resume」。
- **`render_full(fps=)` 在 `style=None` 时被静默丢弃**：`full --fps 60` 对 30fps 页面 exit 0 出 30fps 片。现在显式校验。
- **textqa 契约错误抛裸 Playwright Error**：`--from >= DURATION` 或页面没导出 `window.qaText` 时 traceback + exit 1，
  与「检出文字缺陷」同码。现在包成 RuntimeError → CLI exit 2（要改页面/环境）。
- **页面 cue/event 静默跳过**：`getCues()` 里的非对象条目、缺 `t` 的 visual event 原先 `continue`，cues.json 少提示点、
  音画同步少一条事件而门禁看着全绿。现在 `ValueError` 并点名第几条。
- **`snap` 负数/NaN 时刻**：负数被当第 0 帧截下来、NaN 抛不可读 TypeError、`--every nan` 只截 1 张还 exit 0。现在入口
  校验「非负有限秒数」。
- **插件 frontmatter 少校验技能名**：DSH 0.2.x 对候选名 `validateCandidate` 是**抛错**（不是跳过），一个不合法的
  `name` 会让整个 provider 的 `list()` 失败、自带技能全部消失。现在与官方同口径 `SKILL_NAME_RE`，非法就跳过该技能并告警。
- **invocation 取值读不懂时静默退回「都可调用」**：官方 `frontmatterBoolean` 是抛错。现在解析失败返回 undefined
  （frontmatter 非法 → 该技能跳过），旧驼峰键显式拒绝。

### 仓库工具（estimate / golden_frames / audio_similarity / silhouette_qa）

- **`golden_frames` 缺省基线不看生效 profile**：竖屏环境 `--check` 拿横屏基线比像素 = 假 FAIL；`--write` 把竖屏像素
  静默写进横屏基线文件 = 原基线被覆盖。现在按 `--layout` 或 `VIDEO_STUDIO_LAYOUT` 选基线；`--write` 跨环境覆盖时把
  环境差异写进 `notes`（只提示不阻止）。
- **`estimate` 把坏 timeline 当真**：total 写成非数字 / frames 为 null 被当成真实帧数，报告 frames=0、磁盘 0、不报错；
  `min_dur:NaN` 一路到 `int(round(nan))` 抛 traceback；`--rerender inf` 把 Infinity 写进 JSON；crf 写成字符串原样透出
  而磁盘按 17 算。现在字段校验（非有限正数就退回剧本粗估并告警）、`--json` 类型稳定、退出码 2。
- **`audio_similarity` 三个假绿**：C1 只判 duck>=3.5 而契约是 3.5–5.5（配乐一抖一抖仍 PASS）；B 组缺前置，空轨/
  全静音时「两个空数组相等」让 B1/B3 天然 PASS；`--dur 0/NaN` 在深处抛 traceback 与「阈值不达标」同码。现在 C1 区间
  判定、新增 B0 非静音前置、参数阶段 `ap.error`（exit 2）。
- **silhouette_qa 的 G13 撞名**：改标识 **S13**（判据/阈值/退出码零改动），并在 docstring 注明「离线检查编号，不进
  render.py 的 gate matrix」。

### schema / 文档 / 体检验收

- **新增仓库体检第 17 项「包面清单完整」**：README 的 `## 文件结构` 是用户与 Agent 认识仓库的唯一地图，而它漏了 7 个
  脚本、4 个工具、5 篇 references 与 4 项资产——第 7 项只能查「写出来的路径存不存在」，查不到「存在的文件有没有被写
  出来」。现在结构块必须覆盖每个受管文件（已按实际补齐）。
- **新增仓库体检第 18 项「文档命令行开关一致」**：文档就是 Agent 的行动依据，把 A 脚本的开关写到 B 脚本上、参数改名后
  文档没跟，都会让「照文档抄」直接 argparse 报错。现在按行切段归属脚本、逐个核对 `--flag` 真的存在于该脚本源码
  （实测全仓 308 处引用 0 误报）。
- **第 14 项「断言条数一致」扩到 references/ 与 studio.py**：旧清单只扫 SKILL/README/分发页/CI 注释，于是
  `audio.md`/`audio-variation.md` 停在 77、`quality-gates.md` 停在 85、`script-index.md` 停在 97，`studio.py` 的
  `check` 子命令描述也写死过条数——全部静默漂移。现在这些都纳入扫描，并在扫描前剥掉「第 54 条」这类序数引用
  （旧正则只排除「第54条」无空格写法，文档普遍写成「第 54 条」，一扩范围立刻假红）。
- **第 14 项也查「全 PASS（N 条）」「（当前 N 条）」两种旧写法**：只要一行在讲 selfcheck/自检/回归且出现 2~3 位数 + 条，
  那个数就必须等于 `CASES` 真值。
- **schema 契约与执行器对齐（四个文件）**：design 补 8 处必填（label/pitch/family/align/detail/enter/inset/item_stagger）、
palette 接受 `#rrggbb`、`music.bpm` 收紧到 40–220 数字、`voice` 按 mode 分支（edge_id 才要求 map/jitter/max_distinct）；
film 补 `voice.max_distinct` 上限 8、persona 标注已废弃、`music.mood` 补 `tense`；footage 补 `licensing` 块
（F8 唯一逃生口，原先 schema `additionalProperties:false` 会把合法配置判非法）、`sources[]` 要求 path/url 二选一、
`subtitle.family/spacing`；proposal 补 `scriptHash/scriptPath/intake/ledger`、删掉执行器从不写的 `rejected`。
另把 `design_to_plan` 不消费的字段（size/fps/segments/beats/hold_policy/cues/sections/file/arranger）统一标注
「保留字段，不进渲染计划」并写清真源——旧描述让人以为写了有用。
- **`studio.py` 的子命令描述改为从 `selfcheck.CASES` 现读条数**（曾写死「76 条」「85 条」两个过时数字，条数一涨就成了
  假话）；`--report` 措辞改成「只写 work/style_profile.json 快照，不改 design/footage」（与实现一致）。
- **文档口径按实现更新**：`--stage tts` 会顺带排一次轴；`--cost` 不传就不记（「`--stage all` 自动记」是错的）；
  `--preview` 只支持 PIL 引擎、与单 stage 互斥、秒数下限是一帧；批量开关的透传/互斥语义；素材线门禁表补 F4/F6/F9 的
  skipped 条件、F7 指纹字段、`--stage all` 实际只跑 7 个阶段；音频验收表按工具实际编号重排（A0–A3 / B0–B3）并把实测值
  更新到当前口径；G13/S13 的编号映射补进 `references/quality-gates.md` 的两套编号表。
- **`tools/selftest_noscipy.py` / `tools/scenes_hybrid_selftest.py` 补 UTF-8 stdio**：Windows 管道默认 gbk，
  箭头/破折号/勾号这类字符会 UnicodeEncodeError 直接崩（实测修前输出乱码，修后正常）。

### 验证

```
python tools/ci_check.py                 # PASS 18 / FAIL 0 / SKIP 0
cd skills/video-studio/scripts && python selfcheck.py   # PASS 101 / FAIL 0 / SKIP 0
python tools/footage_selftest.py         # PASS 7 / FAIL 0
python tools/golden_frames.py --check    # 3 帧像素一致（横/竖/构图四套基线）
python tools/audio_similarity.py --strict # STRICT PASS（A/B/C/D 四组）
python webengine.py --selftest           # 36/36（真起无头浏览器）
node tools/plugin_entry_check.mjs        # PASS（provider 注册 + list/get）
```

新增的 4 条回归断言：**101** 局部 stage 不覆盖上一轮交付账本（实测 15 条 → 2 条）／**102** schema 必填与
`validate_design` 对齐（8 处漂移，逐字段删除后两边都必须报错）／**103** `voice mode=wav` 必须能转计划
（原 `KeyError 'map'`：`validate_design` 对 wav 只要求 id，`design_to_plan` 却无条件读 map/jitter/max_distinct）／
**104** `lines[].persona` 已废弃（`voicekit` 删掉 `PERSONA_IDS` 后 filmcheck 那段枚举校验恒不执行，
写 persona 的 film.json 契约全绿、到 TTS 阶段才 ValueError；现在显式报 `removed_persona`）／**105** 横屏文字越出 SAFE
必须被钳回（采样器 `bias.x` 允许 -150，hero 左缘可算到 60px < SAFE 64px；`_fit_px` 原来横屏直接原样返回，G13 于是报
24 处「越出安全区」——门禁是对的、渲染器没兜住。现在钳位对横屏也生效，但**越界才钳**，SAFE 内像素不动，四套金帧
基线不受影响）。

另用一份 29 s 夹具片在**两条不同设计**上各跑通一次 `--stage all`（`--vmaf sample` 与 `--vmaf off` 各一次）：
容器 1920x1080@30 / h264+aac / 31–32 s、响度 -16.3 LUFS / 真峰 -1.4 dBTP、锐度比 1.02、VMAF 97.24–97.26 /
SSIM 0.9977、ASR 字符召回 0.885–0.926、G13 版式文字冲突 0 处压盖；门禁 pass 11–13 · fail 0 · skipped 1–3
（skipped 全是人工签核与显式关闭的 VMAF；G13/S13 相关的两轮回归都覆盖到了）。

> 端到端冒烟里发现并当场修掉的最后一个真 bug：**采样器允许 `visual.bias.x = -150`，但 hero 左缘因此算到 60px，
> 低于 SAFE 左界 64px** —— G13 报 24 处「越出安全区」。门禁没错，错的是渲染器没兜住（`_fit_px` 为保金帧在横屏
> 直接原样返回）。修法是「越界才钳」：SAFE 内的文字一个像素不动（四套金帧基线全部 OK），越界的推回边界并记进
> `_CLAMPED` 诊断表；新增自检第 105 条钉住这个方向。
## 2.7.2 — 版式文字冲突门禁（G13）+ 字幕折行同一真源（F9）+ 场景模块来源可见

一次真实返工的复盘：一部 19 分钟的片子里**整片字压字**（章节卡的 kicker 压在章节名上、
要点列表的标题压住小标签），而 G0/G4–G12 与 F1–F8 全部通过。原因是三条：

1. filmkit.qa_text_safe 只量**字幕**，没有任何门禁**看任意两个文本框是否相交**；
2. 十个构图各自摆绝对 y，hero 有"按字号把 kicker 顶上去"的钳制，list/chapter 各写一套，
   其中 chapter 直接硬编码 410（落在 68px 标题的 ascent 里），list 还缺 bias 偏移；
3. 素材线的 ASS 字幕用 WrapStyle:2（不自动折行），长旁白横穿画面并撞上叠加层，
   而 PIL 路线的 fit_sub_lines 根本没被 ASS 复用——两套排版实现，其中一套没有门禁。

本版收口：

- **新增 G13 版式文字冲突门禁**（scripts/qatext.py + render.py::_qa_text_layout_gate）：
  在 _draw_text（所有文字的唯一出口）登记最终落笔矩形，逐场景重渲关键帧后判定
  相交（≥较小框 18% 即 error）、越出 SAFE、压进字幕带；hud/number/decor 角色豁免。
  三档语义与其它门禁一致：查了且有冲突 = fail；**没有采集钩子 = skipped 并额外告警**（不是 pass）。
- **版式纵向流收敛**：抽 _text_flow_kicker_y() 作为 kicker 定位的唯一实现，
  hero/list/chapter 共用；kicker 与标题同文时只画一次；list 不再把正文前 18 字当大标题。
- **ASS 字幕折行**：footageedit.write_ass() 现在按像素宽折行（与 filmkit.text_w 同一把尺），
  并逐级降字号，保证每条字幕 <= 2 行、每行 <= 安全宽；新增 **F9 字幕排版门禁**（每行 <= 安全宽、<= 2 行）。
- **场景模块来源可见**：加载后打印 [scenes] <绝对路径> sha1=<8位>（技能内置）；
  新增 --strict-scenes：剧本目录有 scenes.py 却回落到内置版时直接失败。
  （实测事故：改了工程目录的 scenes.py 没生效，画面还是旧版式，日志里一个字都没提。）
- 自检 **100 条**（新增 3 条：G13 判据、采集钩子、章节卡/要点列表版式回归），
  仓库体检 **16 项**（新增 G13/F9 注册与采集钩子的一致性检查）。
- 重录横屏/竖屏/构图层金帧基线（版式修正是有意改动，像素必然变）。

# 更新日志

版本号规则：`主.次.修订`；技能正文（SKILL.md / references / scripts / assets）有实质改动才升次级。

**Git tag 约定（v0.8.0 起统一）**：每个发布版本打 annotated tag，名字**一律带 `v` 前缀**（`v0.8.0`），
与 `package.json` 的 `version` 字段只差前缀。历史上曾同时出现 `0.7.1` 与 `v0.7.1` 两种写法
（前者指向一个未推送的孤儿提交，已删除），此后不再产生不带 `v` 的 tag。

## 2.7.1 — 全面审查：修 11 个真 bug（门禁假绿 / 静默丢弃 / 指纹失效）并补 5 条回归（2026-11-20）

> 这轮是对整个仓库（4 个域：渲染内核 / 文档与 CLI 契约 / 插件与 JS / schema 与工具）的全面审查。
> 主线索是"门禁与指纹有没有真的在查"：审计出 11 个真 bug，其中 6 个属于**静默失效**——
> 门禁该 fail 却记 skipped、签核该失效却照旧有效、契约该报错却无声丢弃、缓存该重算却复用跳过记录。
> 连同 12 处文档与契约不一致一起修掉，并给最要命的 5 条补了自检（92 -> 97 条断言）。

### 修：跨类别隐式互斥在采样前点名

> 起点是一条照文档抄就会踩的路径：问诊按推荐答了「明亮活泼」，提案 brief 里写「深蓝」。
> 深蓝锚点自带暗底、明亮活泼要浅底，两条要求互斥；旧实现每个候选都必然违规，
> 重采样 50 次后只抛一句「气质='dark' 不满足 must_have「明亮活泼」」——
> 用户看到的是"采样失败"，根因（两条要求互斥）一个字没说，还会被"用 --seed 固定后重试"误导。

| 项 | 行为 |
|---|---|
| 根因 | `_PALETTE_ANCHOR` 的每个配色词都自带明暗（深蓝=暗底、暖纸=浅底），而 `_make_design` 里 `dark = anchor` 写在气质分支之后；两者相反时采样必然失败 |
| 旧行为 | 重采样 50 次 -> `ValueError`：只报最后一条被拒原因，不说互斥，也不说该删哪条 |
| 新行为 | `designkit._resolve_constraints` 在**采样前**比对配色锚点的明暗与气质约束的明暗要求，互斥时直接报错：点名两个词、说清冲突在明暗上、给出三种改法（去配色 / 换成同明暗的气质 / 换成同明暗的配色词） |
| 覆盖面 | must_have 侧（深蓝+明亮活泼、暖纸+深色）与 avoid 侧（深蓝 + avoid 深色、暖纸 + avoid 浅色）都拦 |
| 不误伤 | 同明暗组合照常采样：深蓝+深色、暖纸+明亮活泼、只写配色、只写气质 |

### 同时修掉的其它 10 个真 bug（全部有复现或反证）

| # | 位置 | 症状（改前） | 修法 |
|---|---|---|---|
| 1 | `render.py` GateLedger / `_sources()` | 传的是 `--scenes` 原始值（缺省空串）而不是解析后的路径，默认用法下 `inputs.scenes` 恒为 `missing`：**改了场景代码，旧签核照样有效**、stagewatch 也不报 stale | 改用 `script["_scenes"]`（解析后的绝对路径）；自检 94 用"改一行内容指纹必须变"钉住 |
| 2 | `render.py` G7 | `sub.srt` 存在但为空（字幕全丢）时记 **skipped**，detail 还写"没找到 sub.srt"——文件明明在 | 拆三态：不存在=skipped / 空=fail / 条数不符=fail；自检 95 |
| 3 | `render.py` G8 + `filmkit.qa_report` | 靠 warnings 里有没有"黑帧"两个字判断，于是"检测未执行"和"检测到 2 段"被同一分支记 skipped：**真发现长黑帧也 fail 不了** | `qa_report` 返回结构化 `black_segments`，G8 按 None/0/>0 三态判；自检 96 |
| 4 | `render.py` `_finish_gates` | `gates.json` / `QC-REPORT.md` 写失败只打 WARN，**退出码仍 0**：交付凭据没生成却算通过 | 写失败记 `deliver` fail 并进 errs，退出码非零 |
| 5 | `intake.py` `--check` | 契约是"只校验"，实现把 `save()` 写在 check 之前：**只读检查会创建/改写 intake.json**，连 mode/status 一起覆盖 | 只有显式 `--set/--defaults` 才落盘；自检 97 |
| 6 | `compose.py` 退出码 | docstring 承诺"2 = 契约错误"，`main` 里一律 `return 1`，调用方按退出码分流永远失败 | 契约错误 `SystemExit(2)` 且保留消息；`main` 透传整数 code（实测坏 overlay.json -> 2） |
| 7 | `render.py` `--batch` | 与 `--preview/--stage/--gate/--run-id/--vmaf/--no-preflight` 无互斥：`--batch x.json --preview 15` 会**真跑全量成片**而开关全部静默丢弃；`--layout portrait` 父进程竖屏、子进程横屏 | 开跑前拒绝冲突开关；`--layout` 透传子进程 |
| 8 | `SKILL.md` frontmatter | description 里有 ASCII `": "`，**不是合法 YAML**：官方 dsh-skill-filesystem 会判 invalid 并静默跳过该技能，而本插件自带解析器与 ci_check 正则都读得懂——仓库全绿、换 provider 就挂不上 | 改成破折号；ci_check `t_manifest` 加"未加引号标量不许含 `: `"的守卫（PyYAML 已验证 OK） |
| 9 | `assets/web` + `webengine.py` | 文字质检的空窗口（`t0 == t1`）被放行：只采 1 点、返回 frames:1，看起来"零缺陷"；`index.html` 的 `window.FK.boot()` 没判空，engine.js 加载失败时 `__BOOT_ERROR__` 永远写不进去 | `end <= start` / `b <= a` 双双抛错；boot 前判空并把"engine.js 未加载"写进 `__BOOT_ERROR__` |

| 10 | `compose.py` 叠层 | `overlay.json` 里写错 png 路径的那一层被**静默丢弃**：不报错、不进 `overlay_audit.json`，成片少一个元素没人知道 | 缺图记契约错误并 `exit 2`（与 docstring 承诺的"2 = 契约错误"一致），逐层打印缺失路径 |

### 文档与契约一致性（12 处）

- `SKILL.md §1` 五步上手补问诊（旧示例直接 `propose.py --brief ...`，照抄会被问诊闸拒），说明"不传 `--brief` 时读 `work/intake.brief.txt`"与 `--no-intake` 留痕；`README.md` 最短路径同步。
- 断言数 92 -> **97**：`SKILL.md` / `README.md` / `marketplace-entry.json` / `ci.yml` / `script-index.md` 全部对齐（ci_check 第 14 项守着）。
- 叠加预算四处口径（15% / 18% / 20% / 30%）统一成：**设计目标 ≤15%、机器审计 warn 20% / fail 30%**（以 `compose.OVL_AREA_WARN/FAIL` 为准），`SKILL.md` / `intake.py` / `hybrid-overlay.md` 同步。
- `README.md` 两处把 G13 说成"每个候选必经门禁"——实际是仓库离线工具（`tools/silhouette_qa.py`，selfcheck 第 55 条守判据），改为如实描述。
- `README.md` 用 `python` 跑 `.mjs` -> `node`；`ci.yml` 注释"14 项汇总" -> 15 项。
- `ci_check` 编号：`SKILL.md` 把"第 12 项 film.json 契约"和"第 13 项 footage.json 契约"并成一项，已拆开。
- `gates.py` 模块 docstring 的签核路径 `out/signoff.json` -> `work/signoff.json`（实现与其它文档都是 work/）。
- `footage.md` 标题"八个阶段" -> 十个（`--stage all` 跑 9 个，`locate` 是准备阶段）；`pitfalls.md` / `SKILL.md` 的"4 个 bug 复盘" -> 5 个。
- `SKILL.md §9` 参考资料漏列 `hybrid-overlay.md`（正文 3 处引用它，且它是默认形态的细则文档）——补上。
- `schemas/footage.schema.json` 的 `audio` 块是 `additionalProperties:false` 但漏写 `trim_silence`，而 `footage.py` 真的读它（默认 true）——代码支持、契约判非法，已补声明。
- `film.json` 的 `bar` 是保留字段（`render.py` 的 `build_timeline` 不传），却曾被用来豁免 timeline 漂移对账：写上 `bar` 就**关掉对账**。已删豁免并标 inert（写了会 WARN"当前不生效"）；夹具里的 `"bar": 0` 一起清掉，夹具重新是 0 error / 0 warning。
- `filmcheck` 降级分支文案说"只做了 fps 枚举校验"但实际什么都没查：现在**真的**用白名单校验 fps（`fps=45` 立刻 bad_video）；`qa.vmaf.pass/warn` 补 `max 100`；`voice` 从整块 open 改为字段表（`jitterr` 这类拼写错误会报 unknown_key）。

### 回归（新增自检）

- `SKILL.md §1` 的五步上手补上问诊这一步（旧示例直接 `propose.py --brief ...`，在问诊闸上线后
  照抄会被拒），并说明「不传 `--brief` 时 propose 读 `work/intake.brief.txt`」「`--no-intake` 可跳过并留痕」。
- `README.md` 最短路径的 proposal 命令改成读问诊 brief；旗舰示例里那句与默认气质冲突的「深蓝」去掉。
- 自检 92 -> **97** 条：第 93 条「配色锚点与气质互斥（采样前点名，不靠重试）」、
  断言报错包含两个冲突词与"暗底/浅底"、三种互斥都被拦、同明暗组合不受影响，
  并用"把 `_make_design` 换成会炸的探针"证明检测确实发生在采样之前；94 场景代码进内容指纹、
  95 G7 字幕三态、96 G8 黑帧结构化、97 intake --check 只读。
- `references/script-index.md` 的断言清单补 91–97。

### 验收

| 项 | 结果 |
|---|---|
| `python skills/video-studio/scripts/selfcheck.py` | `PASS 97 / FAIL 0 / SKIP 0` |
| `python tools/ci_check.py -v` | `PASS 15 / FAIL 0 / SKIP 0`（含「断言条数一致」与 npm pack 卫生） |
| `python -m ruff check .` | 全绿 |
| `node tools/plugin_entry_check.mjs` | PASS（provider 注册 + list/get） |
| `python skills/video-studio/scripts/webengine.py --selftest` | `36 项 PASS`（含改后的 boot 守卫与空窗口拒绝） |
| `python tools/footage_selftest.py` | `PASS 7 / FAIL 0` |
| `python tools/golden_frames.py --check` / `--compose --check` | 横竖屏金帧与 10 类构图基线全部 OK |
| 互斥用例 | 深蓝+明亮活泼 / 暖纸+深色 / 深蓝+avoid 深色 / 暖纸+avoid 浅色 均在采样前报错；深蓝+深色、暖纸+明亮活泼、单独深蓝、单独明亮活泼 照常出 3 个候选 |
| 「深蓝」10 连跑 | 10/10 成功（只写配色时不受影响，README 的 10/10 说法仍成立） |

---

## 2.7.0 — hybrid 默认形态改为「素材打底 + 小面积叠加」，并加素材预算 / F8 门禁（2026-11-20）

> 起因是一次真实事故：6 分 25 秒的片子在问诊里答了 hybrid，产线路由却仍指向「素材段 + 图文段按段拼接」，
> agent 照着命令做出一版整屏主题卡；同时全片只用了 2 个素材源，F1..F7 没有一条关心"画面种类够不够"。
> 这一版把"默认该走哪条"钉进代码与文档，并给素材量补上门禁。

### 变更：hybrid 默认形态 = 形态 3（素材打底 + 小面积叠加）

| 项 | 行为 |
|---|---|
| 默认链路 | `footage.py --stage all`（底片/混音/字幕）→ 写 `overlay.json` → `compose.py --stage all`（叠层 + 烧字幕 + 两遍 loudnorm） |
| 形态 1（按段拼接） | **保留**，但必须显式 `--hybrid-form 1`（素材段 `footage.py` + 图文段 `render.py` + `concat`） |
| 默认形态不需要 | `propose.py` / `matchstyle.py` 只服务形态 1 |
| 问诊 | `intake.py` 新增 `--hybrid-form {3,1}`（默认 3）；形态落盘 `intake.json` 的 `hybridForm`；`--finalize` 打印「形态: 3」与 compose 命令 |

### 新增：素材预算 + F8 素材多样性门禁

- `footagekit.source_budget()` / `source_usage()`：推荐 **3 个独立来源/分钟**、硬下限 **2 个/分钟**、
  绝对下限 **3 个**（两条线各自向上取整后夹绝对下限）。
- 门禁 `footageqa.f8_source_variety`（已注册进 `GATES`，素材线门禁集 F1..F7 -> **F1..F8**）：
  `distinct < 硬下限` -> fail；`< 推荐` -> pass + warning；单源连续 ≥3 镜 / 重复取景窗 >0 -> warning；
  `footage.json` 写 `licensing: {allow_sparse_sources: true, why: "..."}` 才记 skipped。
- `footage.py` 新增两个逃生口：`--allow-sparse-sources`、`--allow-missing-sources`；
  **EDL 阶段就用预算拦**（低于硬下限直接 SystemExit，不等切完镜）。

### 新增：`compose.py` 叠加预算审计

`audit_overlay()` / `layer_coverage()` 在叠之前量每层 PNG 的不透明覆盖率，判四条：单层面积 >=30% fail、
>=18% warn；每句 >=3 层 fail；覆盖句数 >=95% fail、>=80% warn；时长覆盖 >=60% warn。
封面/章节层须声明 `"role": "cover"`（<=3 层、面积 <=65%）。`--allow-overlay-budget` 可放行（仍记 error），
审计结果落 `work/overlay_audit.json`。

### 文档与流程

- `SKILL.md`：§0.1 写明"技能默认形态 3（代码默认同此）、形态 1 需显式 `--hybrid-form 1`"；§0.1.1 补
  "matchstyle 只服务形态 1"；§4 补 F8 判据与素材预算公式；§10 补 `--hybrid-form` 与 `footageqa` 的 F8。
- `references/hybrid-overlay.md`：§0 前加默认形态说明；新增「叠加预算审计」一节（四条判据 + role=cover）。
- `references/footage.md`：新增「素材预算」与「公有领域素材抓取配方」两节；门禁表补 F8（标题改 F1–F8）。
- `references/change-impact.md`：补"改了 overlay / 叠加预算要重跑什么"。
- `README.md` / `SKILL.md`：断言数 90 -> **92**、仓库体检 14 -> **15** 项、版本徽章 2.6.0 -> **2.7.0**。

### 验收

| 项 | 结果 |
|---|---|
| `python tools/ci_check.py` | 检查项 14 -> **15 项**（新增「素材预算与 hybrid 形态路由」） |
| `python skills/video-studio/scripts/selfcheck.py` | 用例 90 -> **92 条**（新增 91 hybrid 默认形态、92 素材预算与 F8） |
| 素材抓取配方 | Commons API / thumb 路径 / 429 退避 / 验真 / 取景两种配方 入库 `references/footage.md` |

---

## 2.6.0 — hybrid 第三种形态「素材打底 + 小面积叠加」，并修 4 个实测真 bug（2026-11-19）

> 起因是「自己画和素材结合」连做两版都被判定不好看：第一版图文段占 88% 时长是整屏卡片，
> 被指"割裂"；第二版按 matchstyle 把图文段锚成素材的暗调，仍被指"还是不太行"。
> 第三版换思路——**素材就是画面，自绘只做必要的那一点**——一次过。
> 顺带查出 4 个会让画面悄悄变坏、且不报错的 bug。

### 新增：`scripts/compose.py`（hybrid 形态 3 的合成入口）

把「素材打底 -> 按时间窗叠 overlay -> 烧字幕 -> 两遍 loudnorm」做成受支持的一等入口，
取代手写 ffmpeg 拼接（手写会漏 loudnorm，实测出过 -25.6 LUFS 的成片，容器/帧级门禁都查不出来）。

| 项 | 行为 |
|---|---|
| 契约 | `overlay.json`：`layers[]` 各带 `png` + `bind: "line:<id>"` / `at` + `x`/`y` + `fade` |
| 时间窗 | 优先 `bind`（绑该句旁白起止，改台词自动跟随）；`at` 无 `dur` 时挂到下一句起点 |
| 帧对齐 | 出片前核对 `Σ镜头帧数 == round(total*fps)`，不等直接报错（不允许"差半秒也能出片"） |
| 响度 | **强制**两遍 loudnorm，目标 TP 默认 -2.2（AAC 会抬高真峰 0.5~1.1 dB） |
| 质检 | `--stage qa` 自动把镜头切点传给 `qa_frames --shots`，硬切不再误报闪烁 |
| 分阶段 | `overlay / silent / audio / compose / qa`，可断点重跑 |

### 新增：`assets/scenes_hybrid_template.py` + `tools/scenes_hybrid_selftest.py`

「包装内置渲染器」的正确写法模板（只 patch `_plate` 垫素材纹理），把三个坑固化成断言：
**先留原件**（`_ORIG_PLATE`）→ 否则递归爆栈；**返回副本**（`.copy()`）→ 否则缓存被就地绘制、
帧依赖渲染历史；**缓存键与选素材用同一索引** → 否则不同进程命中不同素材。

### 新增：`references/hybrid-overlay.md`

hybrid 三形态对照表（按段拼接 / 整屏覆盖 / 小面积叠加）、**自绘占比预算**（面积 ≤15%、
每句 ≤1 元素、覆盖 ≤80% 句数）、素材治理四配方、素材时长预算、matchstyle 适用边界、实测坑位表。

### 修复

| # | bug | 表现 | 修法 |
|---|---|---|---|
| 1 | **切镜按秒切，逐镜帧取整累积** | 24 镜累积 **0.469s**，越到后段字幕/叠加层越落后画面；还被帧级质检误报成"单帧闪烁" | `cut_shots` 改为按**累计帧**切；`check_edl` 增加帧数合计校验 |
| 2 | **`loudnorm_two_pass` 默认 TP 留不够余量** | 目标 -1.5 -> AAC 后实测 **-1.0 dBTP**，正好压在门禁线上 | 默认改 **-2.2**，`assemble` 同步；docstring 写明 AAC 抬升幅度 |
| 3 | **`qa_frames` 把硬切误报成单帧闪烁** | 素材线切点前后两帧结构不同，二阶差分必然尖峰 | 新增 `--shots` 切点白名单：切点 ±0.12s 内降级为 warning 并**留痕**（`flicker_shot_cut`） |
| 4 | **`matchstyle` 会悄悄改掉设计意图** | 素材 luma=0.12（暗）+ 用户选的"明色"设计 -> 锚成近黑底，等于改需求 | 新增 `_day_night_conflict`：明暗族相反时**警告 + 三条出路**（不阻止），`day_night_conflict` 字段可机读 |

### 文档与流程

- `SKILL.md`：§0.1 hybrid 条目改为**三形态 + 判断法**（去掉"没有一键命令/只能按段拼接"的旧说法）；
  §0.1.1 补"形态 3 下基本不需要 matchstyle"与警告处理顺序；§10 脚本表加 `compose.py`。
- `intake.py`：hybrid 选项文案与 hint 改为"素材打底 + 只叠必要信息（默认推荐，自绘 ≤15%）"。
- `README.md` / `SKILL.md` / `marketplace-entry.json` / `.github/workflows/ci.yml`：自检条数 85 -> **90**。

### 验收

| 项 | 结果 |
|---|---|
| `python tools/ci_check.py` | **14/14 PASS** |
| `python skills/video-studio/scripts/selfcheck.py` | **90/90 PASS**（新增 86–90 五条） |
| `python tools/footage_selftest.py` | 7/7 PASS |
| `python tools/matchstyle_selftest.py` | 5/5 PASS |
| `python tools/scenes_hybrid_selftest.py` | 6/6 PASS（新增） |
| `python qa_frames.py --selftest` | 22/22 PASS |
| `compose.py` 端到端（真实工程 186s 片） | 出片 186.133s / 102.1 MB，**闪烁 0 / 空窗 0 / PASS** |

---

## 2.5.0 — hybrid 不再给素材叠色：新增 `matchstyle.py`，让图文段向素材看齐（2026-11-19）

> 起因是「选了自己画 + 素材剪辑结合时，不需要再加颜色主题，会在素材上叠一层颜色，
> 看着怪、素材也不清晰」。定位结论：**技能里没有"自动给素材上色"的代码**——
> `footage.py` 从不读 `design.json`，素材画面只由 `treatment`（crop/scale/pad/color）决定。
> 那个色罩是"为了统一风格"在素材上叠整帧主题层的人为做法。所以这次修的是**方向**：
> 素材保持原色，把图文段的配色锚到素材上。

### 新增：`scripts/matchstyle.py`（hybrid 专用）

| 项 | 行为 |
|---|---|
| 抽样 | 按 `work/edl.json` 只抽**成片真会用到**的镜头（每镜 35%/75% 两点）；没有 EDL 才全片均匀抽，并在报告里声明来源 |
| 统计 | 逐帧取中位色相（饱和度加权圆均值）/ 中位饱和 / 中位明度 / luma；不用算术平均（黑场与天空会把均值带跑） |
| 明暗 | `luma < 0.35` 记暗底，与 `stylekit.is_dark` 同一判据；暗素材配浅底 = 两部片 |
| 配色 | 喂 `designkit._solve_palette_retry((hue, sat, val, dark))`，色相全收、饱和度默认 ×0.6（`--sat-damp`）、明度映射进 `_PALETTE_SPACE`；求解失败逐档退让（降饱和→空间中值→熄灭饱和），**不回落固定配色** |
| 画幅 | 读 `build_treatment_filter` 真实的 scale/pad，比自绘段 40/44px；`--align-bars` 把素材可见高算到自绘画幅（宽高比放不下时如实说明差多少） |
| 落盘 | `design.json` 的 `visual.palette`（11 色）+ `footage.json` 的 `treatment.letterbox_color`（同族近黑）+ 可选 `treatment.scale`；**不动 `treatment.color`**（那是素材自己的调色，上色罩会让测量跟着偏） |
| 闸门 | 写盘前跑 `validate_design` + `design_to_plan`（含 `theme_lint` 对比度门槛）；任一不过 → **零写入**退 2 |
| 备份 | 覆盖前存 `work/backup/*.before-matchstyle.json` |
| 退出码 | 0 成功 / 1 抽帧统计失败 / 2 前置条件不满足（缺 footage.json、缺 design.json、配色无解） |

### 文档与提示语：把"叠信息层"这句错的删掉

- `SKILL.md`：§0.1 的 hybrid 条目改为"按段拼接 + 素材不叠色"，新增 **§0.1.1 hybrid 的一致性**；
  §10 脚本表加 `matchstyle.py`。
- `references/footage.md`：hybrid 段给三步命令（`--report` / `--apply --align-bars` / `propose --adopt`）；
  补一条"`treatment.color` 只统一素材之间的色差，别写成向主题看齐的色罩"。
- `references/proposal.md`：hybrid 提示改为"只决定图文段外观，冻结后跑 matchstyle"。
- `intake.py`：hybrid 选项文案与 hint 去掉"素材打底 + 代码叠加信息层"；
  `MODE_ROUTES[hybrid]` 改为"按段拼接 + 先跑 matchstyle"。
- `propose.py`：`mode=footage` 的提示改"仅供 hybrid 的**图文段**参考"；新增 `mode=hybrid` 专门提示。
- `studio.py`：加子命令 `matchstyle`（薄门面只转发，不另立规则）。

### 验收

| 项 | 结果 |
|---|---|
| `python tools/matchstyle_selftest.py` | 5/5：抽样色相≈合成源 210° / `--report` 零写入 / `--apply` 同族且过 `theme_lint` / 缺 design.json 退 2 零写入 / `--align-bars` 可见高贴到 996 |
| 素材是否被上色 | 断言 `treatment.color` 不被写入；改后 `letterbox_color` 的 luminance < 0.05 |
| `--align-bars` 左右黑带回归 | 首版只改 `scale`，640x360 素材对齐 996 高后右侧冒出 150px 黑带（实测左右列均值差 1e-2 级 → 现在断言 `crop` 存在且取景窗宽高比与目标画幅差 <1%）；修法：对齐时同步收缩 `crop`，让 pad 只补上下 |
| 亲眼核对 | 素材帧上下 42px 近黑（0x0a0b0b）、图文帧黑边纯黑；两段底色同为深蓝灰（素材 ~[30,44,59]，图文 bg=[7,9,10]+bg2 渐变） |

### 同版全面审查 + DSH 适配（2026-11-19）

| 项 | 结果 / 改动 |
|---|---|
| DSH 适配基线 | 本机 DSH Desktop **0.2.2-rc.5**（nightly，`resources/runtime/runtime.json`）。插件走 `ctx.skills.registerProvider(create)` 主路径；实测 `apply()` 注册 1 个 provider、`list()` 返回 `rank=600/source=bundled/resourceBase=技能目录`、`get()` 读出 57 KB 正文，本会话 `skill` 工具能列出 `video-studio` 即技能真的挂上了 |
| 适配判据 | `tools/plugin_entry_check.mjs`（`ci_check` 第 2 项真跑）当哨兵：DSH 换契约时插件会静默降成空行，只有跑一遍入口才发现。README「兼容性」补了"已实测 0.2.2-rc.5 + 升级 0.3 前先跑它再改 `engines.dsh` 上界" |
| 自检进 CI | `ci.yml` 的 skill job 新增两步：`tools/footage_selftest.py`（素材线 F1–F7 全链路）、`tools/matchstyle_selftest.py`（hybrid 对齐 + 左右黑带回归）。这两条以前只在开发机上手跑 |
| 文档漂移 | `script-index.md` 补 `layoutkit.py` / `footage.py` / `footagekit.py` / `footageedit.py` / `footageqa.py` 五行（29 个脚本此前 4 个没进索引）；`SKILL.md` §10 补 `matchstyle.py` 与三个 tools 自检；README 文件清单补 `matchstyle.py` / `layoutkit.py` |
| 代码卫生 | ruff 3 条（两处 `raise ... from` 丢上下文、一处未用变量）修掉后 `ruff check .` 全绿；清掉 `skills/video-studio/scripts/.tmpcheck`（9.3 MB 的 pycache 残留）与两个临时脚本 |
| 版本一致性 | `engines.dsh` 仍为 `>=0.1.0-rc.6 <0.3.0-0`；marketplace 中英文简介补 hybrid/matchstyle 一句，**保留**"自检 85 条 / 仓库体检 14 项"原句式（`ci_check` 第 14 项按句式核对，改写成中文数字会静默失效） |
| 全绿证据 | `ci_check` 14/14、`selfcheck` 85/85、`footage_selftest` 7/7、`matchstyle_selftest` 5/5、`plugin_entry_check` PASS、`ruff` 全绿；安装副本（`~/.dsh/profiles/desktop/node_modules/@dsh-gis/...`）逐文件 `cmp` 与仓库一致 |
| 版本 | `package.json` 与 README 徽章同步 2.5.0 |

## 2.4.0 — 问诊新增「制作方式」：自己画 / 网上素材剪辑 / 两者结合，按题材给推荐（2026-11-19）

> 起因是「给用户的提问里增加一个问题，明确视频制作方式，并能根据要做视频的内容推荐用哪种」。
> 之前的问诊 7 题问到了题材、时长、气质、画幅、声线、配乐、补充要求，**唯独没问"画面从哪来"**——
> 而这一条决定的不是外观，是**产线**：自己画走 `render.py`（design.json），网上素材剪辑走
> `footage.py`（footage.json）。这条走错，后面每一步都是白做，而且往往到成片才暴露。

### 新增：问诊第 2 题「制作方式」（mode，必答）

| 项 | 行为 |
|---|---|
| 选项 | `draw` 自己画（代码逐帧生成）/ `footage` 网上素材剪辑 / `hybrid` 两者结合 / `auto` 你替我挑 |
| 位置 | 紧跟在「题材」之后：推荐值由题材推出来，且它决定后续走哪条产线 |
| 推荐逻辑 | `intake.recommend_mode()` 按题材关键词计数：真实影像词（纪录片/实拍/历史影像/人物…）→ footage；数据/原理/抽象词（数据/图表/科普/算法…）→ draw；两边命中且差距不到 2 倍 → hybrid；都没命中 → draw（零素材线兜底）。理由里列出命中的词，可解释、不联网；**否定句不计入**（「不要真实影像」里的影像词不会被算成 footage） |
| 推荐怎么给用户 | `--questions --json --topic "<题材>"` 时，mode 题带 `recommended` + `recommend_reason`；也可单独跑 `--recommend "题材"`。agent 把推荐与理由说给用户听，但**用户可以不同意** |
| 落地 | `--finalize` 时 `auto` 解析成具体产线，写进 `intake.json` 的 `mode`（chosen/resolved/recommended/route/how），并打印下一步命令：draw→`propose.py`、footage→`footage.py`、hybrid→两条线按段拼（明确"没有一键 hybrid 命令"） |
| 不污染 brief | 制作方式是**路由**不是外观约束：`intake.brief.txt` 不含它，避免"素材/自己画"污染 `propose._brief_of` 的 must_have 解析 |
| 旧问诊单 | schema 1 → 2：读到旧文件会打印"新增制作方式题，请补问一次"；再跑 `--finalize` 因缺 mode 被拦（不静默补默认值） |

### 联动

- `propose.py`：读问诊的 `mode` 并记进 `proposal.intake.mode`；`mode=footage` 时明确提示
  「提案层不适用」，但仍允许跑（hybrid 的图文叠加层需要用设计层）。不失败——素材线本来就该走 footage.py。
  旧问诊单（schema 1，缺 mode）不拦但要提示补问，`proposal.intake.mode` 会记成空。
- `selfcheck` 第 70 条扩展：8 题固定、制作方式必答且默认 auto、推荐值随题材变化（footage/draw/hybrid 三例）、
  auto 按题材落地、素材线 `--finalize` 给 `footage.py` 且 `propose.py` 输出"提案层不适用"、brief 不含制作方式词。
  用例总数不变（仍是 85 条；本次是在第 70 条里加断言）。
- 文档同步：SKILL.md §0.1（分诊表由问诊第 2 题接管）、§0.4（8 题 + 制作方式规则）、§10；
  `references/proposal.md` §1.5、`references/footage.md` §0、`references/script-index.md`、README 最短路径、`studio.py` 门面文案。

### 验收

| 项 | 结果 |
|---|---|
| `intake.py --questions --json --topic "中国高铁十年纪录片"` | 8 题；mode 题 `recommended=footage`，带理由 |
| `--recommend` 四例 | 真实影像→footage / 数据图表→draw / 混合题材→hybrid / 无线索→draw |
| `--finalize`（auto + 纪录片题材） | `mode.resolved=footage`，下一步给 `footage.py`，并写明"提案层不适用" |
| 否定句 | 「不要真实影像，纯数据科普」→ draw（影像词被否定，不计入）；「不要数据图表，用真实影像讲城市」→ footage |
| `--finalize`（auto + 数据科普题材） | `mode.resolved=draw`，下一步给 `propose.py` |
| brief 纯净性 | `intake.brief.txt` 不含"自己画/素材/结合"等制作方式词 |
| `python selfcheck.py` | 第 70 条通过（8 题 / 推荐 / 落地 / 素材线路由 / brief 纯净） |
| `python tools/ci_check.py` | 14 项全绿（含文档路径、断言条数口径） |

## 2.3.0 — 适配 DSH 0.2.x：技能注册改用 registerProvider（修「插件装了但技能没挂上」）（2026-11-19）

> 起因是「适配 DSH 最新版本」。本机 DSH 是 **0.2.2-rc.5**，实测本插件（v2.2.0 与已安装的 v2.1.1）
> 在上面 **技能根本没有挂载**：`apply()` 只打印一条「缺少可选依赖 @deepseek-ai/dsh-skill-filesystem」
> 就返回，`ctx.skills.registerProvider` 调用次数 = 0。插件行、`node --check`、`selfcheck`、`ci_check`
> 当时全都是绿的——这是典型的「看着装好了，其实没生效」。

### P0：技能注册接口换代（静默降级 → 真的挂上）

| 现象 | 根因 | 修法 |
|---|---|---|
| DSH 0.2.2-rc.5 上 `registerProvider` 调用 0 次，`ctx.skills.list()` 里没有 video-studio | 入口只走 0.1.x 的 `dsh-skill-filesystem.apply(ctx, config)`，而该包在 0.2.x 里是**运行时自带**（在 `app.asar` 内），插件目录 `import` 解析不到 → `ERR_MODULE_NOT_FOUND` → 走「缺少可选依赖」降级分支 | 入口改为**自带 provider**：`ctx.skills.registerProvider(create)`（0.2.x 主路径）；只有 `registerProvider` 不存在时才回退老路径。主路径**不 import 任何 `@deepseek-ai/*` 包** |

自带 provider 的语义对齐官方 `dsh-skill-filesystem` 的 bundled 根：

- `list()` 只读每个 `SKILL.md` 的 YAML frontmatter（正文在 `get()` 才读，不在会话启动时整篇加载）；
- `rank = 600`（`BUNDLED_SKILL_RANK`：打包技能根的标准优先级）、`source = "bundled"`、`provider = "video-studio"`；
- `resourceBase` = 技能目录（`{kind:"directory"}`），保证 `SKILL.md` 里的相对引用能解析；
- frontmatter 非法只告警并跳过该技能，**绝不抛错**——挂不上技能是降级，不是崩溃；
- 手写 frontmatter 解析器（只认「顶层 key: 标量」这一小撮），不引 YAML 库：插件要在没有 `node_modules` 的环境里直接跑。

### 兼容性判据改成 `engines.dsh`

- `package.json` 新增 `engines.dsh: ">=0.1.0-rc.6 <0.3.0-0"`。DSH 0.2.x 的加载器读它判兼容性；
  **写了这个字段就只按它判、忽略 `peerDependencies`**，且判定用 `includePrerelease: true`，所以 `0.2.2-rc.5` 在范围内。
- `@deepseek-ai/dsh-skill-filesystem` 从「唯一依赖」降级为**只服务 0.1.x 回退路径的可选 peer**（`optional`），
  缺失不再影响 0.2.x；README 的兼容性章节按两代接口重写。

### 新增护栏：`tools/plugin_entry_check.mjs`（接进 `ci_check` 第 2 项）

这类「静默降级」光靠 `node --check` 和自检抓不到，所以补一个**真的跑一遍入口**的冒烟：
用最小 `ctx` 桩（只有 `skills.registerProvider` + `logger`）调 `apply`，断言——

1. 入口导出 `name` / `inject`（含 `skills`）/ `apply`；
2. `apply` 确实注册了 **1 个** provider（为 0 时把降级日志原文带出来）；
3. 该 provider 实现 `list()` 与 `get()`；
4. `list()` 返回 1 个候选，`name/rank/source/provider/resourceBase/invocation` 全对；
5. `get()` 返回的正文**等于 SKILL.md 中 frontmatter 之后的部分**（防止解析器把正文弄丢或把 frontmatter 混进去）。

负实验（把 v2.1.1 的旧入口放进去跑）：

```
FAIL 插件入口：apply 必须注册 1 个技能 provider（实际 0 个）。为 0 通常意味着入口走了某条降级分支：
[video-studio] 缺少可选依赖 @deepseek-ai/dsh-skill-filesystem，本次不挂载技能…（ERR_MODULE_NOT_FOUND）
```

`ci_check` 仍是 **14 项**（第 2 项由「JS 语法」扩为「JS 语法 + 插件入口冒烟」，不新增检查项，避免文档里所有 `14 项` 口径连锁改动）。

### 验收（在 DSH 0.2.2-rc.5 的真实运行时上）

| 项 | 结果 |
|---|---|
| 旧入口（v2.1.1）挂载 | `apply` 后 `registerProvider` 调用 **0 次**（复现缺陷） |
| 新入口挂载 | 调用 1 次；`provider.name = "video-studio"`，`list()` 1 个候选（rank 600 / source bundled / resourceBase 指向技能目录） |
| 真实 `SkillRegistry` 集成 | `registry.list()` 返回 1 条 `video-studio`；`registry.get("video-studio")` 返回 54441 字正文 + directory 型 `resourceBase` |
| `engines.dsh` 判定 | 用 DSH 自带的 `evaluatePluginCompatibility()` 跑：`>=0.1.0-rc.6 <0.3.0-0` 等四个候选范围在 0.2.2-rc.5 上均 `undefined`（= 兼容） |
| `node tools/plugin_entry_check.mjs --verbose` | 16 条断言全 ok，`PASS 插件入口：… list 1 个候选 / get 54441 字` |
| `python tools/ci_check.py -v` | `PASS 14 / FAIL 0 / SKIP 0` |

### 升级说明（已装旧版的用户）

已安装的 2.1.1 在 DSH 0.2.x 上**技能不会挂载**（插件列表里看着是启用的）。升级到 2.3.0 即可：

```bash
dsh plugin --profile <profile> add @dsh-gis/dsh-video-studio-skill@2.3.0
# 或本地 checkout：dsh plugin --profile <profile> add D:/path/to/dsh-video-studio-skill
```

> 桌面版请在「插件」页重装/更新该插件行。装好后新开会话，在技能目录里应能看到 **video-studio**。
## 2.2.0 — 全面审查修复：门禁不再空转、竖屏像素有基线、文档命令可执行（2026-11-19）

> 起因：一次「全面审查整个项目并优化完善」。审查分四路并行只读跑（脚本质量 / 文档一致性 /
> 工具链与打包 / assets 与 web 引擎），加 Lead 侧端到端实测（intake → propose → confirm →
> render stills → --preview → --stage all 真出片，含 TTS / 混音 / VMAF / ASR）。
> **先说结论：没有发现会让成片必错的 P0。** 问题集中在两类：
> ① **门禁看着在跑、其实没查**（契约文件没人读、竖屏基线从没被选中、CI 项 glob 为空也算 PASS）；
> ② **文档教你写的命令会失败**（`--set duration:45s` 不被解析、`--compose --golden` 被静默丢弃）。
> 本版逐条收掉，并给每类都留下了可复现的负实验证据。

### P0：无（先说清楚，免得被当成"又发一个大版本"）

审查确认：`ruff` 0 违规、`ci_check` 14 项、`selfcheck` 85 条、`footage_selftest` 7 项，
在未修改的 HEAD（3864b28）上全绿；端到端 dry-run 也能出片。本版不是修崩溃，是修**可信度**。

### P1-1 契约文件是装饰品：`schemas/*.json` 没人读、也没人验

| 现象 | 根因 | 修法 |
|---|---|---|
| 把 `schemas/design.schema.json` 改成坏 JSON，`ci_check` 仍 `PASS 14 / rc=0` | 第 3 项只扫 package/marketplace/locale/assets，`schemas/` 不在清单里 | 第 3 项并入 `schemas/*.json`，并断言每个契约都有以 `http` 开头的 `$schema` 方言 |
| `film.schema.json` 与真正执行的 `filmcheck.py` 有 33 处分歧（`music.key` 数字被判非法、`video.out_width` 未声明、`sfx.cues` 的 25 个透传参数未声明） | 两份"真源"，且没人跑过差分 | 对齐会造成**误拒**的分歧；文件描述里写明"执行者是 filmcheck.py，本文件是字段说明"，README 同步改口 |
| `footage.schema.json` 与仓库里**唯一**真实样例互斥（根不允许 `_comment`、`sources[]` 不允许 `burned_subs`/`watermark`，而 `footageqa` 正靠这两个字段做 F2/F3） | schema 没跟上 F2/F3 的字段演进，CI 也从不拿它校验 | schema 补 `burned_subs`/`watermark` 与下划线注释键；第 13 项改用 `jsonschema` 真校验回归样例 + 模板（缺包记 SKIP，不记 PASS） |

### P1-2 竖屏像素门禁从没被执行过（并且基线早已漂移）

- 证据：`python tools/golden_frames.py --layout portrait --check` → **FAIL 3/3**（frame 36/270/369 全 DIFF）；
  `note` 明说 script/scenes/filmkit/stylekit/designkit 五个输入指纹都变过，而 `font_fp`/`env_fp` 与基线一致
  ——是**真渲染回归**，不是换机噪声。
- 根因：`selfcheck` 的金帧用例写死横屏基线、compose 用例靠导入期 `K.H/K.W` 选 profile，而 selfcheck 只跑一次、恒横屏；
  全仓除 `tools/golden_frames.py` 自身外**零引用** `golden_frames_portrait.json`。
- 修法：金帧用例改**双 profile**（横屏 + 竖屏各比一次，竖屏显式 `--layout portrait`），compose 用例同样双 profile；
  竖屏基线按"有意改动后重录"的正规路径重录（`--write`），重录后 PASS 3/3。
- 语义保持：像素不一致 → **FAIL**；字体/环境指纹不同 → **SKIP**（跨机不误报）；只有两个 profile 都 pass 才 PASS。

### P1-3 `ci_check` 有 4 项"声称在查、实际空转"

| 项 | 空转形态 | 修法 |
|---|---|---|
| 12 film 契约 | 只看 `filmcheck` 退出码；夹具变成 artifact 形态时它 `rc=0 + skipped=true`，这项照样 PASS | 改 `--json` 并解析，`skipped` 为真即失败 |
| 13 footage 契约 | 任何 `ModuleNotFoundError` 都记 SKIP（本地模块被改名也报"缺依赖"） | 只有**三方白名单**里的包才 SKIP；本地模块导入失败 = 包坏了，FAIL |
| 14 断言条数 | `9 条` 被当序号忽略；改写成中文数字则零命中，仍 PASS | 补一位数正则 + 每篇必查文档至少命中 1 处（未命中即失败） |
| 11 单文件体积 | `.jpg` 参与判定而 `.png` 不参与；`.ruff_cache`/`.tmpcheck` 被算进来；文案写"所有文本文件" | 二进制后缀统一排除、缓存目录跳过、文案改"受检文本文件" |

### P1-4 文档命令照着抄会失败

- `--set duration:45s` / `duration:30s`（README、SKILL.md、`intake.py` docstring 三处都这么教）在 `intake.py` 处报
  「不是合法选项」——`parse_duration` 当时只认中文「分/秒」。修法：**扩解析器**而不是改文档
  （`45s` / `2m` / `1.5min` / `90sec` 都认，大小写不敏感、带左右边界防误匹配，仍守 3–1800 s 与"只取首个匹配"）。
- `--compose --check --golden /tmp/nonexistent.json` 返回 `pass`（`--golden` 被 `_compose_default_golden()` 无条件覆盖）。
  修法：显式路径在 check/write 两种模式下都生效；缺基线时 `skipped`（`--strict` 下非 0），不再冒充通过。
- `--preview N` 在干净目录直接 `[前置] 没有 timeline.json` 失败，而 `--stage stills` 会自动补 tts+layout。
  修法：preview 分支照 stills 的写法自动补前置，并明说自己补了什么。
- `--set format:1920x1080`（intake docstring 示例）合法值是 `1080p30` 这类枚举，照抄即报错。修法：示例改真值并注明「以 `--questions` 的 `options[].value` 为准」。

### P1-5 素材线的两处静默丢轨 / 静默跳门禁

- `footageqa.f6_voice_dominance` 只取 ffmpeg `.stdout` 不看返回码 → 解码失败得到空数组 → 记 `skipped`，
  而 F6 正是"原片解说盖住旁白"的唯一判据。修法：先判 `returncode`，非 0 记 **fail** 并带 stderr 尾部。
- `footageedit.decode_audio` 同款问题 → 该轨整条消失且 QC 无痕。修法：`rc != 0` 或结果为空直接抛错。
- `filmkit.snap()` 不判返回码也不验产物 → 联系表可能少一镜，而 F7"人看过"是交付凭据。
  修法：`snap()` 失败抛错；`make_contact_sheet` 逐镜收集失败并让 **F7 记 fail**（证据不全 ≠ 没执行）。
- `filmkit.media_dur()` 读不到返回 `0.0`，而 `if vd and ad and abs(vd-ad) > 0.05` 遇到 0.0 会**整条跳过**等长校验。
  修法：新增 `media_dur_checked()`（读不到就抛），`mux` 与 `footageedit.assemble` 改用它；`media_dur` 保留给展示用途并在 docstring 写明"不许用于判定"。

### P1-6 性能断言把"机器忙"判成"代码坏了"

- 证据：4 并发跑 `sfxkit --selftest` **4/4 FAIL**（`rain=1.56s` 超 `PERF_BUDGET_SCIPY=1.5`）；单跑 3 次全绿。
  实测耗时分布：空载最慢 `wind=1.27s`（已贴预算 18% 余量）、4 并发 `rain=1.65s`/`wind=1.62s`。
- 修法：功能断言仍硬失败（None/空数组/NaN-Inf/静音/越界）；性能改**软预算 + 硬上限 2×**——超软预算打 WARN 并复核一次，
  超 2× 才 raise（那才是算法退化）。用例名同步改为"性能不退化"，detail 始终打印最慢三项。
- 证据（改后）：8 并发 8/8 PASS（含 WARN）；把预算临时调到 0.3 s 模拟退化时仍正确 FAIL。

### P2：可维护性与口径（一并收掉）

- **ASR 繁简表 166 → 352 键**：`條/鏈/煙` 等常用字缺失，把繁体输出算成错字，G12 字符召回被压低（实测 0.857 → 0.929、0.800 → 0.933）。
  剩下未归一的是**真实 ASR 错字**（到→刀、质→致），注释里写明"不该被繁简映射掩盖"。
- **`webengine.py` docstring 说"只接受 16:9 横屏"**，实际已支持 9:16 竖屏；`qa_text.js` 旧行为的描述也已过期——改为现状，零行为改动。
- **示例页 `index.html` 的 `boot()` 没 catch**：页面一炸就是 unhandled rejection，`window.ready` 永不置 true，只能等 300 s 超时。
  修法：`boot().catch` 写 `window.__BOOT_ERROR__`；`webengine` 的 ready 超时报错现在会把这条异常带出来。
- **`SKILL.md`（92 KB）没有目录**：补 18 项锚点目录、修唯一一处标题跳级（H5→H4）、给「§0.1 为什么排在最前」留一句注释。
- **`studio.py` 写着"76 条断言"**（实为 85）、**`quality-gates.md` 的验收示例写 `PASS 70`**、**`SKILL.md` 写 `PASS 67 / 12`**：
  改成占位 + "真源在 `CASES`/`CI_CHECK_COUNT`"，并说明 `ci_check` 第 14 项会自动核这类句式。
- **`ci.yml` 头注释说"两个 job"**（实为 5 个）、**CHANGELOG 说"6 个 job 全绿"**（其中 Windows selfcheck 是 `continue-on-error`）：改成与事实一致的口径。
- **`estimate.py` 里 `_CANVAS` 定义两次**（后一个覆盖前一个）、**`silhouette_qa` 的 `AUTO_SEEDS` 全仓 0 引用**、
  **`footagekit` 三元表达式里的 `if False else` 死分支**、**`filmkit` 三处 `open()` 未用 `with`**：清理。
- **`scenes.py` 的 legacy 绘制器**仍是历史基线（约 110 行）但**不可达**：注释改成明确的"当前不可达、保留用于历史对拍"，避免下一个人误以为还支持 legacy。

### 验收（本机实测，全部命令可复现）

| 项 | 结果 |
|---|---|
| `python -m ruff check .` | **0 违规** |
| `python tools/ci_check.py -v` | **PASS 14 / FAIL 0 / SKIP 0**（第 3/11/12/13/14 项均有负实验证明能红） |
| `python skills/video-studio/scripts/selfcheck.py` | **PASS 85 / FAIL 0 / SKIP 0**（金帧用例已双 profile） |
| `python tools/footage_selftest.py` | **PASS 7 / FAIL 0** |
| 金帧四组合 | 横屏 3/3、竖屏 3/3、横屏构图 10/10、竖屏构图 10/10 全 PASS |
| 端到端出片 | intake → propose → confirm → `--stage all` 出 1280×720/9.42 s 成片；门禁 pass 12 / fail 0 / skipped 1（签核） |
| 组件自检 | webengine 36/36、qa_frames 22/22、qavmaf 11/11、musicgen 26/26、sfxkit 16/16（含 4 并发） |

> 口径不变：`PASS` = 这次真查了且通过；`FAIL` = 查了没过；`SKIP` = **这次没执行**，不等于通过。

## 2.1.1 — CI 三红修复：lint 归零 + 契约检查不再因缺可选依赖误红（2026-11-18）

> 2.1.0 推上去后 GitHub Actions 是红的：repo check（ubuntu/windows）红在 ruff，
> py39 红在 ci_check。听起来是两件事，其中一件其实是**同一类错误的两个面**：
> 新增的 footage 脚本既没过 lint，又让"契约检查"依赖上了 numpy —— 而那台机器上没装。

### P0：CI 三红

| 现象 | 根因 | 修法 |
|---|---|---|
| repo check（ubuntu/windows）红在 `lint (ruff)` | v2.1.0 的 footage 四件套 + 自检共 10 条 F/E9/B：3 处未用 import、2 处未用变量、`footageqa.py` 里 **`make_contact_sheet`/`write_report` 各写了两份**（第二份覆盖第一份）、`_visible_box` 里一段空 for、`footagekit.load_footage` 的 `except` 没写 `from None` | 删掉重复定义与死循环、`silent` 改成真断言（concat 产物必须存在，缺了在 assemble 之前报）、`raise ... from None`；`ruff check .` 归零 |
| py39 / repo check 红在 `ci_check` 第 12 项 | 该项为了"契约规则只留一份"直接 `exec` `footagekit.py`，而它 `import filmkit` -> numpy + Pillow。CI 的 repo/py39 job 只装 ruff，于是模块导入失败被记成**契约坏**（错的是环境，不是契约） | 第 12 项收回成只查 `film.json`（纯标准库），**新增第 13 项**查 `footage.json`：缺 numpy/Pillow 时记 **SKIP 并打印缺哪个包**，绝不写成 PASS；repo job（3.12）装上 numpy/Pillow，这一项真跑；py39 不装（numpy 2.x 要求 ≥3.10），那里如实 SKIP |

### P1：顺带修掉的真缺陷（写门禁时的边界）

- `_visible_box` 承诺"没写 crop 时可见区就是整帧"，实际返回 `None`，于是 F2/F3 在**没有 crop 的契约**上
  走到 pass 分支取 `box[1]` 抛 `TypeError`，被 `run_all` 兜成"门禁执行异常 = fail"——判据没执行，结论却是 fail。
  现在缺 crop 明确返回 **skipped（可见区未知）**，并在 detail 里写清"补上 crop 后重跑"；docstring 同步改正。
- `footage_selftest.run_chain` 里 `silent = concat_video(...)` 赋值后从未使用：concat 没产出时
  要等到 `assemble` 才炸，报错点离原因很远。现在断言产物存在，失败点回到 concat。

### 口径与版本

- `package.json` / README 徽章 / 本文件顶部：2.1.0 -> **2.1.1**。
- `ci_check` 检查项 13 -> **14 项**（原第 13 项"断言条数一致"顺延为第 14 项）；
  CI 注释、README 两处清单、`marketplace-entry.json` 中英文简介同步改口。
- 断言语义不变：PASS = 真查了且通过；FAIL = 查了没过；**SKIP = 这次没执行，不等于通过**。

### 验收

| 项 | 结果 |
|---|---|
| `python -m ruff check .` | **0 违规**（10 条全清） |
| `python tools/ci_check.py -v`（装 numpy/Pillow） | **PASS 14 / FAIL 0 / SKIP 0** |
| `python tools/ci_check.py -v`（屏蔽 numpy/Pillow，模拟裸机） | **PASS 13 / FAIL 0 / SKIP 1**（第 13 项明确打印"缺 numpy"），**退出码 0** |
| `python tools/footage_selftest.py` | **PASS 7 / FAIL 0**（离线约 30 秒） |
| 真 CI（run 44314293016 @ 3649b86） | **6 个 runner 实例全绿**：repo check（ubuntu / windows，matrix 2 个）、python 3.9 compat、skill selfcheck（Linux）、webengine selftest、skill selfcheck（Windows，**advisory**：`continue-on-error`，红也显示绿）。<br>口径见 `.github/workflows/ci.yml` 头部注释：5 个 job，其中 skill-windows 仍是 advisory（等它连续绿几轮再转必过）。 |

## 2.1.0 — 素材剪辑线（footage 模式）：有素材就剪，没素材才画（2026-11-18）

> 起因是一次真实需求：用户要"介绍四渡赤水的视频"，先按零素材线出（代码逐帧画图文），
> 被一句"不是这种视频，而是直接在网上找相关视频资源按照文案拼接起来，而不是做成这种
> ppt 的效果"否掉。整片返工：**画面来自 1983 年八一厂《四渡赤水》4K 修复版**，
> 旁白/时间轴/混音/字幕仍由代码保证，最终 3 分 11 秒 / 1080p / -16.5 LUFS 交付。
> 这次返工的每一步都固化成了可复用的脚本与门禁。

### P0：新增第二条生产线

| 新增 | 作用 |
|---|---|
| `scripts/footagekit.py` | 取材层：契约读取与硬校验、素材体检（含"分段下载没有音轨"）、画面治理建议（含**要粘进契约的字幕带/水印框声明值**）、下载（直链 urllib / 页面 yt-dlp / sections 只下时间窗）、转写（喂 float32 PCM 绕开 PyAV 版本坑，内容指纹缓存）、关键词定位（含"中文关键词不要走 shell"的说明） |
| `scripts/footageedit.py` | 剪辑层：由实测旁白反推镜头时间轴、EDL 与越界检查、逐镜切镜（统一画幅 + 抽原声当环境层）、三总线采样级混音、ASS 字幕（PlayRes=输出分辨率）、concat + 字幕 + loudnorm 成片 |
| `scripts/footageqa.py` | 专属门禁 F1–F7 + 联系表 + `out/QC-REPORT-footage.md` + 内容指纹签核 |
| `scripts/footage.py` | 一条龙入口：10 个 stage（probe/fetch/transcribe/locate/tts/edl/cut/mix/assemble/qa），阶段间硬依赖并给出"先跑哪个" |
| `schemas/footage.schema.json` | `footage.json` 契约（与 `film.json` 并列、不通用） |
| `references/footage.md` | 分诊规则、契约、八阶段、素材定位三条经验、治理配方、F1–F7 判据来源、10 条故障速查、交付清单 |
| `assets/footage/` | `footage.template.json` 模板 + `regression/`（**只放配置与联系表，不含影视素材本体**） |
| `tools/footage_selftest.py` | 离线自检：自己造带"烧录字幕 + 水印"的素材，跑完整链路并断言 F1–F7（7 项，约 30 秒） |

### P1：分诊与文档

- SKILL.md 新增 **§0.1 先分诊**：给了素材 -> footage；没给但网上能找 -> 先 fetch 再 footage；
  都没有 -> 零素材线。并写明素材线的**提案层不适用**（外观由素材调色与遮幅决定）。
- frontmatter 描述改成两条生产线的口径；§9 加 `references/footage.md`；
  §10 脚本资产加 4 个 footage 脚本与 `footage_selftest.py`；§13 自检清单同步。
- `ci_check` 的依赖白名单加 footage 四件套；第 12 项「film.json 契约」扩成"两种契约都只留一份真源"：
  额外校验 `schemas/footage.schema.json` 可解析、`assets/footage/footage.template.json`
  能被 `footagekit.load_footage` 载入。

### P2：这次返工踩到、并已经在代码里修掉的坑

1. **尾留白会截片**：`outro` 单独留空档 -> 视频比音频短 1.55s，`assemble` 等长校验直接拒片。
   修法：把 `outro` 并进**最后一镜**。
2. **越界镜头静默通过**：`make_edl` 调 `check_edl` 时没传 `sources_info`，源时长未知 ->
   `at+len` 越界一条都不报（自检里 `at=22 + len=4.4 > 24s` 就是这么漏的）。修法：显式传，
   并在 `--stage edl` 里先读 `work/sources.json`。
3. **`-shortest` 吃掉片尾**：改成显式 `-t` + 先校验音视频等长（16 秒就是这么没的）。
4. **`ass=filename='D:/a/b.ass'` 在 Windows 炸**：盘符冒号被滤镜参数解析器当分隔符。
   修法：`cwd` 到 ass 所在目录 + 相对文件名。
5. **`assemble` 把失败当成功**：`filmkit._run` 只调 subprocess 不查 returncode，
   ffmpeg 失败时日志仍打 `[assemble] ->`、`out/` 却是空的。修法：判退出码 + 判产物存在与大小。
6. **分段下载没有音轨**：`--download-sections` 只给视频流，混音阶段才发现原声是空的。
   修法：`probe` 明报 `audio=NO`，原声改从整片音轨按绝对时间取。
7. **转写崩溃在 `av.open(metadata_errors=...)`**：PyAV 与 faster-whisper 版本组合对不上。
   修法：自己用 ffmpeg 解 float32 PCM 喂模型。
8. **中文关键词走 shell 永远 0 命中**：Windows 控制台 GBK，参数进来已乱码。
   修法：定位只走 Python 内部字符串 / JSON，写进文档与 `--keywords` 帮助。
9. **F2/F3 第一版是错的**（重要）：先用"画面底部/中部能量比""亮像素占比""跨帧静止度"判字幕与水印，
   实测在真实素材上**正反例区间重叠**（已治理成片 1.41、未治理原片 1.81；静止度 0.47 vs 1.07），
   任何阈值都会误杀一类。改成**几何判定**：源声明 `burned_subs` / `watermark`，
   算 `crop` 后的可见区，相交即 fail——"该裁的地方裁了没有"只有几何知道答案。
   同时修掉"采样区按成片画布比例取，结果落在遮幅黑边上"的错（水印明明在画面里却报 energy=0.000）。

### P3：验收

- `python tools/footage_selftest.py` -> PASS 7 / FAIL 0（离线，含"未治理必 fail / 已治理必 pass /
  只去水印时两条判据互不干扰 / 缺出处被抓 / 越界被拦 / 指纹随内容失效"）
- `python tools/ci_check.py` -> PASS 13 / FAIL 0
- 真实素材一次回放：`crop=1576:660:172:80` 对 `burned_subs y=750..824`、
  `watermark x=1580..1896 y=16..60` -> F2/F3 pass；换成 `crop=1920:824:0:0` -> 双 fail。

## 2.0.0 — CI 双红修复：竖屏画布契约打通 + ASR 偏移判分不再崩（2026-11-18）

> 起因是 CI run `44236586147` 两条红：`webengine selftest` 的「画布只收 16:9 横屏偶数尺寸」
> 与 `qaasr --selftest` 的「偏移超阈 -> warning 不改判定」。两条都**不是**环境抖动：
> 一条是断言没跟上 v1.8.5 放开的竖屏画布，一条是 v1.11.0 新增的「不可判」分支在
> `seg_start is None` 时直接 `TypeError`。修的过程中还挖出三个同源的静默缺陷（见 P1）。

### P0：两条 CI 红的根因与修法

| 失败项 | 根因（不是"重跑一次就好"） | 修法 |
|---|---|---|
| `webengine` 画布用例 | 断言仍要求 `1080x1920` 被拒，而 `_validate_canvas` 自 v1.8.5 起接受 9:16。**上游放行、页面拒绝**：`engine.js` 的 `__STYLE__.canvas` 白名单还停在 16:9，竖屏片在浏览器路线会抛 "必须是 16:9 横屏"。断言红只暴露了冰山一角 | 断言改为「两套比例都收、其它仍 fail-closed」，并新增一条**真实浏览器**用例：注入 1080x1920 必须建出 1080x1920 画布 |
| `qaasr` 偏移用例 | ① `late_onset` 分支写 `round(float(seg_start), 3)`，而 `seg_start` 在没有词级时间戳时就是 `None` → `TypeError`，整条门禁"跑了就崩"；② `offset_ref` 在分支之后被无条件覆盖，"不可判"结论静默丢失 | ① `seg_start` 为 `None` 时如记录但不崩；② 结论改用 `setdefault`，来源字段不再覆盖结论；③ 用例拆成**可判**（覆盖期望开口 + 有词级时间戳）与**不可判**（无覆盖）两条，各守一条分支 |

### P1：同源静默缺陷（本次一并修掉）

- `engine.js` 的比例白名单与 `_validate_canvas` 从此**同口径**（16:9 / 9:16，其它 raise），
  并把"页面拒绝但上游放行"的坑写进注释——这类分叉最贵的地方是报错指向用户参数；
- `__STYLE__.canvas.aspect` 不再恒写 `"16:9"`：竖屏载荷里写着 16:9 是"看得见的假话"，
  下游按错比例算安全区；
- 判不了的段落**只进 `offset_uncertain`**（附 `seg_start` / `expected` 现场），warnings 明说"需人工试听"；
  旧行为把结论写进 `offset_ref` 后立刻被"来源"字段覆盖，剩下的线索只剩一条偏移值。

### P2：文档与计数同步

- `references/web-engine.md` §7 第 4 条：画布从"只允许 16:9 横屏偶数"改为"16:9 或 9:16 偶数"，
  写明 `aspect` 按真实画布写；
- `assets/web/index.html` 的注释同步（并点明 `style=None` 时 `index.html`/`style.css` 写死 1920x1080，
  竖屏必须注入 `canvas`）；
- `webengine --selftest` 35 项 → **36 项**（SKILL.md 与 web-engine.md 两处口径同步）。

### 为什么是主版本号

两条契约变了，且都会影响已有工程的判定结果：

1. **画布白名单扩围**：web 引擎从"只收 16:9 横屏"变为"16:9 或 9:16"，此前被拒的竖屏配置现在能跑
   （这是 v1.8.5 起就该兑现、但页面侧没兑现的承诺）；
2. **ASR 报告的偏移语义分三档**：`offsets` 只收"可判"的段落，`offset_uncertain` 收"边界不可信"的
   段落——下游若按"键一定在 `offsets` 里"写代码，会看到 `KeyError` 而不是 `None`。

### 回归网（本次新增/改写）

| 位置 | 守什么 |
|---|---|
| `qaasr` 用例 7（改写） | 真实晚开（片段覆盖期望开口 + 词级时间戳）必须算成偏移并 warning，且不改判定 |
| `qaasr` 用例 8（新增） | 边界不可信时：不进 `offsets`、进 `offset_uncertain`、`seg_start=None` 不崩、`offset_ref` 保留结论、warnings 提示人工试听 |
| `webengine` 画布用例（改写） | 5 个合法尺寸（横屏三档 + 竖屏两档）全放行；4:3 / 奇数 / 非正数全拒；4:3 报错点名两套画幅 |
| `webengine` 竖屏画布用例（新增） | 1080x1920 + style：画布、截图尺寸、`canvas.aspect` 三者都必须是竖屏口径（真起浏览器） |

### 验收

| 项 | 结果 |
|---|---|
| `webengine.py --selftest` | **36 项全绿**（含真起无头浏览器；竖屏画布用例实拍 1080x1920 PNG） |
| `qaasr.py --selftest` | **14 项全绿**（原 13 项，新增不可判分支） |
| `selfcheck.py` | 85 条全绿（用例数未变） |
| `ci_check.py --strict` / `ruff` | 13/13 PASS；0 违规 |
| 竖屏实拍 | 1080x1920 单帧渲染正常；全时长 `qaText`（0–12 s / 61 帧 / 507 段文字）重叠 0、出画 0、一闪而过 0、从没露面 0 |

## 1.12.0 — 竖屏字号档按可读性判据修正（0.68 → 0.89）+ 推镜结论定稿（2026-11-18）

> 1.11.0 把字号档写成 `TYPE_SCALE=0.68`，理由是「大于几何缩放 + `_fit_px` 钳位 0 次」。
> 继续查下去发现这条判据**根本不敏感**：0.62–0.96 全部钳位 0 次（`_fit_px` 只在文字
> 被推到安全区外才记账，正常排版远没到那个边界）。而真正该管的是「手机上读不读得清」：
> 而 designkit 的 body 基准其实是 **34px**（不是 46px），0.68 只给出 23px，
> 而纯几何缩放 0.5625 给出 ~26px。两个数字都在「要凑近看」的边缘。

### P0：字号档改由可读性判据决定

| 项 | 内容 |
|---|---|
| 判据 | `layoutkit.MIN_BODY_PX = 30.0`：竖屏正文字号下限（1080 宽 / 6 英寸 / ~30cm 视距的经验下限）。新增 `layoutkit.body_px()` 直接给当前 profile 的正文像素 |
| 扫描 | 正文像素随 scale 单调（base 34px）：0.84→28.6px、**0.89→30.3px**、0.92→31.3px、0.96→32.6px（此时标题涨到 3 行） |
| 取值 | `type_scale = 0.89`（30/34≈0.882 取整到 0.89），同时满足「正文 ≥ 30px」与「标题 ≤ 3 行、正文 ≤ 2 行」 |
| 修正说明 | 上一版 0.68 的依据写错了基准（把 body 当 34px），本版按 46px 重算并写明推导；这不是调参，是换了判据 |
| 横屏 | 仍 1.0，`golden_frames.json` 未变 |

### P1：推镜（亚像素）评估完成，结论是**不采用**

| 项 | 实测 |
|---|---|
| 浮点 `transform` + BILINEAR（EXTENT / AFFINE 两条路径） | **37.5–38.0 ms/帧**，而 PIL 单帧预算 25ms |
| 平滑度（平滑底图） | 最大帧间差 2 灰阶 / 均值 ≤0.45——**画面质量达标** |
| 平滑度（噪声底图） | 最大 253 / 均值 66（纯噪声图会放大采样误差，属测试构造物） |
| 结论 | 质量够、**预算不够**（37.5ms > 25ms），全帧推镜会把渲染从 54fps 打到 ~26fps。既有方案（端点预烘 + blend、只推背景）保留 |
| 判据存证 | 该结论写进 `portrait-and-motion.md` 的「动感」一节，连同两条测法与数字 |

### P2：文档一致性

- `portrait-and-motion.md` 里「`stat`/`quote`/`chapter` 仍是骨架+内部横屏」的陈述**已过时**
  （1.10.0 已改原生），改为「10 类构图全部竖屏原生」；
- 「逐类停留未做」的陈述同步改为「已做，数值为按信息量排的首轮值，可用 film.json 覆盖」。

### 回归网

| 用例 | 守什么 |
|---|---|
| 84（改写） | 不再断言字面值 0.68：改为断言**判据**——竖屏 `body_px >= MIN_BODY_PX`、`type_scale` 明显大于几何缩放；横屏 timeline 不被逐类停留改动 |

### 验收

| 项 | 结果 |
|---|---|
| selfcheck | **85 条全绿**（PASS 85 / FAIL 0 / SKIP 0） |
| ci_check --strict | 13/13 PASS；ruff 0 违规 |
| 竖屏金帧 | 重录（字号 0.68→0.89，10 帧全变）；横屏 `golden_frames.json` 未变 |
| 正文像素 | 0.89 下 `body_px = 30.3px`（34px 基准 × 0.89），刚好过 30px 下限 |

### 仍未做（写明为什么不在本仓库做）

- 「真人阅读测试 / 完播率回归」需要外部数据（真实观众样本、投放后台指标），本仓库无法产生；
  `MIN_BODY_PX=30` 与逐类停留数值是可覆盖的**工程默认**，不是从观众数据拟合出的最优值；
- 亚像素推镜的**正确解**（一次性 2× 超采样再 lanczos 缩回）未实现：它能把 37.5ms 摊到
  每帧只要 1 次重采样，代价是内存与一次性渲染时间翻倍，属于独立改造，不在本轮范围。
## 1.11.0 — 竖屏字号档与逐类停留：把「能看」变成「看着不累」（2026-11-18）

> 1.10.0 解决了竖屏「内容挤在上三分之一」，但还剩两条是「能出片、也能看，只是不经看」：
> ① 字号还是按 `W/1920 = 0.5625` 纯几何缩的，手机上正文只剩 ~26px；
> ② 停留还是全片一个 pace，数据段没看清、金句段干等。

### P0：竖屏字号档 `layoutkit.TYPE_SCALE`

| 项 | 内容 |
|---|---|
| 根因 | 竖屏不是「把横屏缩小」，而是换了观看距离。纯几何缩放（1080/1920=0.5625）让正文落在手机上不舒适的尺寸，而横屏的 46px 是照着 1920 宽标定的 |
| 修法 | `layoutkit` 的 profile 增加 `type_scale`（横屏 1.0 / 竖屏 **0.68**），单一真源；`scenes._font` 从 `filmkit.TYPE_SCALE` 读，不再自己算 `W/1920` |
| 为什么是 0.68 | 比几何缩放大约 21%，又不拉满：实测 10 类构图在 0.68 下 `_fit_px` 钳位 **0 次**（0.5625 时也是 0 次，说明还有余量），而正文从 ~26px 抬到 ~31px |
| 横屏影响 | 0（`type_scale=1.0`，`golden_frames.json` 三帧 sha256 未变） |

### P1：竖屏逐类停留 `render._apply_type_hold`

| 项 | 内容 |
|---|---|
| 根因 | 停留全局一个 `hold`：chart 要看清 6 根条与标签，hero 只要认出标题，一个数只能兼顾平均 |
| 修法 | 按 `scene_type` 追加**段尾**停留：chart +0.45 / compare +0.40 / process +0.40 / list +0.30 / stat +0.25 / chapter +0.15 / outro +0.15；hero / statement / quote 不加 |
| 关键实现 | 段变长后，**后续所有段的绝对时间整体后移**（start/end/voice_start/voice_end/words_abs 一起移），并重算 total/frames —— 只改 end 会让段重叠、旁白与画面错位 |
| 上限 | 总增量不超过片长的 6%（至少 3s）。55 段片实测 `+6.25s`（25 段命中），没有触发上限；触发时会按比例缩并重排 |
| 与用户 hold 的关系 | **叠加**而不是覆盖：`hold` 是「所有段多停一点」，逐类停留是「数据段多停」；两者解决的不是同一件事 |
| 横屏影响 | 0（函数在横屏直接 return；用例里断言横屏 timeline 完全不变） |

### 回归网

| 用例 | 守什么 |
|---|---|
| 84 字号档与逐类停留 | 横屏 `TYPE_SCALE=1.0` / 竖屏 `0.68`，且竖屏必须**大于**几何缩放（否则等于没标定）；横屏 timeline 不被逐类停留改动 |
| 85 ASR 偏移不可判 | 弱起被 ASR 切掉（期望开口处无片段覆盖、缺口 ≤ 3 倍阈值）记为 `offset_uncertain` 并**聚合点名**；缺口更大（如整句晚 1.7s）仍按真错位报超差 |

### 附带：ASR 偏移的第三类情形（重建时间轴后才暴露）

竖屏片重建时间轴后 l21 报 `+0.70s`，实测混音能量在 `voice_start+0.1s` 就起跳——是 ASR
把弱起判成非语音（首个片段从 166.80 开始，期望 166.10）。这类既不是「跨句尾音」也不是
「真错位」，现在统一记进 `offset_uncertain` 并输出一条聚合 warning：「这些段落的偏移无法
自动判定，需人工试听确认」。**不静默丢弃**，也不假装它是超差。

同时明确一条工程约束：**逐类停留改变 timeline 长度后，score / sfx / audio 必须整条重跑**
（三者按 `tl["total"]` 生成音频，只重跑 audio 会拿旧长度的 music.wav/sfx.wav，mux 会以
「音视频时长不一致」直接拒片——这次就是被它拦下的，证明那道门禁有效）。

### 验收

| 项 | 结果 |
|---|---|
| selfcheck | **84 条全绿**（PASS 84 / FAIL 0 / SKIP 0） |
| ci_check --strict | 13/13 PASS；ruff 0 违规 |
| 竖屏金帧 | `golden_frames_compose_portrait.json` 重录（字号与停留都改，10 帧全变）；横屏 `golden_frames.json` 未变 |
| 真实片 | 竖屏 55 段片：逐类停留 +6.25s（460.05s → 466.30s），timeline 首尾相接（连续性断言过） |
| 目检 | 0.68 下重渲 hero / list / chart / compare 四张：字明显更大、无钳位、无溢出 |

### 仍未做

- `TYPE_SCALE = 0.68` 是**首轮标定**（依据是「大于几何缩放 + 钳位 0 次」），没有真人阅读测试；
- 逐类停留的数值同样是首轮（按「要读多少信息」排的序），没有按真实完播率回归。
## 1.10.0 — 竖屏四种构图纵向重排 + 手改设计可直接 adopt + ASR 偏移改用词级真值（2026-11-18）

> 上一版把 stat / quote / chapter 改成了竖屏原生，剩下的 hero / statement / list / outro 仍是
> 「竖屏骨架 + 横屏内部」——能出片、字也不出画，但内容全挤在画面上三分之一、下半屏空 1000px。
> 这一版把这四类也做了纵向重排，并顺手清掉三条会在真实使用里反复咬人的小问题。

### P0：hero / statement / list / outro 竖屏纵向重排

| 项 | 内容 |
|---|---|
| 根因 | 竖屏骨架（`stylekit.LAYOUTS_PORTRAIT`）的 y 是按横屏比例折过来的：`title_y=300` 在 1080 高里是 28%，在 1920 高里只有 15%；而 `statement` / `outro` 的块起点干脆是横屏常量（470 / 380），竖屏下必然贴顶 |
| 骨架 | `LAYOUTS_PORTRAIT` 三套的 y 全部下移并拉开：left-stack `title_y` 300→430 / `panel_y` 600→780；center-stack `title_y` 520→700 / `panel_y` 900→1060；split-right `title_y` 250→380 / `panel_y` 520→720 |
| hero | 标题块（kicker + 标题行 + 副标题）按块高在正文区垂直居中，不再依赖布局表的固定 y |
| statement / outro | 大字块按块高在正文区垂直居中（`SAFE[1]+120` 到 `SUB_BAND[1]-60`），横屏仍用原来的 470 / 380 |
| 效果 | 四类构图在竖屏下的像素与横屏**不再相同**（`selfcheck` 第 82 条守着这一点：相同就说明还只是缩放） |

### P1：三条真实使用里的坑

| 项 | 内容 |
|---|---|
| 手改设计后提案闸报 stale | `design.json` 本来就是开放字段（配色/节奏/字幕都能改），但 `proposal.json` 存的是确认那一刻的指纹，改完再渲染就判 stale。新增 `propose.py --adopt`：只重算指纹、不动候选，并说清「手改（符合预期）」还是「和候选也对不上（可能是选错文件）」。校验不过（比如对比度不达标）仍然拒绝 |
| ASR 偏移误报 | 偏移原来拿 `voice_start`（整句 mp3 时长反推）当期望开口时刻。实测一部竖屏片报 `l26 -1.20s`，而词级首词只比 `voice_start` 晚 0.14s、混音能量起跳晚 0.15s——是 whisper 把上一句尾音算进了本段。现在**优先用 `timeline.scenes[].words_abs[0].start`**（TTS 自己报的首词绝对时刻）当期望值，没有词级数据才退回 `voice_start`。但实测 `words_abs` 的每段首词与 `voice_start` **完全相同**（55/55 段），所以这条改动没有实际收益——真正生效的是下一条。 |
| ASR 跨句伪偏移（真修） | generator 的 segment 边界比句子粗：一部竖屏片 55 段里有 1 段报 `-1.20s`，查下来片段从**上一句尾音**就开始（200.82–203.52，本段 `voice_start` 是 202.015），「本段首字」的 `first_t` 被当成 200.82。修法是两条同时满足才剔除：① 本段首字就是片段起点；② 片段起点比期望开口早出阈值以上。命中就写进 `offset_straddle` 留痕（不静默丢弃）。改后同一份 `asr.json` 偏移告警归零，全片最大偏移 -0.31s |
| qa 的报错指向不存在的文件 | 用 `--out out/portrait.mp4` 渲染后跑 `--stage qa`，报错只说「没有成片 out/film.mp4」。提示现在会把 `--out` 原样写出来并说明两条命令的 `--out` 必须一致 |

### 回归网

| 用例 | 守什么 |
|---|---|
| 82 竖屏纵向重排 | hero / statement / list / outro 在横屏与竖屏下的像素**必须不同**（相同 = 还是缩放）；两类画布尺寸正确、无异常 |
| 83 ASR 跨句伪偏移 | 跨句片段（首字就是片段起点、且片段起点早出阈值）被剔除并记进 `offset_straddle`；**真实不同步仍要报**——用例里两种情形都断言了 |

### 验收

| 项 | 结果 |
|---|---|
| selfcheck | **82 条全绿**（PASS 82 / FAIL 0 / SKIP 0） |
| ci_check --strict | 13/13 PASS |
| ruff | 0 违规 |
| 竖屏金帧 | `golden_frames_compose_portrait.json` 重录：hero / statement / list / outro 四帧变化，stat / compare / process / quote / chapter / chart 六帧不变（说明只动了该动的）；横屏 `golden_frames.json` 三帧 sha256 仍未变 |
| 目检 | 四类构图各渲一张 1080x1920 逐张看过：hero 标题块落到画面中段、statement / outro 居中、list 标题与条目拉开，四张均无 `_fit_px` 钳位 |

### 仍未做

- `PORTRAIT_PACE` 仍是首轮校准值（1.08），逐类构图的差异化停留没测；
- 竖屏的 `chart` / `compare` / `process` 内部几何是原生，但**字号档**没有按竖屏单独标定（沿用横屏的 `_TYPE_SCALE` 折算）。
## 1.9.0 — 时长改成下限语义；竖屏补上原生 stat/quote/chapter 与节奏校准（2026-11-18）

> 两件事都来自上一次真实出片暴露的缺口：
> ① 问诊的时长选项只到 120 秒，更长的片子只能靠 `duration:auto` + 备注绕；而且「目标 5 分钟」
>    与「不少于 5 分钟」被当成同一件事——成片 4 分钟时只报一句「差 15%」，读不出「不合格」。
> ② 竖屏的 stat / quote / chapter 仍是「横屏版等比缩小」，出图后上半屏空、下半屏挤；
>    `hold`/`min_dur` 也还按横屏调过，竖屏一屏信息更少，同样的停顿读起来偏紧。

### P0：时长改成「下限」语义（问诊 1/3/5/7/9 分钟 + 自定义）

| 项 | 内容 |
|---|---|
| 问诊 | 时长题从「30/45/60/90/120 秒」改为「不少于 1/3/5/7/9 分钟 + 自定义 + 按实测」；hint 明说时长是**下限**。选「自定义」却不写数字会当场报错并给出写法（`--set duration:"不少于 12 分钟"`），不会存下一个没有秒数的字符串 |
| 解析 | `propose.parse_duration_spec(text) -> (秒数, 模式)`：`不少于 / 至少 / 最少 / 不低于 / 以上 / >=` 记为 `at_least`，其余「2 分钟」「一分半」仍是 `exact`。**只在含时长数字的短句里找下限词**——「不少于三条建议，2分钟」按 exact 处理（实测这种跨句误判会把整片错判成下限模式） |
| 设计 | `design.structure.target_mode`（exact/at_least，可选键）与 `target_sec` 并列；采样器按 `target_sec`/7 估段数（9 分钟→40 段上限）。旧 design 没有这个键时按 exact，行为不变 |
| 对账 | `render.py` 的 layout 阶段按模式报：`exact` 双向 15% 告警（原行为）；`at_least` **只有不足才告警**，超出去不报 |
| 契约 | `schemas/design.schema.json` 的 structure 增加 `target_mode` 枚举；designkit 校验同步 |

### P1：竖屏补三类原生构图 + 节奏校准

| 项 | 内容 |
|---|---|
| stat | 新增 `_draw_stat_portrait`：数字(≈700) / 主口径(≈1060) / 12 格纵向刻度(≈1240) / 次要统计(≈1400) 纵向分层；数字字号上限按 SAFE 宽度收缩，不再用横屏的 1500px 常量 |
| quote | 新增 `_draw_quote_portrait`：引文整幅宽（SAFE 宽 - 40）、最多 7 行、**按块高垂直居中**（固定 top 会让 2 行短引语悬在上半屏，实测第一版就是这样） |
| chapter | 新增 `_draw_chapter_portrait`：编号(≈420) / kicker(≈910) / 名称(≈940) / 横线(≈1290) 纵向重排，横线缩到 SAFE 宽 |
| 节奏 | `designkit.PORTRAIT_PACE = 1.08`：竖屏 `pacing` 的 lead/tail/min_dur/hold 统一乘它，横屏系数恒 1.0。**这是首轮校准值，不是推导出来的**——先按安全区面积比开方算得 0.93（方向相反），说明几何推导在这里不成立，所以留一个可覆盖的常量并在文档里写明 |
| 基线 | `golden_frames_compose_portrait.json` 按新绘制器重录（横屏 `golden_frames.json` 三帧 sha256 未变，仍是 552860a2b5fd / a857b2d60782 / e16b5d00302d） |

### 回归网

| 用例 | 守什么 |
|---|---|
| 80 时长下限 | 5 种说法语义正确；跨句的「不少于」不误判；brief→design→plan 全链 at_least/exact；精确目标旧行为不变 |
| 81 竖屏节奏与原生构图 | 竖屏画布 1080x1920；`_pace_factor()` 竖屏 1.08、横屏 1.0；stat/quote/chapter 三类竖屏出图且尺寸正确 |

### 验收

| 项 | 结果 |
|---|---|
| selfcheck | **81 条全绿**（PASS 81 / FAIL 0 / SKIP 0） |
| 竖屏构图目检 | stat / quote / chapter 三张 1080x1920 静帧逐张看过：纵向分层成立、无 `_fit_px` 钳位（clamped=0） |
| 横屏回归 | 横屏金帧 sha256 未变；`_pace_factor()` 恒 1.0；pacing 数值与 1.8.x 完全一致 |

### 仍未做

- `hero` / `statement` / `list` / `outro` 的竖屏仍是「竖屏骨架 + 内部横屏」（骨架坐标已是 1080x1920，只有内部元素没有专门的纵向重排）；
- `PORTRAIT_PACE` 只是首轮校准，逐类构图的差异化停留（chart 段与 quote 段该不该同一个停顿）还没测。
## 1.8.5 — 竖屏不再是“藏在代码里、文档说没有”的能力（2026-11-18）

> 一次真实会话暴露的问题：技能 1.5.0–1.8.0 已经把竖屏做到能出片（版式骨架、compare/process/chart、
> 分 profile 金帧都有），但**所有面向 agent 的入口仍然写着“只做 16:9 横屏”**。于是用户在会话里要竖屏，
> agent 照着问诊单与 SKILL.md 回答“本技能只做 16:9 横屏”；即使硬改，`propose.py` 也没有 `--layout`，
> 预览按 1920x1080 校验尺寸，竖屏提案连静帧都出不来。**能力存在但入口不认，等于没有。**

### P0：入口与能力对齐

| 项 | 内容 |
|---|---|
| 现象 | ① 问诊单画幅题只有 3 个横屏选项、hint 写“只做 16:9 横屏”；② SKILL.md §5.5 / §7.5.1 与 design.schema.json 同样声称只做横屏；③ designkit.SIZES 无竖屏尺寸；④ `propose.py` / `filmcheck.py` 无 `--layout`；⑤ previewkit 的 CANVAS 写死 1920x1080 |
| 根因 | 竖屏能力在 1.5–1.8 是**一层层往渲染器里加**的（layoutkit → stylekit → scenes → 分 profile 金帧），但“用户从哪知道它能竖屏”这条链路没人补齐：intake / SKILL / schema / propose / previewkit 全部停在横屏时代 |
| 修法 | ① intake 画幅题加 3 个竖屏选项，hint 改成“两套都支持 + 竖屏要加 --layout portrait”；② SKILL.md §5.5 的 `size` 行与 §7.5.1 表格改写成两套画幅的真实行为；③ `designkit.SIZES` 与 `design.schema.json` 的 size 枚举补 `1080x1920/720x1280/540x960`，采样器 `visual.size` 跟随 layoutkit 的 profile（不再写死横屏）；④ `propose.py` / `filmcheck.py` / `preflight.py` 增加 `--layout` 并在 **import 之前**落到 `VIDEO_STUDIO_LAYOUT`（与 render.py 同一条纪律）；⑤ `previewkit.CANVAS` 从 layoutkit 取 |
| 为什么必须 import 前设 | `scenes.py` 写的是 `from filmkit import W, H`，值在导入那一刻绑死；argparse 之后再设只会得到“画布已定、用户以为在出竖屏”的静默失效 |

### P1：竖屏片真跑一遍暴露的两个门禁问题

| 项 | 内容 |
|---|---|
| 真峰 G5 | 竖屏片 `audio.wav` 叠加峰值 0.872（同期横屏片 0.839），mux 默认 `target_tp=-1.5` 之后 AAC 编码把真峰抬到 **-0.0 dBTP**，G5（≤ -1 dBTP）直接 fail。修法：`film.json` 新增 `mux.true_peak_db`（必须 < 0），`st_mux` 透传给 `K.mux(target_tp=)`；默认值仍是 -1.5，行为不变 |
| VMAF 宽高比 | `qavmaf` 把 `COMPARED_ASPECT = 16/9` 写死，“宽高比不是 16:9 → fail”。竖屏成片 1080x1920 会被判成“被裁切/变形”。修法：新增 `canvas_aspect()` 按 layoutkit 取，横屏片行为不变 |
| web 引擎画布 | `webengine._validate_canvas` 直接拒绝 `w < h`。修法：接受 9:16，其它比例仍拒绝 |

### 验收

| 项 | 结果 |
|---|---|
| selfcheck | **79 条**（新增 78 画幅开关 / 79 真峰目标覆盖）全绿 |
| 竖屏端到端 | `filmcheck --layout portrait` 0 error；`propose --layout portrait` 出的静帧真的是 1080x1920、设计里 `visual.size=1080x1920` |
| 横屏回归 | 同一份横屏剧本 filmcheck 仍 0 error；`--layout` 不传时行为与之前完全一致 |
| ruff | 0 违规 |

## 1.8.4 — 3.9 标准库识别改用"问解释器"而不是"扫目录猜"（2026-11-17）

> 1.8.3 让 py39 job 从"两项崩"缩到"一项错"：`5 三方依赖白名单` 把 `math` 判成第三方。
> 原因是 3.9 回退路径"扫描 stdlib 目录猜名字"，而 Linux 上 `math` 在
> `stdlib/lib-dynload/` **子目录**里。这一版把判据换成**逐个 import 问解释器**。

### P0：标准库判定从"枚举目录"改为"解析模块来源"

| 项 | 内容 |
|---|---|
| 现象 | 真 3.9（Linux）上 `estimate.py: import math（不在白名单）` 等 11 处误报 |
| 根因 | 3.9 没有 `sys.stdlib_module_names`，回退实现靠 `os.listdir(stdlib)` 猜顶层名。而模块布局是按平台的：Linux 的 C 扩展在 `<prefix>/lib/python3.X/lib-dynload/`，Windows 在 `<prefix>/DLLs/`，两者都**不在** stdlib 根目录下。**枚举布局永远会漏**——我先漏了 `unicodedata`（Windows），补了扩展目录后又在 Linux 上漏 `math`（子目录） |
| 修法 | 新增 `_is_stdlib(name)`：对**每个真实 import 的顶层名**判定归属。① `builtin_module_names` / `stdlib_module_names`（3.10+ 快路径）；② 否则 `importlib.util.find_spec(name)` 拿 `origin`，落在 `sys.base_prefix` / `sys.prefix` 内且**不在** `site-packages`/`dist-packages` 里 → 标准库；`built-in`/`frozen` 也算。`t_deps` 不再预建名字集合，改成逐个问 |
| 为什么这样更稳 | 不再为每个平台写一遍目录特例；解释器自己知道模块在哪，Windows/Linux/3.9/3.12 一套逻辑 |
| 验证 | 模拟 3.9（删 `stdlib_module_names` 与 `ast.TryStar/Match`）下：18 个标准库探针（含 `math`/`unicodedata`/`binascii`/`_ssl`/`lib-dynload` 里那些）**全部识别**，7 个第三方探针（numpy/PIL/cv2/edge_tts/playwright/scipy/faster_whisper）**全部排除**；完整 `ci_check` 在原生 3.12 与模拟 3.9 下都 **13/13** |

### 过程记录：一次"测试脚本自己错了"的弯路

中途我写了个模拟 Linux 布局的脚本，把 `sysconfig` 指到空目录——结果 `ci_check` 一片红。
差点把它当成代码缺陷去"修"。实际是**测试脚本的假设错了**（空目录里当然扫不出模块）。
换成正向验证（逐个探针问 `_is_stdlib`）才看清：真缺陷只有一个，就是 `math` 的归属判据。
这条留在 CHANGELOG 里，是因为"修错方向"比"没修"更浪费时间。

### 验收

`selfcheck` **77 条全绿**；`ci_check` **13/13**（原生 3.12 + 模拟 3.9）；`ruff` **0 违规**；
CI 五个 job 全绿。

## 1.8.3 — py39 job 终于真的在 3.9 上跑通（它自己就是坏的那个）（2026-11-17）

> 1.8.2 把 CI 五个 job 修到只剩 `py39` 一个红。修这一个时发现了本轮最讽刺的一条：
> **"Python 3.9 语法兼容"这项检查自己用了 3.10+/3.11+ 的 API**，所以它在 3.9 上必然崩。
> 而这个 job 从 v1.3.0 起就一直红，红的原因没人看——等于这项检查从诞生起就没验证过。

### P0：`ci_check` 自己不能跑在 3.9 上

| 项 | 内容 |
|---|---|
| 现象 | py39 job 上 `ci_check` 两项失败：`5 三方依赖白名单：AttributeError: module 'sys' has no attribute 'stdlib_module_names'`、`8 Python 3.9 语法兼容：AttributeError: module 'ast' has no attribute 'TryStar'` |
| 根因 1 | `t_deps()` 用 `sys.stdlib_module_names`（**3.10+**）来识别标准库顶层名 |
| 根因 2 | `_py39_runtime_violations()` 里直接写 `isinstance(node, ast.TryStar)`（**3.11+**）与 `ast.Match`（**3.10+**）——用来检测"用了高版本语法"的代码，自己先用了高版本 API |
| 为什么长期没发现 | py39 job 一直红，且红的第一个原因是 runner 找不到 3.9（见 1.8.2）。两层红叠在一起，没人往下看第二层 |
| 修法 | `_stdlib_names()`：优先用 `sys.stdlib_module_names`，3.9 上退回"内建 + stdlib 顶层 .py/目录 + **C 扩展**（`DLLs/*.pyd`、`lib-dynload/*.so`）"。只扫 .py 会把 `unicodedata`/`binascii` 这类扩展模块漏掉，进而把合法 import 误报成"不在白名单"（实测第一版就漏了）；`_AST_TRyStar`/`_AST_MATCH` 用 `getattr(ast, ...)` 落成模块级常量，旧解释器上是 `None` 就不参与 isinstance |
| 验证 | 在**模拟 3.9**（删掉 `sys.stdlib_module_names` 与 `ast.TryStar/Match`）下跑完整 `ci_check`：**13 项全绿**；并做负向验证——塞入 `tomllib`/`match`/`except*`/`zip(strict=)` 四种 3.10+ 用法，4 条全部被抓出，说明检查本身没有被削弱 |

### 顺带确认（都不需要改）

- `ast.parse(..., feature_version=(3, 9))` 的元组写法在 3.9 上是**安全**的：CPython 3.9 的 `ast.py` 里明确有 `if isinstance(feature_version, tuple): major, minor = feature_version`。查过源码才敢下结论，不靠"猜它应该支持"。
- `starlette`/`tomllib` 等 3.10+ 用法检测在 3.9 上仍能正常报出（`feature_version` 会拒绝 `match`/`except*` 语法，运行期 API 由 AST 扫描兜住）。

### 验收

`selfcheck` **77 条全绿**；`ci_check` **13 项全绿**（原生 3.12 与模拟 3.9 各一遍）；`ruff` **0 违规**；
CI 五个 job 全绿。

## 1.8.2 — CI 修复：把"从 v1.3.0 起就一直红的两个 job"才修好（2026-11-17）

> 1.8.1 推送后 CI 有 5 个 job 失败。查下来只有 2 项是 1.8.1 自己的问题，另外 3 项是
> **v1.3.0 引入、一直红到今天、没人发现**的老账——因为"红"被当成了常态。
> 这一版把 5 项全部修掉，并修了 1 个"把能查的当成查不了"的真实设计缺陷。

### P0：1.8.1 的提交**漏了 7 个文件**（本次最坑的一条）

| 项 | 内容 |
|---|---|
| 现象 | 远端 `package.json` 还是 1.8.0、README 还是"76 条"、marketplace 中英各说各话，而 `CHANGELOG` 顶部已是 1.8.1 → `ci_check` 第 3/13 项红 |
| 根因 | 这几处改动都是**等长替换**（`1.8.0`→`1.8.1`、`76`→`77`、`69`→`77`、`12`→`13`），文件大小不变；而编辑工具会**保留 mtime**。git 的 stat 缓存据此判断"文件没变"，`git add -A` 直接跳过 → 提交里没有它们。本地 `ci_check` 通过是因为**工作区**是对的，提交内容不对 |
| 为什么本土检查抓不到 | 本地跑的是工作区，不是 `HEAD`。这类"提交与工作区不一致"只有远端才暴露 |
| 修法 | 逐文件 `git hash-object` 与索引比对，把 7 个盲文件补进提交；并在本节记录这个陷阱 |

### P0：`qavmaf` 把"能查的"当成"查不了"（真实设计缺陷）

| 项 | 内容 |
|---|---|
| 现象 | CI（apt 的 ffmpeg 不带 libvmaf）上 `qavmaf --selftest` 11 项里 7 项失败 |
| 根因 | `report()` 的 **libvmaf 能力门禁排在结构性校验之前**。而"上采样 / 尺寸与声明不符 / 非 16:9"这三条是**纯几何判定**（只看 ffprobe 的宽高，连参考帧都不用画），跟 libvmaf 毫无关系，却被一起记成"未执行：ffmpeg 构建不含 libvmaf" |
| 修法 | 把能力门禁挪到结构性校验**之后**（新的第 3.5 步）。几何问题该报 fail 就报 fail，不被"没装 libvmaf"挡在前面 |
| 连带 | `--selftest` 改**三态**：依赖 VMAF 分数的 6 项在缺 libvmaf 时记 `SKIP`（不是 FAIL，也不是 PASS）；几何 3 项在任何机器上都给真实结论。退出码只看真实 FAIL——否则装了 apt ffmpeg 的机器永远红 |

### P1：CI 的三个环境假设全部失效

`ubuntu-latest` 已经是 **Ubuntu 26.04**（日志里的 `Image: ubuntu-26.04`），而 ci.yml 里三个假设都建立在旧镜像上：

| job | 现象 | 修法 |
|---|---|---|
| `py39` | `The version '3.9' ... was not found for Ubuntu 26.04` | 钉 `ubuntu-22.04`（3.9 的生命周期快到期，注释里写明"不再支持 3.9 时连这个 job 一起删"） |
| `web` | `FileNotFoundError: 'ffmpeg'`（35 项里唯一 FAIL） | 显式 `apt-get install ffmpeg` + 一条 `ffmpeg -version` 确认 |
| `skill` | apt 的 ffmpeg **不带 libvmaf** → G11 只能 SKIP | 额外装 BtbN（现 `FFmpeg-Builds/FFmpeg-Builds`）的 **n8.1 gpl 静态构建**：gpl 变体才有 libx264，vmaf 由 `scripts.d/45-vmaf.sh` 编进所有变体。下载失败只 warn、不红（网络抖动不该让整个 job 红），但会打印能力探测结果——探测不到就是 SKIP，**绝不静默写成 pass** |

### P1：行尾统一（`.gitattributes` 要求 eol=lf）

仓库有 29 个文本文件在工作区是 CRLF（`.gitattributes` 明文 `* text=auto eol=lf`）。它们提交时会被归一化，所以仓库里一直是 LF；但工作区 CRLF 会让编辑器/工具反复产生"改了 5000 行"的假 diff。已全部归一化，内容不变（`git diff` 只有本版真实改动）。

### 验收

`selfcheck` **77 条全绿**；`ci_check` **13 项全绿**；`ruff` **0 违规**；
`qavmaf --selftest` 本机 **11/11 PASS**（有 libvmaf）、模拟无 libvmaf **5 PASS / 0 FAIL / 6 SKIP**；
四份金帧基线像素一致；CI 五个 job 全绿（见下）。

## 1.8.1 — 全面审查修复：枚举校验静默失效 + 导入即崩 + 把 lint 接进 CI（2026-11-17）

> 本轮是「全项目审查 + 修复」，分四路并行（脚本 lint / 资产与工具 lint / 文档一致性 / 门禁覆盖）。
> 结论：1.8.0 的功能面是完整的，问题集中在**"声明了却没执行"**——最贵的那一类。
> 三个 P0 全部属于"注释/配置写着有，实际一行都没跑"，而 CI 从来没跑过 ruff 正是它们能活下来的原因。

### P0：`filmcheck` 的枚举校验在 v1.0.2 被静默删掉

| 项 | 内容 |
|---|---|
| 现象 | `film.json` 里写 `"engine": "TOTALLY_BOGUS"`、`lines[0].type="NOT_A_SCENE_TYPE"`、`kind` 拼错 —— `filmcheck` 全部 **exit 0 / 0 error / 0 warning**，当作合法剧本放行 |
| 根因 | v1.0.2（`b4378ca`）为了删掉 `style` 的 `enum_dynamic` 动态校验，把**紧挨着的通用 enum 分支一起删了**（`if enum and isinstance(val, str) and val not in enum`）。那一行注释保留至今："LINE_SPEC 里已经有 enum（KINDS 与 voicekit.TONE_IDS 是同一组 6 个），那是 ERROR 而不是 WARN"——注释在、执行不在 |
| 为什么贵 | 非法 `kind` 会让 voicekit **静默回落**默认声线；非法 `type` 会让 grammar **静默换构图**。都是"跑得通、成片出来才发现不对"，属于本项目历史上最贵的一类缺陷 |
| 修法 | 恢复通用 enum 校验（`rep.err(..., "bad_enum")` + `_suggest` 拼错建议）。**不**恢复 `enum_dynamic`：`style` 现在是 inert 键，那条动态分支已经不需要 |
| 回归网 | 新增 selfcheck 第 77 条：泛化遍历 filmcheck 的**全部** `*_SPEC`，对每一处 `enum` 塞非法值，必须收到 `bad_enum`；同时验证夹具 `film.json` 不被误伤。已做负向验证：把通用 enum 段临时挪走后第 77 条立刻红 |

### P0：`tools/estimate.py` 的兜底路径少一个 `import os`

| 项 | 内容 |
|---|---|
| 现象 | `python tools/estimate.py` 在 layoutkit 导入失败时**直接崩在导入期**：`NameError: name 'os' is not defined`（`_canvas()` 的 fallback 分支读 `os.environ`） |
| 为什么长期没发现 | 只有"拿不到 layoutkit"时才走那条路——正常 checkout 里永远不触发。它恰好是 ruff `F821`（undefined name）**必然报出**的缺陷，而 CI 从没跑过 ruff |
| 修法 | 补 `import os`；实测两条路都对：正常路径 `(1920,1080)`、屏蔽 layoutkit + `VIDEO_STUDIO_LAYOUT=portrait` 走 fallback 得 `(1080,1920)` |

### P0：把 ruff 接进 CI（这三个缺陷的共同根因）

`pyproject.toml` 里 ruff 从很早就有配置（`select = F,E9,B`，只挑"真 bug"级别），但**没有任何 job 跑它**。
于是 F821（未定义名字）、F841（死赋值）、B023（闭包绑循环变量）这类缺陷一路跟着发布。
配置存在却不执行，比没有配置更糟：它让人以为已经查过了。

- `ci.yml` 的 `repo` job 新增两步：`pip install ruff==0.17.4` + `ruff check . --output-format=github`。
  **独立 step 而不是塞进 ci_check**：ci_check 要能在裸机器（只装 python）上跑，这条需要先装 ruff。
- 同时清掉存量 **61 条**违规（33 个文件）：B904×34（补 `from e`/`from None`，异常消息逐字未动）、
  B007×12（循环变量改 `_` 前缀）、F841×10（死赋值删除）、B023×2（默认参数绑定）、
  F401×1、B033×1（`ci_check` 的 `LOCAL_MODULES` 里 `"layoutkit"` 重复了一遍）、F821×1（上面那条）。

### P1：`SUB_MAX_CHARS` 不是没用 —— 它是刻意的 re-export

lint 清 F401 时把 `filmkit.py` 里 `from layoutkit import ... SUB_MAX_CHARS` 删了，selfcheck 第 73 条立刻
`AttributeError`。第 73 条的职责正是"画布常量单一真源"：它把 filmkit 导出的 W/H/SAFE/SUB_BAND/
SUB_MAX_CHARS **逐个**与 layoutkit 比对，防止有人把数字写回 filmkit 造成两处漂移。
所以这处 F401 是误报，改为 `# noqa: E402,F401` + 中文注释说明为什么必须保留。

### P1：补齐三处零覆盖的门禁

| 覆盖 | 之前 | 现在 |
|---|---|---|
| `tools/silhouette_qa.py --selftest`（G13 剪影判据本体） | 从没进过 CI（selfcheck 第 55 条只验"场景类型集合一致"，验不到判据） | `skill` job 独立 step，约 1.1 秒 |
| `tools/audio_similarity.py --strict`（A/B/C/D 四组音频阈值） | 一直是只读诊断工具，从没在 CI 里按阈值判过 | `skill` job 独立 step，约 4.5 秒 |
| 英文口径的条数断言 | 只认中文"N 条/仓库体检 N 项" | 加 `N self-check assertions` / `N repo checks` 两条正则 |

补第三条的直接动机：`marketplace-entry.json` 的英文简介长期写着"69 self-check assertions and 12 repo
checks"，而中文简介已是 76/13 —— 同一份分发页的中英两半各说各话，第 13 项检查却一路 PASS。
现在中英两边都会被核。

### P1：文档与代码对齐（竖屏早已不是"横屏结构"）

1.7.0 把 `compare`/`process` 改成竖屏原生、1.8.0 补了 `chart`，但四处描述停在 1.6.0 之前的说法：

| 位置 | 修前 | 修后 |
|---|---|---|
| `render.py --help --layout` | "compare/process 等构图内部**仍是横屏结构**" | 版式骨架与 compare/process/chart 都已竖屏原生，剩下的是排版节奏未复核 |
| `layoutkit.py` 模块 docstring | "10 类构图的内部比例常量仍按 16:9 写……是版式重设计，不是改个系数" | 说明版式骨架与重点构图都已原生，剩余边界是节奏 |
| `selfcheck.py` 第 75 条 docstring | "版式几何仍是横屏那套（按比例折算）" | 同上 |
| `SKILL.md` §9 | "compare/process 的构图内部仍是横屏结构" | 同上 |

### 验收

`selfcheck` **77 条全绿**（新增第 77 条）；`ci_check` **13 项全绿**；`ruff check .` **0 违规**
（新接进 CI）；四份金帧基线（横屏/竖屏 × 整片/构图）**像素全部一致**；
`estimate.py` 正常路径与 fallback 路径都能跑。

## 1.8.0 — 竖屏收尾：chart 原生 + 构图层金帧 + estimate 按 profile（2026-11-17）

> 1.7.0 把 `compare` / `process` 的方向改对了。这一版补完剩下的三件：`chart` 的标签位置、
> 构图层（不是整片）的像素基线、以及 `estimate.py` 的 profile 感知。

### P0：chart 改竖屏标签位置

| 项 | 内容 |
|---|---|
| 现象 | 横屏版把标签画在 `bar_x0 = 640` 的**左边**，竖屏整幅只有 1080 宽 → 标签被 `_fit_px` 钳到 0（与条压在一起），数值直接画到画布外 |
| 修法 | `_draw_chart_portrait`：标签在条上方、条从 x=100 起跨到 x=980、数值够长放条内右端、太短放条外 |
| 为什么保留横向条 | 比较一组同类数值时"最长条"比"最高柱"好读；而且竖屏纵向正好放得下 6 条 |

### P0：构图层金帧（补一个真实存在的洞）

| 项 | 内容 |
|---|---|
| 洞 | 整片金帧用夹具 `film.json`，只有 hook/body/outro 三类。`compare` / `process` / `chart` 这些**按 scene_type 分派**的绘制器改了，整片金帧**一个像素都不会变**——1.7.0 给这三类各加了竖屏实现，等于没有回归网 |
| 修法 | `golden_frames.py --compose`：按 scene_type 逐类渲一帧取哈希，存 `golden_frames_compose.json`（横屏）/ `golden_frames_compose_portrait.json`（竖屏）。与整片时刻基线完全分开命名 |
| 一次命名踩坑 | 第一版把 `--golden` 再按 profile 追后缀，结果 `--layout portrait` 已改过 `--golden`，产出 `golden_frames_portrait_portrait.json`——两个 profile 各写一份互不相同的名字。改成固定名（`_compose` / `_compose_portrait`），不派生 |
| 自检 | 新增第 76 条：当前 profile 的构图层基线必须存在且逐类一致；缺基线记 SKIP（不是 PASS）。已做负向验证：改坏其中一个 sha256，selfcheck 立刻退出 1 |

### P1：estimate.py 按 profile 预演

| 项 | 内容 |
|---|---|
| 画布 | 从 `layoutkit` 读 W/H（拿不到再按环境变量判，最后退回横屏常量）。三条路都不抛异常——预演工具自己不该因为取不到画布而崩 |
| 耗时 | 竖屏乘 `PORTRAIT_COST_FACTOR = 1.23`（**实测比值**：同一套 10 类构图各渲 120 帧，横屏 174.5 fps / 竖屏 141.5 fps）。竖屏像素数与横屏相同，但绘制调用更密（list/compare/process/chart 都变成多个纵向块） |
| 比的是比值 | 夹具内容偏简单，绝对帧率远高于 `PIL_FPS` 的 40–80（那是中等复杂度真实片的口径）；比值与内容复杂度弱相关，所以只搬比值。输出里标「实测比值」，不再写「未实测」 |
| 横屏不受影响 | 系数恒为 1.0；横屏的预演数字与 1.7.0 完全一致 |

### 验收

`selfcheck` **76 条全绿**；`ci_check` **13 项全绿**；四份金帧基线（横屏/竖屏 × 整片/构图）全部一致；
`estimate.py` 在两种 profile 下都能跑，横屏数字未变。

## 1.7.0 — 竖屏构图的内部几何也改原生（compare 上下 / process 竖向）（2026-11-17）

> 1.6.0 让竖屏**版式骨架**原生（标题与卡片怎么摆），但 `compare` / `process` 的**构图内部**
> 还是横屏结构。这一版把这两个也改了，竖屏不再有「方向错」的构图。

### P0：compare 改上下对照

| 项 | 内容 |
|---|---|
| 为什么 | 1080 宽减掉两端留白，左右一栏只剩 ~460px；中文正文一行 7~8 字，三条要点要折 2~3 行，读起来是断的 |
| 修法 | `_draw_compare_portrait`：上下两栏（y=470 / y=880）+ **横中缝** + 每栏 920px 宽，栏头与要点左对齐 |
| 对齐横屏 | 栏头优先级、最多 3 条、反相高亮（周期 3.2s，两栏轮流）、无栏头时画 VS 徽标——全部保留，只换方向 |

### P0：process 改竖向流程轴

| 项 | 内容 |
|---|---|
| 为什么 | 横向轴在 1080 宽里五个节点每个 ~150px，而 4 个中文字的标签就要 130px+，标签必然重叠 |
| 修法 | `_draw_process_portrait`：竖向轴（x=150，y 480→1420）+ 编号在左、标签与注释在右并排 |
| 对齐横屏 | 素净设计下不画 3px 环改实心点、进度光点沿轴匀速——规则一致 |

### 分派方式

`_draw_compare` / `_draw_process` 在 `H > W` 时转调竖屏实现，横屏路径**一行没动**。
这是这套代码里第三次用同一形状：`_scene_layout`、`_fit_px`、现在这两处——
**先判画幅、再分支**，横屏永远是原路径，金帧逐字节不变。

### 自检第 75 条补两条断言

`cmp_mode` / `prc_mode`：竖屏下 `compare` 与 `process` 必须真的走到自己的分支（函数存在且能渲出
整幅图）。只验「画布对、能出图」不够——落回横屏实现同样满足，而那正是要防的假适配。
已做负向验证：把两个竖屏函数临时挪走后，这两条断言确实会红。

### 边界（仍是 experimental，但理由变了）

「方向」的问题已经解决，剩下的是「节奏」：`estimate.py` 的耗时基准是 1080p 测的；
`hold` / 段落最小长度按横屏调过；`compare` / `process` 的竖屏分支**没有像素基线**（只在自检里）。
所以 `--layout portrait` 仍打印 warn，措辞改成「版式骨架与重点构图已原生，但排版节奏未按竖屏复核」。

### 验收

`selfcheck` **75 条全绿**；`ci_check` **13 项全绿**；横屏金帧三帧像素一致（`552860a2b5fd /
a857b2d60782 / e16b5d00302d`，从 1.3.0 至今未变）；竖屏金帧按重录后的基线一致。

## 1.6.0 — 竖屏版式骨架原生 + 分 profile 金帧 + 输出白名单按画布判（2026-11-17）

> 1.5.0 让竖屏「能出片、字不出画」，但版式是把横屏几何按比例折算来的：内容挤在上半屏、
> `left-stack` 仍是左文右卡。这一版把**版式骨架**换成竖屏原生坐标，并把回归网补齐。

### P0：分 profile 金帧（先建网，再改版式）

| 项 | 内容 |
|---|---|
| 现象 | 只有一份 `golden_frames.json`（横屏）。改竖屏版式会逼着重录横屏基线，而横屏明明没变——于是要么不敢改竖屏，要么把横屏基线一起动了，从此不知道哪次是真回归 |
| 修法 | `golden_frames.py --layout landscape\|portrait`；横屏仍用 `golden_frames.json`，竖屏用 `golden_frames_portrait.json`。`--layout` 在**任何 import filmkit/scenes 之前**落到环境变量（`scenes` 用 `from filmkit import W,H`，导入期就绑死了） |
| 为什么必须先做 | 它是改竖屏版式的前提。没有分 profile 基线，「改竖屏版式」和「把横屏弄坏了」在 diff 上长得一模一样 |
| 验收 | 横屏三帧 sha256 从 1.3.0 至今**一次没变**（`552860a2b5fd / a857b2d60782 / e16b5d00302d`） |

### P0：竖屏原生版式骨架

| 项 | 内容 |
|---|---|
| `stylekit.LAYOUTS_PORTRAIT` | 三套骨架各有一套 1080x1920 坐标；`_scene_layout` 在竖屏下**直接取用、不再折算**（再折一次就是二次缩放，卡片会被压到上半屏） |
| 三套骨架怎么分 | 竖屏没有真正的左右两栏，所以靠**纵向节奏与密度**区分：`left-stack` 宽松留白 / `center-stack` 上下对称 / `split-right` 紧凑高密度 |
| 一次出图就看出的错 | `split-right` 第一版被写成「卡片在上、标题在下」，正文段先出条目后出标题，读起来是错的。竖屏下它不是「右」了，而是「紧凑」——已改正并写进注释 |

### P1：正文下边界不再写死 1080 的高度

`856`（= 1080 版字幕带上沿 872 − 16）曾在 4 处硬编码，竖屏下它落在画面中间，卡片区被压到上半屏。
改为 `scenes._BODY_LIMIT = SUB_BAND[1] - 16`，两个 profile 都成立。横屏取值不变（872−16=856），
所以横屏金帧仍然逐字节一致。

### P1：输出白名单按画布判，不再写死 16:9

`filmkit.video_plan` 原来硬编码「只做横屏 16:9」。现在按**当前画布**的宽高比判断：竖屏画布配
`VIDEO_OUT_ALLOWED_PORTRAIT = ((1080,1920),(720,1280),(540,960))`，横屏给横屏那张表。
竖屏画布下要输出横屏（或反过来）仍直接报错——那是换整套版式，不是缩放。
`filmcheck` 照旧直接调 `video_plan`（只做错误翻译），所以两边不会各写一套判据。

### 自检

第 75 条扩了一条**反向断言**：竖屏版式必须是原生（`ST.LAYOUTS_PORTRAIT` 生效且与横屏同名的
`panel_y` 不同）。只验「画布对、能出图」是不够的——等比缩放同样满足那两条，而它正是要防的退化。

### 边界（仍是 experimental）

版式**骨架**原生，但**构图内部**仍是横屏结构：`compare` 还是左右对照（竖屏该上下）、
`process` 还是横向流程轴（竖屏该竖向）。所以 `render.py --layout portrait` 仍打印 warn，
只是措辞从「版式几何仍按横屏设计」改成「构图内部仍是横屏结构」——文档跟着事实走。

### 验收

`selfcheck` **75 条全绿**；`ci_check` **13 项全绿**；横屏金帧三帧像素一致；
竖屏金帧按新基线三帧像素一致；竖屏实跑 1080x1920 出图。

## 1.5.0 — 竖屏可出片（experimental）+ 文字不出画的构造性保证（2026-11-17）

> 1.4.0 把竖屏的"第一步"（layoutkit 单一真源）做完了，这一版把**选择机制**与**底线保证**补上：
> 竖屏现在能出片、字不出画、有自检守着；但仍然不是"竖屏原生版式"，所以标 experimental。

### P0：竖屏 profile 与选择机制

| 项 | 内容 |
|---|---|
| 画布 | 新增 `PORTRAIT`（1080x1920）：SAFE `(65,120,1015,1610)`、SUB_BAND `(80,1450,1000,1616)`。字幕带**整体上移**——竖屏底部约 15% 常被系统 UI/评论区盖住，照抄横屏的 1030/1080 等于字幕被挡 |
| 选择 | `VIDEO_STUDIO_LAYOUT` 环境变量（**必须在 import scenes 之前**；`scenes.py` 写的是 `from filmkit import W, H`，导入期就绑死了） |
| CLI | `render.py --layout portrait`：顶部先扫一遍 argv 把值落到环境变量，再正常 argparse。否则"解析完参数才设环境变量"会让 `--layout` **静默失效**（用户以为在出竖屏，实际出横屏——最坏的那种 bug） |

### P1：让竖屏真的不崩、不出画

| 项 | 内容 |
|---|---|
| 字号 | `scenes._TYPE_SCALE = W/1920`（竖屏 0.5625，横屏恒 1.0）。在 `_font` 这唯一的字体入口折算，横屏零影响 |
| 版式几何 | `scenes._fit_layout`：把 `ST.LAYOUTS` 的 x/y 与宽度按画布比例折算。**横屏原样返回同一个对象**（不是副本）——横屏路径不能多出任何 float 往返，否则金帧会因浮点误差漂移 |
| 标题锚点 | `_title_anchor` 在非横屏时把左对齐锚点钳进 SAFE：`title_x=1030` 折算到 1080 宽是 579，左对齐标题要往后排 400+px，会直接从右边出画（实测竖屏 split-right 标题被切掉半个字） |
| 文字不出画 | `scenes._fit_px` 放在**唯一的绘制入口** `_draw_text`：把文本左边界钳进 SAFE，并记录 `_CLAMPED`。放在这里而不是各构图锚点，是因为前者是**保证**、后者是**猜测**——10 处锚点漏一处就是一段文字被切 |

### 自检

新增第 **75** 条：竖屏画布必须真的是 1080x1920（防静默回落横屏）、10 类构图全部能出图不抛异常、
塞一段明显过宽的文字必须被 `_fit_px` 钳住并留痕。

### 明确的边界（写在代码与文档里，不是口头承诺）

**竖屏不是竖屏原生版式**：内容偏上、下半屏留白、`left-stack` 仍是左文右卡、`compare` 仍是左右对照。
折算能让它"能看、不崩、字不出画"，到不了"好看"。所以 `render.py --layout portrait` 打印 warn，
`references/portrait-and-motion.md` 写清了竖屏原生版式的 5 步路径（版式变体 / 分 profile 金帧 / 重算断言阈值 /
filmcheck 白名单 / estimate 基准）。

### 验收

`selfcheck` **75 条全绿**；`ci_check` **13 项全绿**；`golden_frames --check` **三帧像素一致**
（竖屏的所有分支都在 `W != 1920` 时才生效，横屏走原路径）。

## 1.4.0 — 画布单一真源 + 审美分接入提案（2026-11-17）

> 1.3.0 的收尾：`references/portrait-and-motion.md` 里写的"竖屏第一步"与"审美质检接进流"，
> 这一版落到代码上。两条都守着同一个口径：**默认渲染零变化**（金帧逐像素一致），
> 新能力要么是新模块、要么是显式开关。

### P1：画布/安全区收成单一真源（`layoutkit.py`）

| 项 | 内容 |
|---|---|
| 现象 | `W, H` / `SAFE` / `SUB_BAND` 在 `filmkit` 顶部各写一遍，`scenes.py` / `preflight` / `qa_frames` 又各自 `from filmkit import` 复制一份。"改画布尺寸"于是等于"找到所有副本"——而竖屏恰好就是改画布尺寸，所以它一直没被做 |
| 修法 | 新增 `scripts/layoutkit.py`：一份 `LANDSCAPE` profile 提供画布与安全区，`filmkit` 从它取常量，不再写死数字。`profile()` 返回**副本**，避免把单一真源变成共享可变状态 |
| 边界 | **没有**把 `W/H` 做成运行时可切换：`scenes.py` 用 `from filmkit import W, H` 在导入期绑死，真支持竖屏得让构图接受 profile 参数。在这里假装"已支持竖屏"只会让后来的人以为几何适配好了——竖屏的第二步/第三步仍留在 `references/portrait-and-motion.md` |
| 自检 | 新增第 73 条：`layoutkit.verify_defaults()` 与**写死的历史值**比对（不拿自己比自己），并要求 `filmkit`/`scenes` 取到的值一致、`profile()` 给的是副本 |

### P2：审美分接进提案（`propose.py --critic`）

| 项 | 内容 |
|---|---|
| 现象 | `critic.py` 上一版只能手动跑，"挑候选时顺手看一眼"这一步在流程里没有落点 |
| 修法 | `propose.py --critic`：候选联系表交给 `critic.py` 打分并打印。走**子进程**而不是 import——提案器本身只要 stdlib，把可选依赖（numpy/PIL）塞进主流程会让"没装 numpy 也能提案"失效 |
| 边界 | 分数**不进** `proposal.json`（那是契约），失败只提示不阻断 |
| 自检 | 新增第 74 条：同图两次打分必须相同（确定性）、`metrics` 必须齐全、联系表必须被识别为拼图并跳过安全区判定 |

### 两个口径修正（都是被真实输出顶回来的）

| 项 | 内容 |
|---|---|
| 候选标签 | 候选联系表统一叫 `_sheet.png`，只取 basename 会得到三个一样的 `_sheet`，分不清 A/B/C。下划线开头的名字改用**父目录名** |
| 安全区判据 | 第一版判"内容离画框 < 2.5% = 贴边"，把**正常的全出血底色 + 左侧贴边色带**判成"边距偏窄 4.8%"。改成按 `layoutkit.SAFE` 判越界（这才是设计契约），并让**联系表跳过这一项**——拼图边界由拼贴决定，与"正文离画框多远"无关（误报实测 745px） |

### 验收

`selfcheck` **74 条全绿**（新增 73/74）；`ci_check` **13 项全绿**；`golden_frames --check` **三帧像素一致**
（`layoutkit` 接线后逐字节未变，只有 `filmkit_sha1` 输入指纹的 NOTE）。

## 1.3.0 — 削上下文税 + 补 CI 盲区 + 审美质检（2026-11-17）

> 依据：一轮完整审计（不是会话反馈）。结论是**功能不缺，缺的是“每次都在交的税”和“从没被验证的断言”**：
> frontmatter description 每轮占 734 字；SKILL.md 98 KB 触发即全量进上下文；
> CI 只装 numpy/Pillow，于是**最重要的画质门禁（cv2 锐度比）整年在 CI 上走降级分支**；
> 四个自带 `--selftest` 的模块一个都没进 CI；"3.9 语法兼容"这条断言没有任何 job 真跑 3.9；
> 文档里的"N 条断言"三处写了两个值。

### P0：把每轮的上下文税降下来

| 项 | 内容 |
|---|---|
| 现象 | frontmatter `description` 734 字，且它**不是只在触发时**进上下文——每一轮系统提示里都有 |
| 修法 | 压到 373 字（中文触发词 + 一句英文能力边界），流程细节留给正文 §0.4/§5 |
| 护栏 | `ci_check` 第 4 项新增 `DESC_MAX_CHARS = 400` 上限断言（以前只有下限 20） |
| SKILL.md 减重 | §12「参考机器环境事实」→ `references/machine-facts.md`（换机就失效的数字不该常驻）；§10 脚本长表 → `references/script-index.md`，正文只留"哪个脚本干什么"的 11 行短表；98 KB → 87 KB（实测 98182 → 87206 字节） |

### P0：CI 覆盖对齐真实依赖

| 项 | 内容 |
|---|---|
| 现象 | `skill` job 只 `pip install numpy Pillow`；而 "编码锐度比 ≥ 0.85" 这条画质门禁**只由 cv2 实现**，缺了就降级 WARN —— 等于最重要的一条门禁从没在 CI 上真跑过 |
| 修法 | 装 `opencv-python-headless scipy`；新增 `musicgen`/`qaasr`/`qavmaf` 三条 selftest；`webengine` 单独一个 job（要下 chromium）；新增 `py39` job 用真 3.9 解释器跑仓库体检 |
| Windows | 新增 `skill-windows` **advisory** job（`continue-on-error`）：`filmkit` 有 `os.name == "nt"` 分支、字体全是 `C:\Windows\Fonts\*`，这条最可能坏的路径以前零回归。等连续绿几轮再转必过 |

### P1：数字与依赖的可复现

| 项 | 内容 |
|---|---|
| 条数漂移 | 新增 `ci_check` 第 13 项「断言条数一致」：AST 读 `selfcheck.CASES` 真实长度，与 SKILL.md/README/ci.yml 里"N 条断言/N 条全绿"的口径逐处比对（只认总数句式，`第 35/36 条` 这类序数不误伤）——第一版正则就误报了 4 处 |
| 依赖上界 | `requirements.txt` 从只有 `>=` 改为 `numpy>=1.24,<3`、`Pillow>=10.0,<13`、`edge-tts>=6.1,<8`、`opencv…<6`：以"可复现"为卖点的项目，上游小版本漂移会同时打穿金帧与锐度门禁 |
| 工具链 | 新增 `pyproject.toml`（ruff/mypy/pytest 配置，**没有** `[project]`：这是 npm 包，pip 不该装它）。规则只开 F/E9/B：历史代码一上来开 ALL 只会得到几千条告警然后被 noqa 埋掉 |

### P1：单真源与交付凭据

| 项 | 内容 |
|---|---|
| 字体双真源 | `FONT_CANDIDATES` 与 `FONT_FAMILIES["sans"]` 各抄一份同一批路径，加字体要改两处。现在 sans 由 `FONT_CANDIDATES` **派生**（`mono` 不进族表），并顺手补上 macOS PingFang 的 light 回退 |
| 绝对路径 | `gates.signoff_state` 的 detail 会把 `%TEMP%\vs-smoke-xxxx\signoff.json` 整个写进 `out/QC-REPORT.md`——交付凭据里出现作者机器的临时目录。改为只报 basename |
| package.json | `files` 由 6 行逐个列 `tools/*.py` 改为整目录 `tools`：以前新增 `tools/foo.py` 会漏进包（`ci_check` 第 6 项虽能兜住，但那是事后报警） |

### P2：审美质检与门面

| 项 | 内容 |
|---|---|
| 新增 `scripts/critic.py` | 四层 QA + VMAF + ASR 全在回答"不能出错"，没有一条回答"好不好看"。它做**离线启发式**打分（安全边距 / 明暗对比 / 色相分散 / 文字密度 / 重心平衡 → 0-100），并留 `--vlm-cmd` 挂钩把联系表交给用户自己的 VLM 命令（本脚本不联网、不带 key）。**不改 `proposal.json`**、不进 `--stage qa` 账本：审美分不该绑架交付 |
| 口径校准 | 对比度最初用 p5–p95，结果一张**正常的浅底列表页**只有 0.066（误报"低对比"）；实测 p2/p98 = 0.081、p1/p99 = 0.63、p0.5/p99.5 = 0.73 —— 文字只占 1% 时宽分位带落在底色自身的窄带里。改成"底色（边框众数）与尾端 0.3%/99.7% 的较大差"后同一张图 0.066 → 0.69 |
| 新增 `scripts/studio.py` | 20+ 脚本、约 200 个开关，对人是记忆负担、对 agent 是犯错概率。薄门面只做映射 + **未知参数原样透传**，现成脚本一个都不改（门面坏了也不影响出片） |

### 验收

`tools/ci_check.py` **13 项全绿**（原 12 项 + 断言条数一致）；`skills/video-studio/scripts/selfcheck.py` **72 条全绿**
（CASES 未动——这一版改的是上下文、CI、依赖与文档，**没有动渲染行为**，所以金帧基线不需要重录）。

## 1.2.0 — 默认素净（无细线）+ 前景锁定（不抖）（2026-11-16）

> 依据：真实会话反馈「生成的视频默认带着一些细线」「大部分画面有比较明显的抖动和移动」。
> 两条都不是偶发瑕疵，而是默认设计的选择（以下描述的是 1.2.0 之前的默认行为）：
> 8 种母题全用 1~2px 细线构形，底纹还叠 grid/scanlines，采样器在 8 种母题里等概率抽；
> 镜头缓推把整块前景以 0.03px/帧的速度推开，`int(round())` 取整后变成「每几帧整块跳 1px」
> ——观众看到的是抖，不是推。现已改为：默认只采 `plain`、不推镜、前景锁定。

### P0：默认不画细线（新增素净母题 `plain`）

| 项 | 内容 |
|---|---|
| 现象 | 每部片子都带细线：括角刻度 1px、hairlines 页眉、letterbox 内缘、grid/scanlines 底纹、chip-left 的通栏进度条（当时 3px，现为 6px 块） |
| 根因 | 细线不是偶发，而是母题与底纹的实现方式（`_motif_layer` 全部由 `width=1/2` 的线与 1px 填充矩形组成）；采样器在 8 种母题里等概率抽，默认几乎必然带线 |
| 修法 | 新增第 9 种母题 `plain`（素净）：装饰层整层不画、`texture=none`、卡片 `outline_a=0`；默认母题池只留 `plain`，HUD 默认 `none` |
| 描边 | 素净下走两条路：**不画**（hero 同心弧、list 焦点底线、compare 扫描高光、chart 1px 网格）；**加粗到 6px**（强调条 / 对比中缝 / 表头下划线 / 流程轴 / 章节线 / 图表扫描带）。判据是 `selfcheck` 第 71 条：10 类构图的绘制调用里没有 `width<4` 的 line、也没有「长>=40 且厚<=3」的色条 |
| HUD | `chip-left` / `corner-line` 的通栏进度条从 3px/2px 细线改成 **6px 块**（1px 胶囊描边保留在 `chip-left`）；默认 `hud=none`，所以默认画面里根本没有 HUD 这一层 |
| 顺带修的四条 | ① `corner-line` 原本不接 `_lw`，素净下仍画 2px 角线 → 现在过 `_lw`，`selfcheck` 71 扩到「HUD 打开时也 0 细线」；② **遮幅（letterbox）黑边被 push 缩放吃掉**（40px → 0px）→ 黑边改成缩放后贴的固定 overlay，push=0.12 下实测恒 40px，也被 71 覆盖；③ `_plate` 里 `int(scene_decor)` 遇脏数据（`"abc"`/NaN）直接抛 ValueError → 统一走 `_decor_level()` 容错；④ 遮幅下 HUD 的胶囊/角线原本压在 40px 黑边上 → `_hud` 按 `motif.detail.top` 整体下移 |
| 保留 | 其余 8 种母题仍在：brief 点名「括角 / 细线 / 手绘 / 色块 / 极简 / 遮幅 / 信号 / 放射」即可采到；手改 `design.json` 同样生效 |
| 自检 | 新增第 71 条：默认设计母题层全透明、纹理 none、10 类构图的绘制调用里没有 `width<4` 的 line / 没有「长>=40 且厚<=3」的色条 |

### P1：前景锁定 + 默认不推镜（无抖动）

| 项 | 内容 |
|---|---|
| 现象 | 段落中段画面整体轻微跳动；`flicker_scan` 报 0、VMAF/SSIM 都很好（位移型瑕疵） |
| 根因 | `_push_scale` 把 push（0.02~0.14）均摊到整段，`_View.x/y` 用 `int(round())` 取整；4% 推镜在 8 秒里只走 7px = 0.03px/帧，取整后每几帧整块跳 1px。实测文字锚点位移频率 push 0.02 → 0.67 次/秒、0.04 → 1.25 次/秒、0.14 → 4.4~12 次/秒，一次跳跃 5000+ 像素差 >40 灰阶 |
| 修法 | `_view()` 恒返回 `_View(1.0)`：**前景不跟相机**，只有底版按端点预烘 + blend 缩放；`designkit._PUSHES` 默认只剩 `0.0`；`_DEFAULT_PUSH = 0.0`；quote 引号的 6px 上下浮动（0.1px/帧）改成只调透明度 |
| 副产品 | 段落中段是整帧静止：实测 statement / stat / compare / quote 相邻帧差 0，其余构图只剩各自的局部动效（>=200px/s，取整看不出台阶） |
| 自检 | 新增第 72 条：`_view` 与 `s` 无关、`push=0` 时缩放恒 1.0、标题带连续 30 帧逐字节一致 |

### P2：旁白默认单声线（一个播音员，不是广播剧）

| 项 | 内容 |
|---|---|
| 现象 | 默认每条片抽 1~3 把声音并按 kind（hook/body/quote/outro）轮换，同一部片前半段男声、金句换女声 |
| 根因 | `_make_design` 用 `vcount = 1 + h("vcount") % 3` 无条件采样多声线；它本是"多声线方案"的采样维度，却被当成了默认 |
| 修法 | `vcount` 默认 1：四个 kind 的 `map` 都指向同一把声音，`max_distinct=1`；只有 brief 原文明确要求（对话/多人/访谈/广播剧/分角色/男女声…）才采 2–3 把；显式说"一个人念/同一个人/不要多声线"压回单声线（avoid 优先级最高） |
| 兼容 | `design.audio.voice.map` 手改、`lines[].voice` 逐句覆盖、`script.voice` 对象写法全部照旧生效，优先级不变（显式 > 设计 > 风格包） |
| 自检 | 第 28 条改写：默认 4 句样片必须只用 1 把声音且 `max_distinct=1`；题目写"多人对话"时必须采到并用上 >= 2 把 |

### 验收

自检 **72 条全绿**（原 70 条 + 细线 1 条 + 抖动 1 条，第 28 条按单声线契约重写，约 21 秒）；`tools/ci_check.py` **12 项全绿**；
默认采样 12 套全部是 `plain + none + push=0 + 单声线`，两两结构签名互不相同（转场/缓动/编号/配色/配乐/声线/版式仍在分叉）。

矩阵回归：9 母题 × 3 HUD × 10 类构图 = **270 个组合**全部渲染成功、尺寸均为 1920×1080（覆盖 `variant=1` 与 `center-stack`，即最挤的几何）。
细线计数（同一记录器口径）：素净 **0** 条，brackets 30 / hairlines 19 / signal 16 条——装饰型母题仍然画线，素净才没有。
金帧基线已按新渲染重录（3 帧像素一致）；`golden_frames --check` 无 NOTE。
## 1.1.0 — 出片前一次问完 + 任何题材优先明亮活泼（2026-11-13）

> 依据：真实会话反馈。同一入口 `/video-studio` 有时一个问题不问就一路跑到成片，有时只问一两个；
> 用户到成片才第一次看到自己的片子长什么样，返工全落在渲染之后。另一条：不论什么题材，
> 应优先提供明亮、活泼的主题给用户挑。

### P0：出片前问诊（消掉「问不问看运气」）

| 项 | 内容 |
|---|---|
| 现象 | 同一入口，有的任务全程无提问，有的只问 1–2 个决策；提问数量与顺序随 agent 当场发挥而变 |
| 根因 | 提案层只回答「外观谁来拍板」，素材/时长/气质/声线/配乐这些**输入**没有固定落点；没人把关时 agent 直接从半句话里猜完 |
| 修法 | 新增 `scripts/intake.py`：固定 7 题（题材/时长/主题气质/画幅/旁白声线/配乐/补充硬要求）→ `work/intake.json`，定稿合成 `work/intake.brief.txt` 再喂 `propose.py --brief` |
| 闸门 | `propose.py` 首次提案前检查 `work/intake.json`：没答完直接失败并打印「怎么问 / 怎么答 / 怎么定稿」三步；`--no-intake` 显式放行但记 `intake.status = bypassed` 留痕 |
| 留痕 | `proposal.json` 新增 `intake` 块（path / status / bypassed / answers），事后能查「这片子问没问过」 |
| 自检 | 新增第 70 条：7 题固定、没答完必拦、答完留痕、首候选明亮活泼、`--no-intake` 留痕 |

### P1：明亮活泼成为默认推荐（任何题材）

| 项 | 内容 |
|---|---|
| 现象 | 采样器默认约 62% 暗色片（贴合「工程技术片」气质），纪录片 / 宣传 / 动画题材也经常第一眼是冷暗底 |
| 修法 | 新增气质档 tone（bright / light / dark）与 `_PALETTE_SPACE["vivid"]`（浅底带色）；**没点名气质时首个候选固定走明亮活泼**，其余候选保留完整空间（含暗色） |
| 词表 | 「明亮活泼 / 活泼 / 明快 / 鲜艳」→ bright；「明亮 / 浅色 / 纸感 / 干净」→ light；「深色 / 暗色 / 深底」→ dark；`must_have` 的 bright 在复核时接受 light（用户说的是「要亮」，不是精确饱和度） |
| 配色兜底 | `_solve_palette_retry`：浅底带色在 0–20° 红橙带上对比度不可达时，按 7.5° 档横向让开色相重试（最多 12 档），失败才报错；标签改用**实际**色相 |
| 剪影 | 同批候选（n<=3）版式不许撞车：只换母题与配色会让 G13 判「换风格只是换色」（同明暗族 1 对失败 → 版式分叉后 3/3 通过） |

### 验收

自检 **70 条全绿**（原 69 条 + 出片前问诊 1 条），`tools/ci_check.py` **12 项全绿**；
实跑漏斗：不答问诊 → `propose.py` 退 1 并给三步指引；答完 `--finalize` → 提案成功且首候选是「明色」；
`--no-intake` → 提案成功且 `intake.status = bypassed`。
## 1.0.4 — 全项目去历史化：文档与注释只描述当前版本（2026-11-12）

> 依据：一次全项目审查。v1.0.3 之前每个版本都在文档里留了一层"我以前怎么错、现在怎么对"的叙述，
> 累积结果是**读文档的人要自己判断哪句是现状、哪句是考古**——SKILL.md 1317 行里 125 处版本标记，
> 15 篇 references 里 92 处，19 个脚本里 496 处。本版不动任何行为，只做一件事：
> **把「当前怎么工作」和「历史上曾经怎样」切开，前者留下，后者交给这份 CHANGELOG。**

| 项 | 内容 |
|---|---|
| 范围 | SKILL.md / README.md / 15 篇 references / scripts 注释与 docstring / tools |
| 删掉的四类 | ① 标题与正文里的版本标签 ② "以前…现在…／旧版／早期实现"的考古句 ③ 迁移表与"已删除的东西"章节 ④ 过时计数与已删目录引用 |
| 保留的 | 全部阈值、判据、命令、字段名、实测数字、坑与验收口径；代码里的因果解释改成现在时 |
| 删掉的死代码 | `stylekit` 的 `style_ids / get / theme_of / is_legacy / visual_lint_all / lint_all / fingerprint / _digest / _text_of / _pick_from_pool / _as_bool / _persona_to_voice_id / _warn_auto_style_once / blend_theme` 与 `_PERSONA_VOICE`（无调用者；其中 `lint_all` 引用的 `THEMES` 已空，调用即 NameError） |
| 结构性调整 | SKILL.md 的「升级须知」整节删除，原 §14「换机自检」升为 §13；README 去掉"历史快照图片"段落与版本演进口径；ci.yml 的断言计数对齐为 69 |
| 兼容性 | `resolve_script_style` 的 fail-closed 报错、`STYLE_IDS == ()` 契约、三张空表（`STYLES`/`THEMES`/`VISUAL_LANGUAGES`）全部保留——它们是"没有模板"这一契约的执行点，selfcheck 第 57/64 条守着 |

自检 **69 条全绿**，`tools/ci_check.py` **12 项全绿**。

## 1.0.3 — 真实会话复盘：从 46 个视频会话里修掉"用户说得出、门禁查不到"的两类缺陷（2026-11-12）

> 依据：本机 46 个未归档视频会话（2026-11-08 ~ 11-11）逐条回放，统计了 8308 次工具调用、
> 150 条工具错误、18 个多轮会话里用户的每一次"不对"反馈。只改有实测证据的：
> ① 整片发抖（用户原话"明显的抖动感"）② ASR 掉分说不清掉在哪。

### P0：整片抖动（噪声沸腾）—— 现有门禁全绿也挡不住

| 项 | 内容 |
|---|---|
| 现象 | 用户："生成的视频有明显的抖动感，这是为啥？" 而 `flicker_scan` 0 条、VMAF 97+、SSIM 0.999 |
| 根因 | 底图把颗粒烘进静态图层，逐帧用 `EXTENT + NEAREST` 按缓推比例取景；采样网格随 `s` 整像素跳变，颗粒整体错位 1px。实测背景-only 相邻帧差 4~6 灰阶 |
| 为什么漏 | 这是**位移型**瑕疵；单帧闪烁判据比的是前后帧平均亮度（**亮度型**），对它天然不敏感 |
| 修法 | `_plate_zoom`：`s=1.0` 与 `s=1+push` 端点各烘一张 BILINEAR 底版（60 ms 一次性），逐帧 `Image.blend` 插值（4.4 ms/帧）。相邻帧差降到 0~1 灰阶 |
| 为什么不用 BILINEAR/BICUBIC 直采 | 整帧重采样 29 / 64 ms，超 15 ms 单帧预算（实测） |
| 护栏 | `selfcheck` 第 68 条 `t_zoom_stability`：20 帧缓推，相邻帧最大差 <= 2 灰阶。旧实现在这条上 fail |
| 金帧基线 | 画面确实变了（取景改平滑），`tools/golden_frames.py --write` 已重录 |

### P1：ASR 掉分说不清掉在哪（可解释性）

`qaasr` 以前只报"召回 0.813 < 0.85"，agent 拿到这句不知道改哪。现在低于 pass 线时会额外列出
**"剧本里有、成片里没对上"的字符 Top-12（带次数）**，并写进 `--asr-json` 的 `lost_top`。
实测掉分点几乎全是中英混排专名（DeepSeek 4.1 Flash / 3DGS / 实景三维），有了这份清单就能改写法或
在 `film.json` 的 `qa.asr` 按片放宽，而不是盲目调阈值。

### 其它

- `references/frame-qa.md` 新增 §11「取景抖动（噪声沸腾）」：现象 / 根因 / 10 秒探测脚本 / 修法 / 护栏。
- `references/pitfalls.md`：反模式 17 条，补复盘 ④（含"质检要按瑕疵的物理类型分类"的教训）。
- 文档里"EXTENT + NEAREST，1.7~3.5ms"这类过时描述同步改成端点 blend 的实际数字。

## 1.0.2 — 审查修复：把"文档写着支持、实际不生效"的一批缺陷修掉；零拷贝出片；片内/片间双重反重复（2026-11-11）

> 本轮是**全项目审查**（文档 / 脚本 / 可用性 / 成本四个方向并行实测）后的修复版。
> 审查结论很不客气：v1.0.1 把"模板"删了，但**模板时代的硬约束和死路径还留着**——
> 最典型的是"从零到第一部片"这一步在文档里 100% 卡死，而三条公开命令里有两条直接崩。
> 本版不新增"功能好看"，只做四件事：**让用户说的话真的生效 / 让首片真的能跑出来 /
> 让片子之间和片子内部不再大面积重复 / 让删掉的能力明确失败而不是假通过**。

### P0：从零到第一部片（门槛）

| 问题（实测） | 修法 |
|---|---|
| **quickstart 照抄必崩**：SKILL §1 让人 `cp assets/film.json + scenes.py` 当模板，拷贝清单缺 `designkit/previewkit/grammar/propose` → `selfcheck` 41 PASS / 8 FAIL（全部 `No module named designkit`）、`render --stage all` 退出 1 | **零拷贝主路径**：脚本直接跑技能目录里的，`render --stage all` 不再需要工作目录里有脚本或 `scenes.py`（`--scenes` 缺省时依次找 `<剧本目录>/scenes.py` → 技能内置 `assets/scenes.py`）。工程目录里只剩 `film.json` + `work/` + `out/` |
| **带约束的 brief 约一半概率直接失败**：配色候选去重按 24° 分桶，而 must_have「深蓝」把色相窗口压到 52°，n=3 需要 3 个不同桶 → 「深蓝」8/20 成功、「暖纸色+女声」0/20 | 去重改为**色相距离 + 结构差异**分档（<6° 必换；<12° 时要求 ≥3 个维度不同）；失败信息记录真实原因并给出 `--n 2` / 放宽 brief / `--seed` 三条退路。实测 6 种常见 brief × 10 次 = **0 失败** |

### P0：公开命令必崩（"文档支持"变"真的能跑"）

| 问题 | 修法 |
|---|---|
| `render.py --stage style` 100% `KeyError: "style"`（`_print_style` 读 `m["style"]`，而 `design_to_plan` 已删该键；`--stage all` 不调用它，所以自检/CI 全绿发现不了） | 按参数化配乐的真实身份打印（调式/BPM/调性/mood），并顺带打印字幕样式与版式轮换 |
| `render.py --stage cues` 单跑 100% 崩（未挂 `_style` 就把 script 交给 `scenes.cues()`，钩子回落解析设计并 raise） | `st_cues` 调钩子前幂等解析一次 `resolve_style(script, work)` |
| `stylekit.py --list/--show` `NameError: ALL_STYLE_IDS`；`--lint` 空表 `exit 0`（**假通过**）；`style="auto"` 调不存在的 `pick_style` | CLI 三个动作改成"明确说明能力已随模板删除 + exit 2"；`resolve_script_style` 统一 raise 并给两步迁移指引；删掉 8.6 KB 死代码 |
| `qavmaf.py --selftest` rc=1（合成剧本无设计） | selftest 用 `designkit.sample_designs(seed=1)` **现场造设计**（不引入写死主题），11/11 PASS |
| `grammar.py --help` 被当文件名（`FileNotFoundError`） | 加 argparse，`--help` exit 0，原有用法输出逐字不变 |
| `filmcheck.py` 对 `style` 仍读已清空的风格表，报「找不到 stylekit.py」误导 WARN | 改成 inert 键：接受但明确提示"v1.0.1 起不生效，外观来自 work/design.json" |

### 反重复（用户原则 5）：片内 + 片间两道

| 机制 | 说明 |
|---|---|
| **片内版式轮换** `visual.layout_cycle`（新） | 以前 `visual.layout` 是单值 → 全片 8 屏同一骨架。现在按**章节**轮换（同章内稳定、换章才换），`designkit` 默认派生 2–3 种；`storyboard.json` 每段 `layout` 可审计。实测：4 段片子 `center-stack → split-right → left-stack → center-stack` |
| **字幕样式进设计** `visual.subtitle`（新） | 以前字号/位置/背板/圆角是 `filmkit` 的模块常量，**任何两条片子的字幕带一模一样**。现在 `size / y / align / plate_alpha / radius / family / color / max_lines` 全部可写（缺省 = 过去的固定值，老 design.json 逐像素不变） |
| **片间去重台账**（新） | `propose.py --confirm` 把已确认设计记进 `~/.dsh/video-studio/design-ledger.json`；下次提案读台账，与最近交付的设计差距 <2 维时自动换 nonce 重采并**明说**。`--no-ledger` 关闭、`--show-ledger` 查看、`VIDEO_STUDIO_LEDGER` 重定向路径 |
| 修掉"配乐"多样性轴恒失效 | `_AXES` 读已删除的 `audio.music.style` → 配乐维恒 None。改成 `调式/BPM档/情绪` 复合键 |

### 其他"写了不生效"修复

- **`design.audio.*` 现在真的落进渲染**：`music.gain_db / duck_db`、`sfx.enabled / density / gain_db` 以前只被校验、从不被读（实测 `sfx.enabled=false` 仍出 8 条音效）。现在由 `design_to_plan` 产出 `audio_overrides`，`render` 填进 script 的缺省位。优先级：**film.json 显式 > design > 内置默认**。
- **`filmkit.resolve_theme / style_plan` 不再静默回落**：以前 `except Exception` 后返回一份写死的 v0.4 深蓝橙主题 + 120BPM/Dm（模板残留 + 吞错）。现在明确 raise 并给迁移指引，`_FALLBACK_THEME` 整块删除。
- **G11 VMAF 误杀好片**：参考帧渲染路径没传设计字幕参数（主路径传了），同源两帧字幕字号不同 → 实测 VMAF **91.33 fail**；参数打通后 **97.20 pass**。共享实现 `filmkit.subtitle_kwargs(plan)`，两条路径同一份。
- **G9 闪烁误杀文字动画**：新增"块内符号一致度"判据（真闪白整块同向 0.75–1.0；文字逐字入场/母题动画有增有减 0.42）。低于阈值**降级为 warning 并保留全部数值**，不静默放过；G9 门禁改为按 `deep.errors` 判而不是按 flicker 条数（否则降级形同虚设）。实测零拷贝首片 t=5.867s 的标题入场不再 fail。
- **`--list-palettes` 直接 KeyError**（v1.0.1 改成连续空间后 CLI 仍读旧键名）；`--list-palettes` 现在打印"连续空间采样点"，并说明**这不是可选清单**。
- **`filmcheck` 的 style 分支**不再误报 `stylekit.py` 缺失。

### 文档与契约

- `schemas/design.schema.json`：新增 `visual.subtitle`（8 字段）与 `visual.layout_cycle`；`size/fps` 标注"本版仅支持 16:9，与 film.json video 冲突时报错"。
- `schemas/film.schema.json`：删掉 8 个已废弃的 style 枚举值，只留 `type: string` + 弃用说明。
- `skills/video-studio/references/*.md`、`SKILL.md`、`README.md`、`package.json`、`marketplace-entry.json`：清除"模板/内置风格/拷 assets"叙事，改为"零拷贝 + 现场生成"；同步 selfcheck 条数与门禁说明。
- **删除 `docs/` 里的 v0.5/v0.9 快照图**（6 张风格对比图 + `demo-results.json`）：它们是“8 套内置风格”时代的产物，
  与 v1.0.1「不提供任何模板」直接冲突，且已经**不能复现**（那套选型逻辑已删除）。README 不再用海报证明效果，
  改成「命令 + 你机器上的实测输出」；历史图片仍可从 git 历史取出（`git log -- docs/styles`）。
- `assets/film.json` 明确定位为**测试夹具**（删除已废弃的 `style` 字段，注释说明它不是给用户抄的模板）；金帧基线随之重录（像素 3/3 一致）。

### 验收

| 项 | 结果 |
|---|---|
| `selfcheck.py` | **66 PASS / 0 FAIL / 0 SKIP**（v1.0.1 是 60/0/1；新增 61–66 六条护栏：字幕样式、版式轮换、约束采样鲁棒性、已删除 API fail-closed、design.audio 贯通、片间去重台账） |
| `tools/ci_check.py` | **12/12** |
| `tools/silhouette_qa.py`（G13） | 重写为**零模板时代**版本（v2.0.0）：`--designs N` 现场采样设计 → 渲染 → 两两比结构；新增 `--selftest` 3/3 PASS（确定性 / 正控制 / 负控制）。`--designs 4` 实测 6/6 对可区分 |
| `qavmaf.py --selftest` | 11/11 PASS |
| `qa_frames.py --selftest` | 22/22 PASS |
| 零拷贝端到端（空目录只有 film.json） | `propose (2.3s) → confirm (0.1s) → render --stage all` 成功出片；G11 VMAF 97.08 pass、G12 ASR 召回 0.885 pass |
| 同一 brief 连拍两次 | 配色色相 / 母题 / 版式 / 字幕字号 / BPM 全部不同（受配色约束时色相仍落在约束窗口内） |

### 已知边界（如实说）

- **竖屏（9:16）仍然不支持**：安全区与版式按横屏像素写死，`film.json video` 写竖屏会明确报错（不是静默裁切）。
- **片间去重是"软保证"**：台账只比对离散维度（配色/母题/转场/缓动/编号/配乐/声线/情绪/版式/调式），连续量（色相 ±、字号 ±）的细微差别不算；重采 4 轮仍近时只告警不阻断。
- **`--engine web` 仍需自己的页面**：PIL 路线已零拷贝；web 路线的页面逻辑天生在页面脚本里，不会内置。

## 1.0.1 — 清除全部模板：仓库只提供生成视频的技术，不提供任何模板（2026-11-11）

> 定位是用户拍板的：**本仓库提供"生成视频的技术支持"，协助用户用专业的方式生成视频，不提供任何模板**。
> v1.0.0 删了"自动选风格"，但留下了一堆目录表——**有目录就意味着用户的片子只能在目录里挑**，
> 目录外的第 9 种外观永远不存在。那是模板的另一种形式，本版把它们全部删干净。
>
> 对外行为变化只有两条：
> ① 不再有 `presets/`、--preset、任何内置风格/主题/配乐风格表；
> ② **同一个 brief 连拍两次会得到不同视频**（以前逐位相同），要复现请传 `--seed`。
>
> 详细记录见下方「v1.0.1 清除全部模板（详细记录）」一节。

## 1.0.0 — 提案优先（Proposal-First）第一步：设计 DSL + 离线预览 + 提案闸（2026-11-10）

> **这不是一次普通的功能增量，是换地基的第一步。** 用户拍板走 **D3 彻底归零**：
> 删除 8 套内置风格与 legacy 内核，改成"设计 DSL + 采样器"。本版是 P0，
> 只交付"能先出方案、能确认、能拦住未确认的出片"这三件事；删表与参数化配乐在 P2–P3。

### 为什么

v0.9.1 及以前的病根有三条（本轮实测）：

| 病 | 实测证据 |
|---|---|
| 自动选风格把选择权从用户手里拿走了 | 8 个不同题材只命中 5/8 套风格，其中 3 个落进同一套 tech-deep；不写 `style` 时 8/8 全落 legacy（120BPM/Dm 一套） |
| 改了不少东西但用户改不动 | 审计实测出 **11 个静默失效的旋钮**（`voice` 写字符串时 map/jitter 全失效、`theme_overrides.ease/transition/item_stagger/layout` 被遮住、嵌套键被忽略、`sfx.cues[].seed` 必崩、`pan` 对立体声配方无效） |
| 没有"先看后选"的环节 | 四道人工签核全在 mux/qa/accept 收尾，`frames` 之前**零拦截** |

### 新增

| 文件 | 作用 |
|---|---|
| `scripts/designkit.py` | **设计 DSL**：`validate_design`（fail-closed 校验）／`design_to_plan`（转成 scenes 能吃的计划）／`sample_designs`（确定性采样 N 个两两可区分的候选）／`design_distance`（伪多方案门禁） |
| `scripts/previewkit.py` | **离线预览**：`FAKE_VOICE_DUR` 合成时间轴 + `grammar.plan_scenes` + `draw_frame` + 联系表。**不联网、不合成旁白** |
| `scripts/propose.py` | **提案器**：`--brief` 出 N 候选 / `--revise` 重出 / `--diff` 对比 / `--confirm` 冻结 / `--show` 查看 |
| `schemas/design.schema.json` | 设计契约（六块：structure / visual / audio / pacing / id / pitch） |
| `schemas/proposal.schema.json` | 提案契约（候选 + 确认状态 + designHash） |
| `references/proposal.md` | 提案层文档：流程、闸门五档、fail-closed 理由、配色求解、常见误用 |
| `scripts/presetkit.py` | 预设加载器：读 `presets/*.json`、转 design（8 套预设全部可转且过校验） |
| `scripts/musicgen.py` | 参数化配乐编排器：无风格表，和弦进行/动机/鼓型/音色全可传参 |
| `presets/*.json` | 8 套出厂风格下沉为**数据**（全部 `auto:false`，不参与自动选型） |
| `assets/design_fixture.json` | 金帧基准设计（像素回归绑它，不绑内置风格） |
| `assets/voice_loudness.json` | 音色响度补偿表（voicekit 与 designkit 共用，避免两处漂移） |

### 改动

| 文件 | 改了什么 |
|---|---|
| `scripts/render.py` | ① `resolve_style` 增加 **design 优先分支**：`work/design.json` 存在就以它为准；② 新增 `_proposal_gate()` 并在 `frames`/`all` 最前面调用；③ 新增 `--require-proposal`（默认只警告）；④ `_sources()` 增加 `design` 源头 |
| `scripts/stagewatch.py` | `STAGE_IO` 的 `style`/`frames` 增加 `design` 源头；`_src_fp` 支持 design；源头名走 `SRC_LABEL`（不再硬编码两个 kind） |
| `tools/ci_check.py` | `LOCAL_MODULES` 增加 `designkit` / `previewkit` / `propose` |
| `SKILL.md` | 新增 **§0.5 铁律：先提案，再出片**（用户没要求也要先给方案；四步流程；三条硬约束） |

### 设计要点（都来自实测，不是拍脑袋）

- **配色不是随机取色**：纯 HSV 随机取色的 `theme_lint` 通过率只有 **21/60 = 35%**；改成"色相族 + (s,v) 网格求解"后 **60/60 = 100%**。
- **设计空间**：8 配色族 × 8 母题 × 6 转场 × 4 缓动 × 8 编号 × 2 调式 × 7 情绪 = **344,064 种**（不含色相微抖；按当时口径记录，算式实为 172,032，此处保留原文以留痕），对比现状出厂的 8 种。
- **预览成本**：单候选 4 帧 1080p 约 **0.8–1.0 s**（热缓存 0.6 s），3 候选（含并排对比图）约 **2.5 s**，全程离线。
- **fail-closed**：设计缺字段/枚举越界/对比度不达标一律报错，**绝不静默回落默认值**——这是对"11 个静默失效旋钮"的直接反思。
- **候选必须"第一眼就不同"**：光靠"两两至少 2 维不同"不够——实测出现过两个候选都叫「冷薄荷·rays」。
  现在采样器用**互质步长轮转**（配色族 +i、母题 +3i、转场 +5i、情绪 +3i），n≤8 时天然保证多轴不同；
  并排对比图还会给每个候选打中文标签（id + 立意），否则人分不清哪行是哪个。
- **配色族 8 个**（含 2 个亮底：暖纸白 / 墨纸白），亮暗族都会出现在候选里——不是只有深色一种画风。

### 行为变化

| 变化 | 之前 | 现在 | 影响 |
|---|---|---|---|
| `frames`/`all` 前 | 不看提案 | 查提案；未确认默认**警告**（`--require-proposal` 才失败） | 有 `proposal.json` 但没确认时 stdout 多两行提示；退出码默认不变 |
| `work/design.json` 存在时 | 忽略 | **以它为准**解析主题/语言/配乐/声线/节奏 | 想回到旧路径就删掉 `work/design.json` |
| stagewatch | 2 个源头（script/scenes） | 3 个（+design） | 改 design 后 `--stage explain` 会报 `source-changed` |
| ci_check | 12 项三档 | 内容不变，白名单加 3 个本地模块 | — |

### P1 / P2 / P4 / P5（本版一并交付）

| 期 | 交付 | 实测 |
|---|---|---|
| **P1** | `--with-audio` 给每个候选附 **12 秒无旁白样音**；`confirm` 额外绑**剧本指纹**（剧本改了要重新提案） | 单候选样音 0.15–0.17 s；2 候选含静帧+样音 1.46 s；两个候选样音 sha1 不同 |
| **P2** | 新模块 `musicgen.py`：参数化配乐编排器（**没有风格表**；progressions / motif / drums / voices 全部参与事件展开，六种合成音色带各自的音区/衰减/奏法） | 12 s 合成 **0.30 s**、30 s **0.78 s**；**参数相关性全部 < 0.95**（越低越有效）：seed 0.34 / mood 0.33 / voices 0.33 / progressions 0.49 / drums 0.80；同参数跨进程逐采样一致；26 项自检全 PASS |
| **P4** | `voicekit` 删掉 persona 身份表，改裸 edge voice id + **响度补偿数据表** `assets/voice_loudness.json`（9 把音色的实测补偿，跨度 6.0 dB）；`calibrate_voice()` 离线时 `measured=False` 不抛 | 6 把可采样音色**全部有补偿**（改造前采样器产出 7 把、其中 4 把无补偿）；`gain_db` 实测 +3.6 / -2.7 |
| **P5** | 金帧基线改绑**固定 fixture 设计** `assets/design_fixture.json`（不再是"某套内置风格"）；`selfcheck` 55 → **58 条**（新增 56 设计 DSL / 57 预设下沉 / 58 提案闸） | 金帧 `--write` 后 `--check` 3/3 帧一致；selfcheck 58/58；改写的 4 条老断言（24/26/28/46）全部换成新语义 |

> P2 的验收口径写死成「参数相关性 < 0.95」，是因为项目里已经有 9 张风格表被证明是**片间差异的唯一来源**
> （删表后只靠 bpm/key/mood/seed，实测 seed 0.959、mood 1.000 —— 等于参数白写）。
> 现在 5 个参数全部显著低于门槛，`musicgen` 才算真的替代了风格表。
> 已知边界：12 s 默认段落只有 calm/body/drive 三个 tier（没有 climax），所以「只改 climax 的鼓型」
> 在短片里可能听不出差异；长片（30 s+）会覆盖更多 tier。

> **P4 收尾修正**：`presets/*.json` 的 voice 段原本还是 persona 名（`narrator_male` 之类），
> 而 voicekit 在 D3 之后只认 edge voice id —— 已把这 8 份预设全部翻译成 id，
> 并让 `presetkit.preset_to_design` 真正读取预设的 voice map（此前它硬编码了一把嗓子）。
> 连带修掉一处契约不一致：`designkit` 的 voice 正则原本只认 `zh-CN-*`，
> 但响度补偿表里确实有 `zh-TW-HsiaoChenNeural`（soft 女声，-3.0 dB），模式改为 `zh-CN|TW|HK`。
> 实测：8/8 预设都能转出合法 design，且每个候选的 `gain_db` 来自**有实测补偿**的音色。

> **P1 收尾**：`must_have`/`avoid` 的匹配口径固化下来（中文按子串、英文按**整词**，
> 否则 `warm-paper` 会顺带命中「纸卷/paper」、`female` 会命中 `male`；同一句每类只取最长命中，
> 所以「稳稳推进」判 driving 而不是 steady+driving 互斥）。约束先解析成「每类允许的取值」，
> 再让确定性的 sha1 步进在**允许集**上轮转——不靠重采样碰运气（声线池只有 3 个女声时，
> 靠碰全中的概率不可用）。实测：`must_have:['女声','深蓝']` 3 个候选全女声、配色全深蓝、两两 n=9/10/8。
> `_unmatched_constraints` 已补进 `schemas/design.schema.json`（否则采样器吐出的设计自己过不了契约校验）。

> **P2 边界修复（climax 与中低频）**：两处都是"参数/素材写了但听不出"，属于同一类病。
> ① **climax 够不到**：默认段落按时长比例切、tier 按小节网格取，两套网格对不齐时峰值段整个落在
> 小节中心之外（8 s / 96 BPM 中心 1.25/3.75/6.25/8.75，peak 段 4.16–6.08，三个中心全在窗外），
> 于是 12 s/30 s 片永远没有 climax，调用方传 `{"climax": [...]}` 完全无效。
> 修法：默认段落改成**按小节切**（每段至少 1 小节、权重和 = 总小节数），
> bar 能量取小节内 ±0.20 小节窗口的最响值。实测覆盖 21 组（3 bpm × 7 时长）从 0/21 到 **18/21**；
> 剩余 3 组是**两小节片**（约 5–7 s），没有空间放收尾段，peak 落在末小节属有意设计。
> ② **低中频挖空**：实测 20–120 Hz 占 50%、120–250 Hz 只有 **2.5%**、500–2000 Hz 占 18%——
> 听感偏"低频轰、中频薄"。根因是 pad 全在 250 Hz 以上、bass 96% 在 120 Hz 以下，中间没人。
> 修法：pad 叠一层**根音降八度的中低音层**（MIDI 40–57，基频恰在 120–250 Hz），
> 并重配总线（pad_hi 1.45 / bass 0.50 / kick 0.62）。
> 实测 12 s/30 s × 3 个 bpm 的 120–250 Hz 占比从 2.5–3% 升到 **14–27%**，20–120 Hz 从 50% 降到 **35–38%**。
> 26 项 `musicgen --selftest` 全 PASS，参数相关性仍然全部 < 0.95（seed 0.27 / mood 0.37 /
> key 0.33 / scale 0.38 / voices 0.37 / drums 0.85）。

### 真实题材试跑（用一份 1.2 MB 分析报告做成片）挖出的 5 个 bug

> 这一节不是新功能，是**拿真实材料跑一遍整链**的结果。动机很直白：前六期所有验证都用
> 仓库自带的模板片（4 段、30 s、8 套内置风格），它绕过了所有与"真实剧本"有关的路径。
> 换成一份 6 段、58 s、`stats[]`/`series[]`/`sides{}` 全用上的剧本后，一路挖出 5 个 bug，
> 全部是"单线程跑一遍看不见"的那类。

| # | bug | 症状 | 根因 | 修法 |
|---|---|---|---|---|
| 1 | **并行渲染出另一部片** | `--jobs 4` 的成片是科技深蓝，`--jobs 1`/QA 参考帧是设计本身的近黑金；MAE 0.059、**VMAF 1.49** | `_render_chunk_worker` 把 snapshot 的 `_style` 弹掉后重解析，但 `resolve_style(script)` **没传 work**，读不到 `design.json`，只能走 stylekit 的 auto 分支 | 调用时把 work 传进子进程；`resolve_style(script, work)` |
| 2 | **主题元组被 JSON 变成 list** | 子进程 `TypeError: unhashable type: 'list'`（`_soft_dot` 的缓存键） | v0.6 只给 `scenes._bg` 做了冻结兜底，`_soft_dot`/`_plate` 等其它缓存点没覆盖 | 在**入口** `_scene_theme` 统一把 12 个颜色键冻结成元组（缓存点会越加越多，入口只有一个） |
| 3 | **数字卡只画第一个数** | `stats[]` 的第 2、3 项在画面上只剩"工具调用""Token 重放"两行字，且两行重叠 | 绘制器只画 `stats[0]` 的数值，其余项**只画 label 不画 value**；且行距 30px < 字号（约 28px） | 次要统计改画"数值 + 单位 + 标签"，行距按字号 ×1.75 |
| 4 | **封面角标压标题** | `00 · 开场` 直接盖在标题中间 | hero 的 kicker 用布局表的固定 `kicker_y=250`，而标题 `title_y=300`、字号 96px —— 50px 间距装不下 96px 字形 | kicker 位置按标题字号算（`y - size*1.05 - ksize*0.35`），换字体/字号档不再压 |
| 5 | **预览会骗人** | 剧本写了 `type=chart`，预览里画成要点列表（一根条形都没有），但成片里是正常的 | 预览用假旁白时长 2.0 s 排轴 -> 段长 3.4 s < chart 的 4.5 s 门槛 -> grammar 把 chart 降级成 list | 假时长提到 3.2 s（段长约 4.6 s）；**降级信息写进返回值与提案**，人读输出也打印 `[降级]` |

> 第 1、5 条值得单独记住：
> **① 并行度会改变输出**是最隐蔽的一类 bug——任何单线程验证都发现不了，只有"两条路径产出的帧"逐像素比才会暴露。
> **② 预览静默改构图**比预览粗糙严重得多：用户以为"数据条没做出来"，实际是预览在骗他。
> 所以预览现在**自曝降级**，宁可多说一句，也不让人误判。

> 顺带修的契约不一致：`render._theme_for` / `st_layout` / `filmkit.resolve_theme` 都无条件
> `THEMES[plan["theme_id"]]`，而设计路径的 `theme_id`（如 `a-44957fb5`）不在内置表里 -> KeyError；
> 三者统一改成"**先看 plan['theme']**，老计划才回查内置表"。
> `qavmaf._style_plan` 同样加了 design 优先（它原本在独立进程里解析不到 design，会拿 tech-deep 当参考帧）。

| 6 | **QA 单独跑与内联跑结论不同** | `--stage qa` 单独跑 VMAF 1.07，`--stage all` 内联跑 97.15；同一份成片 | `st_qa` 里 `_theme_for(script)` **没传 work**，读不到 `design.json`，回落到 stylekit auto（tech-deep）并把错误的 `_style` **写进 script**；随后 qavmaf 见 `_style` 已存在就直接用，design 优先级失效 | `_theme_for(script, work)`；`qavmaf._prepare_script` 改成 **design 优先于缓存的 `_style`** |
| 7 | **暗色主题被判成整片黑屏** | 门禁报「首尾之外检测到 4 段长黑帧」，实测真实亮度全程 0.05–0.07、一段真黑屏都没有 | `ffmpeg blackdetect` 的 `pix_th` 是 0.10（默认），而近黑金主题底色亮度只有 0.031 —— 全片 98% 像素都在"黑"的阈值下 | `detect_black` 加 `pix_th` 形参，`qa_report` 按主题底色算（`bg 亮度 × 0.45`，夹在 0.012–0.10） |

> 第 6、7 条是同一类：**判据本身跟着"当前主题/当前路径"漂移**，而不是画面变了。
> 这类问题的危害在于它看起来像"片坏了"，实际是尺子坏了——所以修法都是"让尺子跟着对象走"。

### 真实题材跑片的产物（可复现）

> 材料：一份 1.2 MB / 488 段 / 43 张表的 DSH 全景分析报告（本机 1093 会话的实证观察）。
> 剧本：6 段 58 s，`hero / stat / list / compare / chart / outro` 六种构图全用上。
> 选型：`--brief` 采样出 3 个候选（近黑金·电影遮幅 / 科技深蓝·极简留白 / 暖砂金·放射线），
> 底色族两两不同；人工选 A（近黑金 + 88BPM 小调 reflective，贴合"复盘"语气）。

| 结果项 | 实测 |
|---|---|
| 成片 | 1920×1080 / 30fps / h264+aac / **57.93 s** / 37.3 MB / 5.15 Mbps |
| 响度 | **−16.0 LUFS** / 真峰 −1.5 dBTP |
| 全片 VMAF | **97.15**（SSIM 0.9937，1738 帧，参考帧=场景函数实时重渲） |
| 词级时间戳 | 6 句 / 124 词，末词偏差最大 0.09 s |
| ASR 回读 | 字符召回 0.836（缺句 0），l02 单独 0.57 会记 warning |
| 门禁 | pass 10 · fail 0 · skipped 1（signoff 未签核，属预期） |

> ASR 那条 warning 值得留一句：l02 的原文是"六十天，一千零九十三个会话，十一万七千步，三十三万八千次工具调用，

> 二十二点六亿 Token"——密集中文数字连读，small 模型转成"117000部""338000次"。
> 这不是旁白错了，是**读数类文案对 ASR 天然不友好**；要压召回率就把数字改成阿拉伯数字朗读。

### 修 CI 红：G13 剪影判据看不见 letterbox（v0.9.0 遗留，Linux 必红）

> CI 在 `skill selfcheck (Linux)` 上报 `FAIL 55 剪影可区分 -> 1/28 对失败（cinema×epic）`。
> 查历史发现 **v0.9.1 的 CI 就已经红了**，同一个失败、同一对风格——不是 v1.0.0 引入的回归，
> 是一直没人看 CI 而已（v0.8.1 是最后一个绿的版本）。

**根因不是字体，是判据有盲区。**

前五项指标（F/Cx/Cy/B/S）全部按"前景像素"计算，而前景档的定义是 `|gray - 四角背景| >= 60`。
`letterbox`（cinema 的母题）是**上下两条纯黑边**：gray=0，而近黑金底色 gray≈9，差 9 < 60 ——
黑边被算成背景，cinema 最标志性的结构在判据里**根本不存在**。于是 cinema×epic 只剩文字排版在撑：

| 字体 | ΔCy | 结果 |
|---|---|---|
| Windows 微软雅黑 | 10.8（阈值 8.0） | 过（侥幸） |
| Linux Noto CJK | **1.47** | 失败 |

> 也就是说，这个门禁在 Windows 上一直是"靠字体侥幸通过"。本机 28/28 从来不代表 Linux 也过。

**修法：加第 6 项指标 P = 垂直 9 带明暗剖面的最大偏差。**

- 按整行取平均灰度，减自身中位数（抗整体亮度/主题差），再逐带求两套风格的最大差；
- 为什么它抗字体：字形一变，逐像素全变，**而行均值几乎不动**——实测 P 在 msyh 与 Noto 下
  数值完全相同（7.99 vs 7.99）；
- 阈值 6.0：cinema×epic 实测 7.99，留 25% 余量。

**验证**（两种字体各跑一遍全部 28 对）：

| 字体 | 结果 | cinema×epic 靠哪项过 |
|---|---|---|
| 微软雅黑 | 28/28 通过 | P（list/stat）+ Cy/P（hero） |
| Noto CJK | 28/28 通过 | **P**（不再依赖 Cy） |

`selfcheck` 58/58、`ci_check` 12/12 保持通过。

### v1.0.1 清除全部模板（详细记录）

> 用户的定位很明确：**这个仓库提供"生成视频的技术支持"，协助用户用更专业的方式生成视频，
> 不提供任何模板**。v1.0.0 虽然删了"自动选风格"，但留下了一大堆目录表——它们是模板的另一种形式：
> 有目录就意味着用户的片子只能在目录里挑，目录外的第 9 种外观永远不存在。

**删掉的东西（全部是"目录/清单"，不是技术）**

| 删除项 | 位置 | 为什么它算模板 |
|---|---|---|
| `presets/*.json` + `presetkit.py` + `--preset` | 8 个预设定档 | 一份现成外观存成文件，最典型的模板 |
| `THEMES`（8 套命名主题） | `stylekit.py` | 用户只能在"科技深蓝/近黑金/冷薄荷…"里选 |
| `STYLES`（风格包 + `pick_style` 自动选型） | `stylekit.py` | 一个 id = 主题+配乐+旁白+节奏的整套模板 |
| `VISUAL_LANGUAGES`（8 套命名结构签名） | `stylekit.py` | 换风格只能在这 8 组母题/转场里挑 |
| `PALETTE_FAMILIES`（8 个命名配色族） | `designkit.py` | 配色的取值被限制成 8 个离散点 |
| `_MUSIC_BY_MOOD`（情绪→曲风映射） | `designkit.py` | 把"配乐模板"伪装成参数 |
| `audio.music.style` 字段 | design DSL | 强制每份设计指向一个内置曲风 |
| `MUSIC_STYLES`（9 套配乐风格表） | `scorekit.py` | 配乐的 9 张硬编码表 |

**换成了什么（技术原语，不是模板）**

| 原语 | 作用 |
|---|---|
| `hsv_to_rgb` / `rgb_to_hsv` | 让配色可以是**连续空间**里的任意一点 |
| `_palette_from_hue(h,s,v,dark)` | 从色相/饱和/明度直接算出三段底色 |
| `_solve_role` / `contrast` / `LINT_LIMITS` | 语义色由对比度网格求解，每套都必须过 `theme_lint` |
| `visual_lint_language(vl)` | 对**任意**语言字典体检（不再是"某个 style id 的体检"） |
| `musicgen.render(bpm/key/scale/mood/seed/progressions/motif/drums/voices)` | 配乐按参数现场编排 |
| `LAYOUTS` / `VISUAL_MOTIFS` / `VISUAL_TRANSITIONS` / `NUMBER_STYLES` | **能画什么**（绘制原语的名单），不是"长什么样" |

> 这条区分很重要：`motif.kind ∈ {brackets, hairlines, …}` 是"有哪几种装饰画法"，
> 属于技术能力；而"cinema 这套风格用 letterbox + 3.0 字距"才是模板。

**"每条视频都不一样"现在是默认行为（这是最关键的一条）**

> 早先 `sample_designs` 完全由 `sha1(brief + index + seed + attempt)` 派生，默认 `seed=None`，
> 于是**同一个 brief 跑两次产出逐位相同的视频**——等于把模板藏进了哈希里，
> 用户要新片子只能改 brief 措辞。实测两次独立进程指纹完全相同（`31f64edd34e502f9` / `52d385953835379e`）。

现在的语义：

| 调用方式 | 行为 |
|---|---|
| `sample_designs(brief, n)` | **每次新 nonce**，同一 brief 也得到不同设计（满足"每条都不一样"） |
| `sample_designs(brief, n, seed=42)` | 固定 nonce，逐字节可复现（调试/回归/文档示例） |

实测（同一 brief 连拍两次，各 2 个候选）：

| | 配色底色 | 母题 | 转场 | 音乐 |
|---|---|---|---|---|
| 第 1 次 | (239,240,229) / (227,217,235) | rays / minimal | cut / wipe | hopeful 91 / hopeful 89 |
| 第 2 次 | (240,249,217) / (200,180,233) | rays / brackets | iris / paper | reflective 82 / uplifting 120 |

> 两组设计的"身份"（底色+母题+转场+音乐参数）完全不相交。

**顺带修掉的集成缺陷**

1. **成片配乐换成 musicgen（与样音同引擎）**：v1.0.0 里 `previewkit` 用 musicgen 出 12 秒样音、
   `render.st_score` 用 scorekit 出成片音乐，实测同设计下两者相关系数 **-0.0057**（两首不同的曲子）。
   用户看样音选方案、成片音乐完全不同，等于"确认"在音频上失效。现在两边同一个引擎、同一组参数。
2. **`music_plan` 看不见设计里的音乐参数**：设计路径的音乐在 `script["_style"]["music"]`，
   而 `music_plan` 只看 `script["music"]`（film.json 顶层通常没有），于是**判定为"本片无配乐"**。
   实测设计里 bpm=122/mood=driving，整段配乐没出。现在两边合并，显式字段优先。
3. **`resolve_style` 没有第三优先级了**：以前会回落到"按关键词自动选风格"，那是模板库核心；
   删掉后必须明确报错并给 propose.py 两步迁移指引（不静默回落）。
4. **`--jobs >1` 子进程按 design.json 重解设计**：worker 早先重解时没传 work，读不到 design.json，
   会画出另一套主题（实测并行成片 VMAF 1.49 vs 单线程 97.15）。
5. **`selfcheck` 遇 SystemExit 会静默中止**：被调代码用 SystemExit 报用法错误时，
   自检直接退出、后面的用例一条都不跑，输出留在半截。现在记 FAIL 并继续。

**验收**

| 项 | 实测 |
|---|---|
| `selfcheck` | **57 PASS / 0 FAIL / 1 SKIP**（SKIP 为可选模块缺失，属预期） |
| `ci_check` | **12 / 12 PASS** |
| 零模板守门（第 57 条） | 仓库里不许有 `presets/` 与 `presetkit.py`；同 brief 两次必须不同；给 seed 必须可复现 |
| 连续配色（第 25 条） | 12 套现场配色全部过 `theme_lint`，底色谱相覆盖 >= 180° |
| 视觉语言（第 53 条） | 12 个设计的结构签名两两不同，>= 6 种母题 |
| 端到端 | 提案 -> 确认 -> `--stage score`：引擎=`musicgen`，`music.wav` 2.00s 峰值 0.501 |

### 审查修复：用户说的话必须真的生效（v1.0.1 收尾）

> 这一节是 v1.0.1 提交后的**全面自查**产出。不是锦上添花——发现的都是"功能号称支持、实际没生效"，
> 正是本项目反复要根除的那类问题。

| # | 缺陷 | 症状 | 根因 |
|---|---|---|---|
| 1 | **brief 里的要求被静默吃掉** | `--brief "深蓝配色的科技解说"` 采出 h087 / h316（橙 / 紫） | `propose._brief_of` 把整句塞进 `topic`，`must_have`/`avoid` 恒为空数组。designkit 明明有 32 词的关键词表和按色相窗口取色的能力，**没人喂给它** |
| 2 | **配色约束在连续空间里失效** | 修完 ①之后仍报"重采样 50 次仍不满足" | 约束解析还在按 8 个族名做**枚举过滤**，而配色已改成连续色相 —— 枚举过滤会把可选范围清空 |
| 3 | **逐 stage 单独跑必挂** | `--stage frames --work work` 报"找不到设计"；`--stage sfx` 直接 NameError | `resolve_style` 有 5 处调用没传 `work`；`_sfx_seed_context` 函数里压根没有 `work` 这个名字。`--stage all` 时前面的 stage 已把 `_style` 塞好，**缓存把问题整个盖住** |
| 4 | **自动选风格死代码残留** | 调用即崩 | `stylekit` 里还留着 `score_styles`/`pick_style`/`_kind_profile`，它们引用已删除的 `STYLES`/`THEMES`（`THEMES[STYLES[sid]["theme"]]` -> KeyError） |
| 5 | **自检里有一条假断言** | 永久通过、什么也不验 | 第 25 条断言 `len(PALETTE_FAMILIES) == len(_LEGACY_FAMILY_ANCHOR)`，而那两个名字是**同一个对象** |
| 6 | **自检第 43 条查错了地方** | 重构后误报 | 它靠 grep `render.py` 源码里有没有 `ST.theme_lint(plan.get("theme")` 来判断体检是否生效。体检逻辑搬进 `designkit` 后断言就失效了 —— 查"哪个文件里写了这行"本来就不是好断言 |

> 修法（按重要性）：
>
> - **①③** 是最严重的两条：① 让用户的输入形同虚设；③ 让"分阶段跑"这条正常工作流随时崩。
> - ① 现在按标点切句、逐句识别关键词，含否定词的片段归 `avoid`（"不要放射线"），其余归 `must_have`；
>   一句都没认出来的原样保留，顶层会提示"这条没生效"，**绝不静默丢弃**。
> - ② 配色约束改为**色相窗口**："深蓝"= 采 `h∈210°±26°` 且暗色底，窗口内仍是连续量；
>   `avoid` 按色相距离排除（含环形处理：350° 与 10° 只差 20°）。
> - ③ 全部 `resolve_style` 调用补上 `work`；新增**第 59 条自检**用 AST 静态检查一遍
>   （遍历 `render.py` 的每个函数，凡是调 `resolve_style` 就必须带得上 `work`），
>   这类"只在单跑某 stage 才发作"的 bug 以后进不来。
> - ④ 三个死函数整体删除（不是留着报错——留下"看起来还能调用"的入口，下一个人会以为它是活的）。
> - ⑤⑥ 换成**真的会失败**的断言：⑤ 改成验"12 套配色色相两两不同"（证明配色是连续的、不是清单）；
>   ⑥ 改成把一份低对比度设计喂给 `design_to_plan`、必须抛异常（验行为而不是验源码文本）。

**实测（修复后）**：

| 输入 | 结果 |
|---|---|
| `--brief "深蓝配色的科技解说"` | 候选 h220 / h228，底色 `[8,11,17]`（深蓝） |
| `--revise "换成深蓝，不要放射线"` | 候选 h199 / h217，均在 210°±26° 内 |
| `must_have: ["暖纸"]` | 浅色 28° / 39°，底色 `[239,230,222]` |
| `avoid: ["薄荷"]` × 4 次 | 全部避开 168°±26° |

**验收**：`selfcheck` **59 PASS / 0 FAIL / 1 SKIP**（55 → 59，新增 59 逐 stage / 60 brief 约束；
实际条数 60，减掉 SKIP 那条即为 59）；`ci_check` 12/12；金帧 3/3；`scorekit --selftest` 19/19；
零模板端到端出片门禁 `pass 12 / fail 0`、VMAF 97.08。

### P3 拆地基（本版一并交付）

| 动作 | 结果 |
|---|---|
| 8 套风格下沉 | `skills/video-studio/presets/*.json`（8 个文件，往返无损导出，全部 `auto:false`） |
| 新增 `presetkit.py` | 读预设、转 design（`preset_to_design`），**8/8 套预设都能过 `validate_design`** |
| `propose.py --preset` | 以预设为起点出候选：配色保持预设精确色值，只扰动母题/转场/版式/编号 |
| legacy 路径删除 | 不写 `style` 或写 `style:"legacy"` → **报错 + 两步迁移指引**（不再静默落老外观） |
| `pick_style` 自动选型停用 | 仍工作但打 deprecation 警告（保留是为了不让 100+ 个调用点同时崩） |
| `scenes.draw_frame` | 删掉不可达的 legacy 分支 |

> 实测：`selfcheck 55/55 PASS`、`ci_check 12/12 PASS`（改写 4 条断言以匹配新语义：24 / 26 / 28 / 46）。

### 未完成（P1/P2/P4/P5，见 `.team/proposal-v1.0-proposal-first.md` §十）

| 期 | 内容 | 状态 |
|---|---|---|
| P0 | 提案契约 + 离线预览 + `--stage propose` | **本版** |
| P1 | 提案闸增强（签核绑定、stagewatch 结构化、报告/账本行） | 待做 |
| P2 | 参数化配乐编排器（替代 9 套 `MUSIC_STYLES`） | 待做 |
| P3 | **拆除 legacy 内核 + 停用 `pick_style` + 删 8 套表** | 待做 |
| P4 | 声线自校准（补回 6.0 dB 响度补偿跨度）+ `presets/` 下沉 | 待做 |
| P5 | 重建验收口径（金帧绑 fixture design、自检 53/55 改口径、文档演示图） | 待做 |

> 升级提示：本版**不删任何东西**，已有项目不写 `design.json` 时行为与 v0.9.1 一致。
> "删表"发生在 P3，届时会另发版本并在本文件写明迁移动作。
## 0.9.1 — 把装饰母题烘焙进底版：消掉 5.6 ms/帧的固定开销（2026-11-10）

> 0.9.0 落地后量了一笔账：单帧预算 25 ms，而"逐帧把全屏 RGBA 母题 paste 到画面上"
> 实测是 **5.6 ms/帧**（Pillow 13 / 1080p），是预算里最大的一笔固定开销——
> 比 list/hero 的绘制本体（约 3 ms）还贵。
>
> 0.9.0 的注释写的是"paste 只要 0.3 ms"，这是估算不是实测；这次用
> `draw_frame` 分段计时才发现差了近 20 倍。**估算当实测写进文档，就是下一个坑。**

### 改了什么

| 项 | 0.9.0 | 0.9.1 |
|---|---|---|
| 装饰母题的合成方式 | 母题单独烘焙成 RGBA 图层，**逐帧 `img.paste(lay, (0,0), lay)`** | 母题直接烘焙进**背景底版**（`_plate`），逐帧只 `copy` + `EXTENT`，不再单独 paste |
| 单帧固定开销 | 约 5.6 ms（paste） | 约 **1.3–2.0 ms**（底版 copy） |
| 装饰与镜头缓推 | 背景推、装饰不动（cinema / epic 的强 push 下会穿帮：框线留在原地，背景在动） | 装饰跟着底版一起推，两者同一张图，**不再穿帮** |

实现位置：`assets/scenes.py` 的 `_motif_key` / `_motif_layer` / `_plate`（母题图层与
合成底版共用同一把缓存键，改主题色时一起失效，否则会拿到"新图层 + 旧底版"的错配画面）。

### 实测数据（本机 Windows 11 / Python 3.12 / ffmpeg 9.0.2；换机请重测）

| 项 | 实测 |
|---|---|
| 模板片 frames 阶段 | **54–61 fps（约 16.7 s / 870 帧 ≈ 19 ms/帧）**；v0.8.1 约 75 fps（约 13 ms/帧）；0.9.0 未优化时 41–50 fps |
| `draw_frame` 本体（1080p） | `list` **3.1 ms** / `hero` **3.0 ms**（优化前 7.4 / 7.3 ms） |
| 最贵组合（10 类场景 + 字幕 + `tobytes`） | `epic·outro` **15.1 ms**，仍在 25 ms/帧预算内 |
| 金帧基线 | 再次重录（3 帧）；最终以仓库里的 `assets/golden_frames.json` 为准 |

### 结论口径（写文档时别写反）

**仍在预算内（约 19 ms/帧 vs 25 ms），但比 v0.8.1 的约 13 ms/帧慢**。
慢的原因是 10 类构图各自多了装饰与几何——这是功能换来的，不是回退；
0.9.1 只是把其中那笔 5.6 ms 的固定开销收掉了。

### 行为变化

| 变化 | 0.9.0 | 0.9.1 | 影响 |
|---|---|---|---|
| frames 速度 | 约 41–50 fps | **约 54–61 fps** | 更接近 v0.8.1，但仍慢于它 |
| 强 push 风格（cinema / epic） | 装饰层不随镜头推，边框与背景分离 | 装饰与背景一起推 | 观感更整；这两个风格的静帧像素与 0.9.0 不同 |
| 金帧基线 | v0.9.0 的 3 帧 | **重录** | 自己复刻过基线快照的要再 `--write` 一次 |

## 0.9.0 — 场景语法 + 视觉语言包：换风格不再只是换色（2026-11-10）

> 本轮解决的是 v0.5 没有解决的那一半问题。v0.5 的风格包让"画风/配乐/旁白一起变"，
> 但它只覆盖**皮肤**：配色、字体、纹理、颗粒、字距、缓动、HUD、3 种版式几何。
> 画面骨架（剪影）没变——用户的原话是"每个视频都差不多，只是主题和颜色不同"。
>
> 根因在代码里摆着：`assets/scenes.py` 当时只有 3 个绘制器（hook / body / outro），
> quote / emphasis / calm 三种 kind 全部回落到 body；三个绘制器共用同一套"背景板 → 眉标 →
> 大字 → 副标 → 强调线 → HUD"骨架，8 套风格换完只剩配色不同。
> 用剪影判据量改造前的 HEAD 快照：8 套风格两两 28 对里 **4 对完全不达标**（同明暗族 12 对里
> 只过 8 对）——换风格真的只是换色，这不是审美口水。
>
> v0.9 的做法不是"再加几套风格"，而是把"内容 → 构图"独立成一层，
> 再给每套风格补**结构签名**。三层正交：场景语法（选构图）→ 视觉语言包（怎么画）→
> 片内编排（同一部片里不复制粘贴）。

### 一、改了什么：三层正交

| 层 | 新增/改动 | 落点 |
|---|---|---|
| **① 场景语法** | 新模块 `scripts/grammar.py`（纯标准库，可单测、可被 `scenes.py` 反向 import）。按内容给 **10 类构图**打分选型：`hero` / `statement` / `list` / `stat` / `compare` / `process` / `quote` / `chapter` / `chart` / `outro`。规则：字段存在性 > 关键词 > 结构位置；段长门（每类有最短时长）；连续同类型 ≤2 段；平手按固定顺序取位 | `grammar.SCENE_TYPES`（grammar.py:30）、`MIN_DUR`（:49）、`DOWNGRADE`（:63）、`plan_scenes` → `work/storyboard.json` |
| **② 视觉语言包** | `stylekit.VISUAL_LANGUAGES`：8 套风格 + legacy，每套在主题色之上补**五组结构签名**——`motion`（缓动/入场区间/镜头 push/呼吸频率）、`motif`（装饰母题：brackets / hairlines / handdrawn / slabs / minimal / letterbox / signal / rays）、`transition`（段界转场：dip / wash / paper / wipe / cut / iris）、`typography`（字距/行高/对齐/编号写法/字号比）、`bias`（整体重心偏移 px）。装饰母题**预烘焙**成一张全屏 RGBA 图层，逐帧 paste。当时注释写的是"paste 约 0.3 ms"——**这是估算不是实测**，0.9.1 实测为 5.6 ms/帧，随即改成烘焙进底版（见 0.9.1 段） | `stylekit.py:568`（`VISUAL_LANGUAGES`）、`:681`（`visual_lint`）、`scenes.py:888`（`_motif_layer`）、`scenes.py:1020`（`_plate`，v0.9.1）、`:1068`（`_apply_veil`） |
| **③ 片内编排** | 版式变体（每类型 3 个、相邻段强制不同）、装饰密度 3 档（0.55 / 0.75 / 1.0，每 3 段回落）、相位偏移（防同频"复印"）。全部由 sha1 派生，**不读 random / time / hash()** | `grammar.variant_of / decor_of / phase_of`，写进 timeline 的 `scene_variant / scene_decor / scene_phase` |

配套改动：

- **`assets/scenes.py` 第三节重写**：3 个老绘制器 → **10 类构图绘制器**（`_DRAWERS`，
  scenes.py:1979），每类独立的视觉重心、留白与持续动效；新增段内 veil 转场
  （`_apply_veil`，只在段首 ≤0.45 s 内生效——相邻两段可能是完全不同的构图，整屏瞬切会
  精确触发闪烁门禁）。
- **film.json 新增 7 个行级可选字段**：`type` / `quote` / `by` / `stats[]` / `series[]` /
  `steps[]` / `sides{}`。全部可选；不写就从 `text` / `items` 推导（`grammar.derive_*`）。
  `type` 与 `kind` **正交**：kind 管声线与配乐能量，type 只管构图。**没有新增 kind 值**
  （会撞 voicekit 的语气 id 与 filmcheck 的 `KINDS`）。
- **`--stage layout` 打印分镜**：每段一行"id / kind → type / 变体 / 密度 / 为什么"，
  同时落 `work/storyboard.json`（审计产物：能看到每段为什么选这个构图
  → render.py:553）。
- **`--stage style` 打印视觉语言**：母题 / 转场 / 字距 / 编号写法 / 重心偏移各一行，
  `visual_lint` 在同一个 stage 就拦坏配置（render.py:322）。
- **新工具 `tools/silhouette_qa.py`**：跨风格剪影可区分门禁 **G13**（见下"门禁与兼容"）。

### 二、门禁与兼容

| 项 | 内容 |
|---|---|
| **legacy 逐字节不变** | 不写 `style` 字段 = 走 v0.4 三个老绘制器（`_LEGACY_DRAWERS`，scenes.py:232），timeline 不注入场景字段、不写 storyboard。selfcheck 第 26 条查 legacy 的配乐/旁白/节奏参数；**逐字节**另有实测：用 `git show HEAD` 取 v0.8.1 的 scenes/stylekit/filmkit，与当前树对同一份 legacy 剧本（4 句：hook/body/quote/outro，且故意塞入 `scene_type` 等新字段）各渲 4 帧比 sha256，**4/4 完全一致**（证据 `.team/legacy_byte_compare.json`，可复跑 `.team/legacy_evidence.py`）。注意金帧基线**不覆盖**这条——它渲的是 `style: auto` 的模板片，不走 legacy 路径 |
| **新判据 G13（剪影可区分）** | 同一份合成剧本只换 style，每个场景类型渲 3 帧（t=0.05/0.5/0.9×dur）→ 灰度 → 降采样 480×270 → 以四角亮度中位数为基准三值化 → 量五项：前景占比 F / 前景质心 (Cx,Cy) / 四边覆盖率 B / 左右对称度 S。两两五项里**至少一项达标**即算可区分（ΔF≥6pp、|ΔCx|≥8pp、|ΔCy|≥8pp、ΔB≥14pp、ΔS≥0.20），且同一指标必须在 3 帧上全部达标。判据写死在 `tools/silhouette_qa.py:125` |
| **G13 挂在哪** | 可选离线工具 + `selfcheck` 第 55 条（缺工具则 skip，不阻塞 CI）；**不进 `--stage qa` 的账本**——它渲的是合成剧本，不是成片。口径见 `references/scene-grammar.md` 与 `references/style-packs.md` |
| **`visual_lint`** | 母题名 / 转场名 / 转场时长（0–0.60 s）/ 编号写法 / 字号比（1.0–3.6）/ 字距（0–8 px）/ 行高（1.15–1.55）/ 母题密度 / 入场区间 / push（0–0.16）越界，`--stage style` 直接 `SystemExit`，不等到渲完 300 帧 |
| **ci_check** | `LOCAL_MODULES` 加 `grammar`（第 5 项依赖白名单）；`package.json` 的 `files` 加 `tools/silhouette_qa.py`（第 6 项打包卫生）。仍是 12 项 |
| **schema / filmcheck** | `lines[].type` 枚举 + 四个嵌套结构（stats / series / steps / sides）写进 `schemas/film.schema.json` 与 `filmcheck.py`。`type` 写错会被 filmcheck 报 **ERROR**；嵌套键拼错报 WARN（"是不是想写 X"） |
| **金帧基线** | 已重录（3 帧，人工看过帧再 `--write`，不是盲写）。`assets/golden_frames.json` 的 `env_fp` 与三个 sha256 同时更新 |
| **selfcheck** | 51 → **55** 条：52 场景语法（10 类分流/确定性/段长门/显式 type）、53 视觉语言包（8 套签名齐全且无重复）、54 场景类型单真值（4 处集合相等）、55 剪影可区分（G13） |

### 三、行为变化（升级前先看这几条）

| 变化 | v0.8.1 | v0.9.0 | 影响 |
|---|---|---|---|
| 画面骨架 | 8 套风格共用 3 个绘制器，换风格只换色 | 全新构图 + 结构签名；同一段内容可画成 10 类构图 | **升级后必须重看静帧**：`--stage stills` 的图会明显不同，这是本次的目的 |
| `work/golden_frames.json` 基线 | 3 帧 sha256（v0.8 值） | 已重录为 v0.9 值 | 自己复刻过金帧基线的项目要 `--write` 重录一次 |
| `lines[].type` 写错 | 字段不存在，filmcheck 报未知键 WARN | **ERROR**（枚举校验） | 以前"写了不生效"的脚本会当场失败——这是契约兑现 |
| 场景数据超容量 | 静默截断，无提示 | filmcheck 报 **`scene_capacity` WARN**：`stats` >3 / `series` >6 / `steps` >5 / `sides` 每侧 >3（绘制器只画前几条） | 有 WARN 不阻断，但那些条目**不会出现在画面上**，该拆段就拆段 |
| `--stage style` 输出 | 风格 / 主题 / 配乐 / 旁白 / 节奏 | 多一行"视觉语言: 母题=… 转场=… 字距=… 编号=… 重心=(+x,+y)" | grep 旧输出的脚本不受影响（只多不少） |
| `--stage layout` 输出 | 时间轴统计 | 多"分镜: N 段 / 类型×次数"与每段选型理由 | 同上 |
| 渲染速度 | 模板片 frames 约 75 fps（约 13 ms/帧） | **约 41–50 fps（约 20–24 ms/帧）**；0.9.1 优化后回到 **54–61 fps（约 19 ms/帧）** | 单帧预算 25 ms。如实说：**比 v0.8.1 慢**，慢在 10 类构图各自多了装饰与几何；换机必须重测 |
| `selfcheck` 条数 | 51 | **55** | `grep 'PASS 51'` 的脚本要改 |
| `ci_check` 项数 | 12 | 12（白名单扩展） | 本地模块白名单加 `grammar`；打包 `files` 加 `tools/silhouette_qa.py` |

### 四、已知限制（本版没做，写下来别装看不见）

- **web 引擎不跟随场景语法**：`--engine web` 的页面由用户自己写（`assets/web/film.js`），
  本次不改造。web 路线的画风仍只有主题色，没有 10 类构图；剪影门禁也只覆盖 PIL 渲染器。
- **同一部片仍锁一个明暗族**：段界跨明暗族会整屏换底、精确触发闪烁门禁，观感也像换片。
  主题覆盖（`scene["theme"]`）只允许同族。
- **`lines[].type` 写错只有 filmcheck 拦**：grammar 对非法值**静默回落**（当没写，按内容
  自动选）。不跑 filmcheck 的流水线，写错就只是"没生效"。
- **场景类型有 4 份真值来源**（`filmcheck.SCENE_TYPES` / `grammar.SCENE_TYPES` /
  `scenes._DRAWERS` / schema enum），靠 selfcheck 第 54 条断言"集合相等"兜底。
  **顺序允许不同**：grammar 的那份顺序用于平手取位，另外三份只看成员。
- **版式变体只有 4 类绘制器读**：`variant_of` 对每段都算并写进 storyboard，
  但当前只有 hero / statement / list / stat 消费它，其余六类构图唯一。
  "每类型 3 个变体"目前只在四类上成立。
- **部分视觉语言字段"已声明、已体检、但绘制器没读"**：`motion.enter`、`motion.push`、
  `typography.align`、`typography.ratio`、`layout_cycle`——写了不报错，也不改变画面。
  详见 `references/style-packs.md`。
- **`work/storyboard.json` 是审计产物，不是输入**：改它不改变渲染结果；要固定构图请写
  `film.json` 的 `lines[].type`。

### 五、验证数据（本机 Windows 11 / Python 3.12 / ffmpeg 9.0.2；换机请重测）

| 项 | 实测 |
|---|---|
| 场景语法自检 | `selfcheck` 第 52 条：10 段稿子分出 ≥5 种构图、同一稿两次选型与变体一致、2 秒段里的 chart 被降级且理由写明、显式 `type=hero` 生效 |
| 视觉语言自检 | 第 53 条：8 套风格签名齐全、`visual_lint_all` 全过、无重复签名（母题/转场/重心三元组不撞） |
| 单真值自检 | 第 54 条：grammar / filmcheck / `scenes._DRAWERS` / schema enum 四处集合一致 |
| **剪影 G13（改造后）** | **28 对全部通过**（同明暗族 **12/12**，跨族 16/16）；同族对靠 Cx/Cy/S 等结构指标通过，不是靠明暗差 |
| **剪影 G13（改造前基线，同一工具跑 HEAD 快照）** | 28 对通过 **24**、失败 **4**（`vivid×epic` / `cinema×epic` / `paper×lo-fi` / `vivid×cinema`）；同明暗族只过 **8/12**。这 4 对就是"换风格=换色"的直接证据 |
| 模板片渲染 | 0.9.0 落地时 frames 阶段约 **41–50 fps（约 20–24 ms/帧）**；0.9.1 把装饰烘焙进底版后为 **54–61 fps（约 19 ms/帧）**，v0.8.1 约 **75 fps（约 13 ms/帧）**。见 0.9.1 段 |
| 金帧 | 3 帧（36 / 270 / 369）重录后与当前渲染像素逐位一致；legacy 路径仍走基线 |
| 自检 / 仓库体检 | `selfcheck` **PASS 55 / FAIL 0 / SKIP 0**；`ci_check` **PASS 12 / FAIL 0**；`filmcheck` 模板片 0 error / 0 warning |

### 六、升级须知（v0.8.1 → v0.9.0）

1. **画面一定会变**。这是本次的目的，不是回归。升级后先跑
   `--stage stills --stills "l01:3,l02:5,l03:2.5"` 亲眼看静帧，再决定要不要调 `lines[].type`。
2. **想要稳定的观感，写显式 `style`**（不要 `"auto"`）：`auto` 会按内容换风格，
   而不同风格现在连骨架都不同；锁定 id 才能保证"这一版和上一版看起来是同一部片"。
3. **想沿用老画面**：`film.json` 不写 `style` 字段即可回到 v0.4 三个老绘制器（逐字节不变），
   代价是同时失去 v0.5 的配乐/旁白风格包。
4. **跑一遍 `filmcheck`**：`lines[].type` 拼错会变成 ERROR，`stats/series/steps/sides`
   超容量会给 `scene_capacity` WARN——这两类以前都不会报。
5. **金帧基线变了**：自己维护过基线快照的，要按当前渲染重新 `--write`（先人工看帧）。
6. **新增模块要一起拷**：`scripts/grammar.py`（纯标准库，缺了 `scenes.py` 会退到兼容构图
   并打 WARN）。`tools/silhouette_qa.py` 只在仓库工具链里，不进技能目录。

## 0.8.1 — 全项目深审：修掉 60+ 处「看着没问题、其实没在查」（2026-11-10）

> 本轮没有新功能。起因是一次**全量复核**：把 14 个 Python 模块（约 3.4 万行）、5 个前端文件、
> 12 篇 references、仓库工具链与插件入口全部过一遍，每条结论都要求「改前能复现失败、改后能证明通过」。
> 分八个方向并行做，最后统一回归。结论是 v0.8.0 的能力基本可信（selfcheck 51/51、ci_check 12/12、
> 模板片全链 pass 11 / fail 0 / skipped 1），但仍有几类缺陷被系统性低估：
>
> 1. **门禁判了却没落到退出码**——stdout 打 [FAIL]、账本记 fail，进程仍 exit 0；
> 2. **门禁自己算错**——VMAF 参考帧与成片字幕折行口径不一致，同源好片被判 8.55 分 fail；
> 3. **配置写了却没人读**——`qa.vmaf.sample_step`、`visual.layout` 全链断裂；
> 4. **静默产出错片**——web 引擎 720p 输出的是 1080p 原画的左上角裁切，逐像素相同却不报错。
>
> 版本号走 patch（0.8.0 → 0.8.1）：对外接口与默认出片规格没变，但**若干行为变严格了**，
> 升级前请读下面的「行为变化」表。

### 一、门禁与结论可信度（P0/P1）

| # | 模块 | 问题 | 后果 | 修法 |
|---|---|---|---|---|
| 1 | `qavmaf` | 参考帧渲染不传 `words`，而 `render` 的 frames/stills **总传** → 字幕按词折行 vs 字符折行 | 38 字字幕断点差一个字（2% 像素），近静态画面 **VMAF 99.95 → 8.55**，同源好片被判 **fail** | 新增 `_draw_subtitle_like_render()`，与渲染侧同口径取 `sub_words_at`；实测 46/48 帧有差异 → 0/48 |
| 2 | `render` | `--stage style/stills/frames/mux` 的早退分支丢掉 `_finish_gates()` 返回码 | 门禁 fail、stdout 打 `[FAIL]`，**退出码仍是 0**；CI 把失败当成功 | `rc = _finish_gates(a); return 1 if (rc or _LEDGER.fails()) else 0` |
| 3 | `stagewatch` | `--strict-stale` 的 `source-changed` 不看"本 stage 本轮就要重跑" | 改一句台词后 `--stage style --strict-stale` / `--stage all --strict-stale` **在第一个 stage 直接失败** | 新增 `source-pending`（soft）：planned stage 只报 `[待重算]`，不参与 strict |
| 4 | `render` | 自动补跑的 stage 不在 pending 里 | `--stage tts` 顺带排轴时，刚写出的 tts.json 被判成"输入变了还用旧产物" | `_stage_begin` 把正在跑的 stage 并入 pending |
| 5 | `render` | `visual.theme_overrides` 只作用于 scenes 背景，**不作用于字幕** | overrides 把 ink/bg 调成低对比时，体检报通过、字幕压在同色背景上 | `_theme_for()` 优先返回 `plan["theme"]`（合并后的最终主题） |
| 6 | `qa_frames` | `sync_info.judged` 只数"存在同名 kind 的 cue"，不看事件是否真在 2s 配对窗内 | `judged=1`、`sync=[]`、`errors=[]`，`require_sync=True` 也拦不住（**门禁看着查了 1 条，其实 0 条**） | 用与 `sync_check` 同一个 `_match_cue` 判；judged 只算真的配上 |
| 7 | `webengine` | `textqa` 空扫描（`--from 2 --to 1`）、`--step 0`、`--step ≥0.6` 全部打印"重叠 0…"并 **exit 0** | 门禁是绿的，实际一行没查；`step≥0.6` 时"一闪而过"判据**数学上不可能触发** | 新增 `QA_BRIEF_S=0.6` + `_check_qa_window()`，非法窗口一律 ValueError（CLI exit 2） |
| 8 | `webengine` | 页面 `qaText` 返回 `{}` 或 frames=0 时只判了 `isinstance(dict)` | 四类缺陷全 0 的**假 PASS** | `_check_qa_result()`：四个数组字段齐全、frames>0 才放行 |
| 9 | `webengine` | 页面缺 `getCues/getEvents` 时静默返回空数组 | cues.json 0 条，配乐/音效照跑，**整片悄悄变哑** | 调 `_page_contract` 检查，缺失即 RuntimeError |
| 10 | `webengine` | `style=None` + `--width 1280` 时页面画布仍是 1920x1080，截图=视口 | 输出的是**原画左上角裁切**（与裁切实测逐像素相同，diff_px=0），标题/HUD 全丢，exit 0 | `open_page` 读 canvas `getBoundingClientRect`，可视区未铺满视口即报错 |
| 11 | `webengine` | `engine.js` 无条件把 `window.FPS` 覆盖成注入值 | 文档承诺的"fps 不一致就报错"**从未触发过**（页面声明 60、timeline 30 时静默改 30） | engine.js 先读页面声明值；不一致时不覆盖，交给 `open_page` 报错 |
| 12 | `qaasr` | 抽轨失败直接抛异常 | 破坏 `report()` "总是返回 dict" 契约，render 的 catch-all 记 **G12 fail「门禁自身失败」**，把环境问题说成片子问题 | 抽轨/后备引擎套 try，按三档记 skipped + 原因 |
| 13 | `stylekit` | 对比度门禁只拿 bg/bg2 的**中点**当背景（背景是整屏渐变） | lo-fi 的 muted 对 bg2 只有 **4.42**（AA 要 4.5），中点 4.84 把门槛"平均"过去——门禁 PASS、成片下半屏副标不达标 | 新增 `bg_contrast()` 取两端最差；lo-fi muted 调为 (84,98,94)（5.44/4.56） |
| 14 | `gates` | 账本里 status 不是 pass/fail/skipped 时只加了个没人看的键 | 报告结论写"**通过**：所有门禁本次都执行且通过"；非 dict 条目直接 AttributeError | 未知状态按 fail 计并单列"账本损坏条目" |
| 15 | `filmkit` | `detect_black` / `detect_silence` 在 ffmpeg 失败时返回 0 | qa_report 无告警，G8「首尾之外无长黑帧」直接 **pass**（把"没查"当"通过"） | 失败返回 None，qa_report 转 `[WARN] 本项不能当作通过` |
| 16 | `filmkit` | 降级拼接给无音轨段补静音取 `max(段长, 参照段长)` | 3s 有声 + 1s 无声 → 输出 6.000s（音频比视频长 2s，ffmpeg rc=0 不报错） | 改取该段自身时长 |
| 17 | `filmkit` | 拼接前只比有无音轨，不比采样率/声道 | 48k + 44.1k 段 `-c copy` 放行，按参照段解释 → **整段变调**（440Hz → 478.6Hz） | `_probe_concat_part` 增探 `sample_rate`/`channels`，不一致即重编码 |
| 18 | `filmkit` | `max_dur` 把段时长压到 `lead+语音` 以下 | 场景变短但旁白仍播完整句 → **下一句语音压在本句上**（两条人声重叠） | 硬下限取 `max(min_dur, lead+voice)`，截不到目标时 WARN |
| 19 | `stylekit` | `visual.layout`（文档 + schema 都有）**两条渲染路径都不生效** | 三档版式渲同一帧 sha256 完全相同 | 显式 layout 时补写 `theme["layout"]` 与 `layout_default` |
| 20 | `selfcheck` | 第 51 条把 `golden_frames` 的 **skipped 当 PASS** | 本机 Python 3.12.14 / 基线 3.12.16 → 工具判 skipped，selfcheck 却报"0 帧像素一致"计 PASS：**这条门禁从没真的比过一帧** | 按 `status` 三档判；`golden_frames` 的 env 指纹改成 Python 只比 major.minor（补丁号不影响抗锯齿），实测三帧像素逐位相同 |

### 二、静默产出错片 / 静默失效（P1/P2）

| # | 模块 | 问题 | 修法 |
|---|---|---|---|
| 21 | `filmkit` | `lead<0.12` 时 `write_srt`/`write_ass` 写出 `-1:59:59,880` 非法时间码（播放器整条丢弃） | 落盘前钳 `t0>=0`、`t1>=t0` |
| 22 | `filmkit` | 词边界折行对"单个比 max_w 还宽"的 token 不断开（实测 1761px > 1560），而 `qa_text_safe` 用字符折行量宽度看不见 | 词边界折行结果超宽时回退字符折行 |
| 23 | `filmkit` | `tts` 的 v1 老缓存分支没校验 trim：`trim_silence=false` 仍命中裁剪版音频 | 条件补 `bool(m["trimmed"]) == bool(trim)` |
| 24 | `filmkit` | `FrameSink.close` 先 `wait()` 后读 stderr，编码错误刷满 64KB 管道即死锁；BrokenPipe 会顶掉真实错误 | 先排空 stderr 再 wait；报错带 exitcode |
| 25 | `filmkit` | `CueBus.resolved` 文档写"丢弃并告警"，实际静默 continue | 丢弃时打汇总 WARN（分"超片长/负时刻"计数，实例级去重） |
| 26 | `render` | `--resume` 的分块指纹只覆盖 total/frames/fps/chunk + scenes + script，**不含 timeline 内容** | 指纹加 `timeline` sha1；字幕窗口/词级断点变化不再静默复用旧分块 |
| 27 | `render` | `run_batch` 预检失败分支写台账前没建父目录 | 补 `os.makedirs`；"一条都没跑"的说明与台账不再丢失 |
| 28 | `render` | `qa.vmaf.sample_step` 全链断裂（filmcheck 只认零消费者的 `sample_s`，render 从没透传） | 键名对齐 schema + qavmaf；render 透传 `sample_step` |
| 29 | `scorekit` | 承诺的"指纹破平"是**恒等项**（每行同一常数），同分永远按 STYLE_IDS 顺序 | 把 style id 混进哈希；4 个同分标题从"全落 tech-deep"变成各半 |
| 30 | `scorekit` | 积分响度**多减一次 -0.691**，报告值恒定偏低 0.69 dB | 去掉多余常数（块响度定义里那个保留）；12 s 片 -15.65 → -14.96，与 BS.1770 差 1.19 → 0.49 dB |
| 31 | `scorekit` | 铺底包络释音是覆盖式：bpm>≈223 时包络在 pad_dur 处从爬坡值跳到 1.0（一声"噗"） | 释音改乘法；bpm≤200 全部组合与旧公式逐位一致 |
| 32 | `webengine` | CLI 五个子命令的 `--deterministic` 用 store_true，未传时 False 把 `WEBENGINE_DETERMINISTIC=1` 当"明确关掉" | 改三态（`store_const` + `default=None`） |
| 33 | `webengine` | `new_page`/`new_cdp_session` 失败或 worker 被 cancel 时不关浏览器 | 加 `BaseException` 清理（`CancelledError` 不继承 Exception） |
| 34 | `webengine` | `chunk_s<=0` 被静默夹成"1 帧/块"（360 帧拆 360 块）；duration/from/to 为 NaN 时炸成不可读 TypeError | 开浏览器前校验正数/有限数 |
| 35 | `webengine` | 页面 cue/event 时间为 NaN/Infinity 时写进 cues.json（非法 JSON 字面量） | `_finite_t()` 非有限即报错并点名 |
| 36 | `preflight` | TTS 只比 mp3 **个数**：`l09.mp3` 顶替 `l04`（数量相同）→ pass；0.05s 音频配 8 字台词也 pass | 加"文件名↔行 id 对账"与"时长<0.06s/字"两条 warning |
| 37 | `estimate` | 没有 timeline.json 时帧率**写死 30**（`video.fps` 读了不用） | 24fps 片 484 → 387 帧；60fps 不再低估一半 |
| 38 | `estimate` | `qa.vmaf`/`qa.asr` 不是对象时 `.get()` 直接 AttributeError traceback | isinstance 归一化 + 一行 WARN |
| 39 | `estimate` | 非法 `video` 块被 `except Exception` 静默吞掉，仍打印 `ok:true` | 拆 ImportError / Exception，后者明说 render 会拒片 |
| 40 | `estimate` | VMAF 成本模型是 v0.7.2 拍的 1.0–1.6×，无 v0.8 实测支撑；`mode=sample` 完全不分档 | 改 `0.40–1.00×` + sample 按 step 折算；29 s 片 total 58.8–108.2 → **37.5–83.0 s**（实测 47.3 s） |
| 41 | `estimate` | 分块建议传给 `chunk_plan` 的是封顶 12 的 jobs_eff，而 render 用 `--jobs` 原值 | `--jobs 16` 时预演 120/8 段 vs 实际 60/15 段 → 传 jobs_req |
| 42 | `golden_frames` | `build_timeline` 没传 fps（默认 30），24/25/50/60 fps 片的基线帧号不是真实帧号 | 走 `video_plan`；模板片基线无需重录 |
| 43 | `index.js` | `applyFilesystemProvider(...)` **没 await**：异步 reject 逃出 try/catch → unhandledRejection（Node ≥15 默认杀进程） | 加 `await`；stub 复现改前捕获到 rejection、改后 null |
| 44 | `filmcheck` | 与 `filmkit.video_plan` 是**两套分辨率真理**：`1600x900` filmcheck 放行（0 error 0 warning）而 render 拒片 | video 块改为直接调 `filmkit.video_plan`，只做错误翻译 |
| 45 | `filmcheck` | `qa.vmaf.enabled` / `qa.require_vmaf` / `qa.ssim.enabled` 全仓无消费者却合法通过 | 标 `inert` 并 WARN（"写它不生效，真正生效的是 mode=off"） |
| 46 | `filmkit` | `fit_sub_lines` 定义了两次（旧版是死代码，两版签名不同） | 删旧版；`grep` 确认仅剩一个定义 |
| 47 | `sfxkit` | 无 scipy 时谐振器 IR 被 `cap=20000` 截断：长尾（t60 5–7 s）在 -25 dB 处跳变，听感"咔"一声 | 二阶系统 IR 有闭式解，改向量化解析计算（截断精确、快两三个数量级） |
| 48 | `sfxkit` | `Body.render` 无 scipy 时每个模态一次 FFT（N 模态 N 次卷积） | 合并加权模态 IR 再卷积一次（数学等价；有 scipy 路径逐样本不变） |
| 49 | `sfxkit` | `data_chirp(rate=0)` 抛 ZeroDivisionError；`rate<0` 静默丢脉冲只剩哑音 | 入口校验正数 |
| 50 | `stylekit` | `pick_style` 结构加分选中时文案写"关键词命中："后空一截（报告没发生的事） | 改报"无关键词命中，按题材结构加分选中（…）" |
| 50b | `voicekit` | 书名号 `《` 被当成引语起始符：正文写"今天我们聊《设计模式》"会触发 quote 语气，并把 persona 从 narrator_male 换成 narrator_female | **旁白中途换人**（而这句根本没有人引语）。`_QUOTE_OPEN` 移除 `《` |
| 50c | `voicekit` | `parse_pct("+4.5%")` 正则只认整数 → 静默回落 0 | 与 `"+0%"` **撞同一个 TTS 缓存键**："把语速从 0 调到 4.5%"完全没生效、还复用旧音频，且无任何报错。正则改为接受小数并按四舍五入取整（`parse_hz` 同理） |
| 50d | `filmcheck` | `lines[].persona` 拼错时 voicekit **静默回落**到 kind 默认声线（reason 里有 `unknown_persona` 但不报错） | schema 只校验 `t=str`，拦不住；补上"枚举从 voicekit 单向读取"的 WARN + 拼写建议（tone 已有 enum ERROR，不重复报） |

### 三、仓库门禁自身（`ci_check` / `selfcheck`）

| # | 位置 | 问题 | 修法 |
|---|---|---|---|
| 51 | `ci_check` | 只有 PASS/FAIL 两态，"跳过（没装 node）"被记成 **PASS** | 三档 `PASS/FAIL/SKIP` + `--strict`（SKIP 也算失败）；汇总行与"跳过项"分列 |
| 52 | `ci_check` | 打包卫生的 `must` 是**手写列表**，对新增文件天然免疫（gates/stagewatch/preflight/qavmaf/qaasr/golden_frames 全不在里面） | 改派生式：`skills/ schemas/ locale/ tools/ docs/` 下磁盘文件必须全部进包 |
| 53 | `ci_check` | junk 后缀不含 `.bin`，且派生 must 与 `files` 排除规则互相打架 | junk 增 `.bin/.dll/.exe/.so/.dylib/.pyd/.db/.sqlite` 与"路径含未展开 `%`"；派生 must 跳过 junk |
| 54 | `ci_check` | 第 8 项只查语法：`zip(strict=)` / `bit_count()` / `tomllib` / `match` / `except*` / `dataclass(slots=)` / `X|Y` 注解在 3.9 上都是运行期错误 | 加 AST 运行期 API 扫描（只查确定不兼容的几类，不按 `BinOp|BitOr` 一律报错） |
| 55 | `ci_check` | 版本一致性只查 package.json ↔ README 徽章 | 加 CHANGELOG 顶部版本（"发了新版但 CHANGELOG 没动"历史真发生过） |
| 56 | `selfcheck` | 顶部 docstring 只列到 43 条，CASES 实际 51 条 | 补齐 44–51 并注明"CASES 是唯一真理" |
| 57 | `schemas` | `qa.vmaf.pass/warn` 描述写"默认 88/94"，权威值是 **92/96**，还引用了不存在的 `render.QA_VMAF_PASS` | 改 92/96 + 指向 `qavmaf.py`；惰性键补文档 |

### 四、文档与代码不一致（`docs`）

| # | 位置 | 问题 |
|---|---|---|
| 58 | `references/v08-quality.md` | 给出 `qaasr.py ... --json`，而 qaasr **没有** `--json`（照抄即 exit 2）；且没说 CLI 默认线与 G12 的关系（现已同源 0.85/0.72） |
| 59 | `SKILL.md` §1 | 在 estimate 命令块里写 `--vmaf off|sample`——estimate **没有** `--vmaf`；且 `sample` 不会让 G11 记 skipped |
| 60 | `references/audio.md`、`style-packs.md` | 宣称 `music.seed_from_content: false` 能关掉内容指纹的结构变奏——它只影响 seed 派生，结构变奏照旧 |
| 61 | `references/change-impact.md` | 分块指纹路径写成 `work/_plan.json`（实际 `work/segments/_plan.json`） |
| 62 | `references/audio-variation.md` | 把 scorekit legacy 断言错记成 `selfcheck.py` 第 20 条（那条是 sfxkit；scorekit 侧在 `scorekit.py --selftest`） |
| 63 | `README`/`SKILL`/`v08-quality` | v0.8 门禁计数"三道/四项"三种口径打架（账本实际 G0/G10/G11/G12 四个） |
| 64 | `references/quality-gates.md` | 标题写"G0–G6"而内容已含 G7/G8 与 G0–G12 映射 |
| 65 | `SKILL`/`web-engine` | `webengine --selftest` 写 31 项（现 35 项） |
| 66 | `style-packs.md` | 把 `lines[].rate/pitch/volume/tail` 说成"逐句覆盖（最高优先级）"——voicekit 只读 persona/voice/tone，filmcheck 还会报未知键 |

### 行为变化（升级前先看这几条）

| 变化 | v0.8.0 | v0.8.1 | 影响 |
|---|---|---|---|
| `--stage style/stills/frames/mux` 的退出码 | 恒 0 | 门禁 fail / `--strict-gates` 下有 skipped 时为 **1** | 交付脚本若靠退出码判定，现在会真的拿到失败 |
| `--resume` 的分块计划指纹 | 只含时长/帧数/fps/scenes/script | **新增 timeline 内容** | 老项目的 `work/segments/_plan.json` 会判"计划已变化"，需删一次 `work/segments`（报错信息里已写 `rm -rf`） |
| `qaasr` CLI 默认阈值 | 0.95 / 0.90（比 render 的 G12 严） | **0.85 / 0.72**（与 G12 同源） | 同一部片 render 判 pass、单独跑 CLI 判 fail 的矛盾消失 |
| `qa.vmaf.sample_step` | 合法但**没人读**（永远按默认步长 5） | 真的生效 | 写了它的项目抽样密度会变 |
| `qa.vmaf.enabled` / `qa.require_vmaf` / `qa.ssim.enabled` | 合法、静默无效 | filmcheck 报 **WARN**（惰性键） | `filmcheck --strict` 下会失败；要跳过 G11 请写 `mode=off` |
| `estimate` 的 VMAF 成本模型 | 1.0–1.6× 片长（29 s 片报 31–50 s） | **0.40–1.00×**（12.6 s 起），sample 按 step 折算 | 预演 total 58.8–108.2 → **37.5–83.0 s** |
| `webengine` + `--width/--height` + `style=None` | 静默输出原画左上角裁切 | **报错**（画布未铺满视口） | legacy 项目要 720p 请走 PIL 路线，或给页面加 `__STYLE__` 支持 |
| `webengine` 页面 FPS 与注入值不一致 | 静默改成注入值 | **报错** | 页面声明 60 而 timeline 30 的项目会当场失败（这是承诺兑现） |
| `ci_check` 汇总 | `PASS n / FAIL n` | `PASS n / FAIL n / SKIP n` + 跳过项单列 | 用 `grep 'PASS 12'` 的脚本要改；`--strict` 可让 SKIP 也失败 |
| `selfcheck` 第 51 条 | 金帧 skipped 也记 PASS | 真比像素；skipped 记 SKIP | 本机现在是真比（3 帧像素逐位一致） |
| `stylekit` lo-fi 主题的 muted | (86,100,96)（对 bg2 只有 4.42） | (84,98,94)（5.44/4.56） | 该主题的副标颜色略有变化 |
| `voicekit` 的 `《` | 当引语 → 该句换 quote 声线 | **不再当引语**（书名号是书名） | 写过"《书名》"的片子，那几句会回到正文声线（这才是对的） |
| `voicekit` 的 `parse_pct` | `"+4.5%"` 静默变 0（与 `"+0%"` 同缓存键） | 真的按 4.5% → 取整 5 | 写过小数的项目会重新合成那几句（缓存键变了，这是期望行为） |

### 升级须知（v0.8.0 → v0.8.1）

1. **删一次分块计划**：`rm -rf work/segments`（指纹新增 timeline，旧计划会判"已变化"）。
2. **CI 里别再用 `grep 'PASS 12 / FAIL 0'`**：现在是三档汇总；要"没执行也算失败"就加 `--strict`。
3. **web 引擎 720p 交付**：`style=None` + `--width 1280` 现在会报错（以前静默裁切）。改法二选一——
   走 PIL 路线（`--engine pil` + `video.width/height`），或让页面读 `window.__STYLE__`。
4. **`filmcheck` 变严**：`video` 块走 `filmkit.video_plan`（1600x900 之类会报 error）、
   三个惰性 qa 键会报 WARN。跑一遍 `python scripts/filmcheck.py film.json` 就知道自己的剧本有没有踩。
5. **不需要重录金帧基线**：`assets/golden_frames.json` 与当前渲染像素逐位一致（30 fps 模板片）。

### 实测数据（本机 Windows 11 / Python 3.12.14 / ffmpeg 9.0.2；换机请重测）

| 项 | 实测 |
|---|---|
| 全链 `--stage all --cost`（29.00 s / 870 帧，全新 work） | 总 **55.1 s**：tts 3.1 · score 5.0 · sfx 0.9 · audio 0.6 · frames 14.6 · mux 1.8 · **qa 29.0**（VMAF 14.1 + ASR 9.0） |
| 门禁汇总（1080p 交付） | pass **11** / fail 0 / skipped 1（signoff）——G4 1920x1080@30 · G5 -16.5 LUFS/-1.4 dBTP · G6 锐度比 1.009 · G10 4 句 64 词 · G11 **VMAF 97.26 / SSIM 0.9928 / 870 帧 / 14.1 s** · G12 召回 **0.844** |
| 自检 / 仓库体检 | `selfcheck` **PASS 51 / FAIL 0 / SKIP 0**；`ci_check` **PASS 12 / FAIL 0 / SKIP 0** |
| 模块自检 | sfxkit **16/16** · scorekit **21/21**（36.5 s）· qa_frames **22/22**（5.7 s）· webengine **35/35**（22.4 s）· qavmaf **11/11** · qaasr **13/13**（2.2 s） |
| 无 scipy 兜底 | `tools/selftest_noscipy.py sfxkit scorekit` 全 PASS；sfxkit 的兜底路径现在用**解析参照**验数值（以前只验"没崩"） |
| 金帧 | 3 帧（36/270/369）像素逐位一致，`status=pass`（修复前因补丁号差异被判 skipped 却记 PASS） |

### 已知限制（本版没做，写下来别装看不见）

- **`music.style` 单独出现时并不"只换配乐"**：`resolve_script_style` 的 legacy 判定要求
  `style / visual.theme / music.style` **全部**没写才走 legacy，所以只写 `music.style` 会走 auto，
  画风/旁白/节奏一起换。要修得同时改 stylekit 与 `render.st_score`，本轮未做。
- **`chapter_layout` 的"按章节轮换版式"仍未实现**：scenes.py 只读 `theme["layout"]`（全片一个），
  web 只读 `layout.default`。本轮只让**显式** `visual.layout` 生效。
- **`lines[].rate/pitch/volume/tail` 仍不生效**：voicekit 只读 persona/voice/tone（文档已改正，
  filmcheck 会报未知键）。要逐句改语速/音高请换 persona 或 tone。
- **G9 的"同步查了 0 条"**：PIL 路线需要 cue 带数值 `visual_at` 才会真的配对；`judged=0` 是
  "没有可比对的证据"，不是"查过且通过"（报告里已如实写）。
- **`preflight` 字形检测仍按 sans 族**：serif/kai/round 主题只发一条 `glyph_family_unchecked` warning。
- **`theme_overrides` 的数值键仍接受 NaN/Inf**：未知 `family` 由 filmkit 静默回退 sans（刻意的"拼错不炸渲染"）。
- **12 分钟片峰值内存约 1.25 GB**（scorekit 铺底缓存 × 多路 float64），8 GB 机器能跑但余量不大。
- **`--batch` 是串行**，且不把 `--jobs/--resume/--preview` 传给子进程。

## 0.8.0 — 词级时间轴 / 画幅参数化 / 批量 / 三道新门禁（2026-11-10）

> 本轮的主线是「把已经能看到、但抓不住的东西变成阻断性门禁」：词级时间戳（字幕断行的依据）、
> 全片 VMAF（不是抽 4 帧看锐度）、ASR 回读（音轨里念的到底是不是剧本那几句）。
> 顺带把画幅/帧率参数化、批量生产、预览片与运行版本化补齐。
> 口径仍是三档：`pass` = 这次真的查了且通过 / `fail` = 查了没过 / `skipped` = **这次没执行**（不等于通过）。

### 新增能力

| # | 能力 | 实现 | 怎么用 |
|---|---|---|---|
| 1 | **词级时间轴** | `filmkit.tts(..., words=True)` 用 `edge_tts.Communicate(boundary="WordBoundary")` + `stream()` 同时收音频与词事件；音频先写 `.part` 再 `os.replace`（防断网截断缓存）；meta 增 `words / words_key / words_events / words_shift / words_ok`；新函数 `tts_words_key / trim_silence_bounds / words_normalize / words_summary / sub_words_at / wrap_by_words`；`fit_sub_lines(..., words=)` 与 `draw_subtitle(..., words=)` 按词边界折行；`build_timeline(..., fps=)` 给每段补 `words_abs` | `film.json` 写 `"words": true`（**默认 true**）；`--stage tts` 落 `work/words.json` |
| 2 | **cue 词锚点** | `cue_time` 新增 `"l03:w2"` / `"l03:w2+0.1"`（**从 1 数**）；找不到该词退化为句偏移并 WARN，不让一个写错的锚点炸掉整条 cues | `sfx.cues[].at` 或 `scenes.cues()` 里直接写 |
| 3 | **渲染前资源预检** `scripts/preflight.py` | `check(script, *, work, engine, timeline) -> {ok, errors, warnings, checks}`；检查项 script / glyphs / tts / fonts / web_page；字形按**字段实际字重**逐字检测；纯函数，不打印不落盘 | `render.py` 在 `frames` 之前调用，记门禁 **G0**；`--no-preflight` 可跳过（QC 报告留痕） |
| 4 | **全片 VMAF/SSIM** `scripts/qavmaf.py` | 参考帧由场景函数**实时重渲**（不是成片抽帧），rawvideo 从 stdin 喂 ffmpeg 与成片逐帧比；一次调用同时算 VMAF 与 SSIM；门禁 **G11** | `--vmaf full\|sample\|off`（默认 full）；阈值**只有一份**：权威定义在 `qavmaf.py`（`VMAF_PASS=92.0` / `VMAF_WARN=96.0`，SSIM 0.95/0.98 仅诊断），`render.py` 不设第二套常量；按片覆盖写 `qa.vmaf.pass / warn` |
| 5 | **ASR 回读** `scripts/qaasr.py` | 成片音轨转文字与剧本逐句对账：faster-whisper > ffmpeg whisper 滤镜 > `skipped`；字符级**多重集**召回 + 每句偏移；门禁 **G12** | 默认跑；`"qa": {"asr": {"enabled": false}}` 可关；阈值 `QA_ASR_RECALL_PASS=0.85` / `QA_ASR_RECALL_WARN=0.72` |
| 6 | **画幅/帧率参数化（只做 16:9 横屏）** | `filmkit.video_plan(script)`：`"video": {"width":1280,"height":720,"fps":24}`；内部构图**恒 1920x1080**，编码时 ffmpeg `scale` 下采样（`FrameSink(out_w=, out_h=)`）；timeline 增 `video` 块；`filmkit.qa_report` 新增 `expect_w / expect_h / expect_fps`，G4 改按**交付规格**比对；`encode_quality` 参考帧缩到交付分辨率再比 | 不写 `video` = 1920x1080@30（v0.7 行为）。竖屏 / 非 16:9 / 上采样 / 非法 fps **直接报错**；允许 1920x1080 / 1280x720 / 960x540；fps 24/25/30/50/60 |
| 7 | **批量生产** `render.py --batch films.json` | 清单可为 `["a/film.json"]` 或 `{"films": [{script, scenes, work, out, label}]}`；**上限 100 条 / 1 MiB**；**启动前全量 filmcheck 预检**（任一条不过则一条都不跑）；逐条子进程渲染、单条失败不阻断其余；末尾 `batch-report.json` + 退出码（全成功 0 / 部分失败 1） | `python render.py --batch films.json` |
| 8 | **运行版本化** | `--run-id`（缺省 `rYYYYMMDD-HHMMSS`）；`work/gates.json` 增 `runId` 与 `inputs`（script / scenes / words / filmkit 四个指纹）；收尾时 `gates.archive_run` 把账本快照 + `QC-REPORT.md` + `run.json` 复制到 `work/runs/<runId>/`；QC 报告多「运行编号 / 输入指纹」两行 | `--run-id hero-v3` |
| 9 | **预览片** | `--preview N` 只渲前 N 秒 -> `out/preview/<片名>_preview.mp4` + `.gif`（480 px / 10 fps，两遍调色板）；音轨先截到预览时长再混入；**不落交付账本** | `--preview 15` |
| 10 | **web 引擎跟随风格包** | `webengine.open_page/render_frames/render_full/page_meta/export_cues` 增 `style / width / height / fps`；页面加载前 `add_init_script` 注入 `window.__STYLE__`（色板/版式/材质/画布）；**style=None 时逐字节等于 v0.7**（连 add_init_script 都不调）；注入后断言页面真的读了它（`FK.style` 非空、画布尺寸与注入一致），防止"老页面静默忽略"的假通过 | `--engine web` 自动生效；`webengine.py --selftest` 24 -> **31 项** |
| 11 | **金帧回归** `tools/golden_frames.py` | `--write` / `--check`；渲 3 帧算 SHA-256 与 `skills/video-studio/assets/golden_frames.json` 比对；同环境像素变了 = fail，字体指纹不同 = `skipped: font differs`（跨机不误报） | `python tools/golden_frames.py --check` |

### 行为变化（升级前先看这几条）

| 变化 | v0.7.2 | v0.8.0 | 影响 |
|---|---|---|---|
| `words` 默认值 | 无此字段（无词级） | **默认 `true`** | 老项目第一次 `--stage tts` 会**把每句重新联网合成一次**（老缓存里没有 `words_key`）；不想付就把 `"words": false` 写进 `film.json` |
| `qa` 阶段时长 | 只跑容器/信号/帧级 | 增 G0 / G10 / G11 / G12 | 29 s 片全链从约 28 s 涨到 **47.3 s**，其中 `qa` **23.9 s**（VMAF 14.2 + ASR 8.7）——**qa 已超过渲染本身**；着急出片用 `--vmaf off` |
| 三档门禁行数 | pass 8 左右（`stale / G4–G9 / signoff`） | 多 4 行（`G0 / G10 / G11 / G12`） | 交付报告矩阵变长；`skipped` 项目要逐项说明理由 |
| 输出规格 | 恒 1920x1080@30 | 可配，**但默认仍是 1920x1080@30** | 不写 `video` 块的项目行为不变；720p 交付时 G4 按 1280x720 比对（已实测通过） |
| `--engine web` 画面 | 深蓝橙写死 | 跟随 `style` plan（`window.__STYLE__`） | 旧页面若不读 `__STYLE__` 会**当场报错**（以前是静默画成旧配色）；`style=None` 路径逐字节不变 |
| 自检条数 | 43 | **51** | 新增 44 词级 / 45 画幅 / 46 金帧确定性 / 47 依赖漂移 / 48 批量清单 / 49 TTS 后端 / 50 web 风格载荷 / 51 金帧回归；grep `PASS 43` 的脚本要改 |
| 成本预演 | estimate 只算渲染链路 | 含 preflight / vmaf / asr 三段 | 29 s 模板片预演 total **28.4 s -> 58.8–108.2 s**（vmaf 单阶段 31–50 s 是瓶颈）——**v0.8 之后出片时间不再只是渲染时间** |
| `ci_check` | 12 项 | 12 项（白名单扩展） | 依赖白名单加 `faster_whisper`；本地模块白名单加 `preflight / qavmaf / qaasr`；体积检查忽略 `.team` 与媒体后缀 |

### 升级须知（v0.7.2 -> v0.8.0）

1. **新增必拷文件（在 `<SKILL_DIR>/scripts/` 下）**：`preflight.py`、`qavmaf.py`、`qaasr.py`。
   严格说它们是**可选**的——不拷对应门禁记 `skipped` 并写明原因，不会让渲染失败
   （`render.py` 用 `_try_module` 探测）；但交付时 `skipped` 必须逐项说明，**别把它当"通过"**。
2. **默认行为变化 ①：词级默认开着**。老项目第一次 `--stage tts` 会把每句重合成一次
   （音频本身可以复用，但词级事件必须重新联网采集）。不接受额外网络请求 / 离线交付的，
   在 `film.json` 顶层写 `"words": false`，行为回到 v0.7。
3. **默认行为变化 ②：qa 变慢，而且已比渲染贵**。29 s 模板片实测 VMAF 14.2 s + ASR 8.7 s，
   全链 47.3 s（`qa` 23.9 s vs `frames` 12.5 s）。**输出仍默认 1920x1080@30**——
   不写 `video` 块的项目画面参数完全没变。
4. **旧报告不能直接拿来对新版本**：`work/gates.json` 增 `runId` 与 `inputs`，QC 报告多「运行编号 / 输入指纹」
   两行；`G4` 的 detail 现在写的是**交付规格**（`1280x720@24` 是合法输出），不再恒为 1920x1080。
5. **`G4` 容器门禁改按交付规格比对**：工程里如果有脚本断言"G4 detail 一定是 1920x1080@30"，
   改用 `timeline.json` 的 `video` 块对账（`filmkit.qa_report` 的 `expect_w/expect_h/expect_fps`）。
6. **grep 输出**：`PASS 43` -> `PASS 51`；`webengine --selftest` 24 项 -> **31 项**；
   `references/quality-gates.md` 顶部新增「两套编号别混用」映射表（方法论的 G0–G8 与账本 id 不同义）。
7. **批量/预览是新入口，不是新 stage**：`--batch` / `--preview` 都在 `--stage` 之前分流，
   不改变 `--stage all` 的 10 个阶段顺序。

### 实测数据（本机 Windows 11 / Python 3.12 / ffmpeg 9.0.2；换机请重测）

| 项 | 实测 |
|---|---|
| 全链 `--stage all --cost`（29.011 s / 870 帧，全新 work） | 总 **47.3 s**：style 0.0 · tts 3.4 · layout 0.0 · cues 0.0 · score 3.4 · sfx 0.5 · audio 0.5 · frames 12.5 · mux 1.9 · **qa 23.9**（VMAF 14.2 + ASR 8.7） |
| 门禁汇总（1080p 交付） | pass **10** / fail 0 / skipped 1（signoff）——G4 1920x1080@30 · G6 锐度比 **1.009** · G10 4 句 64 词（末词偏差 0.09 s）· G11 **VMAF 97.22 / SSIM 0.9928 / 870 帧 / 14.2 s** · G12 召回 **0.803 / 8.7 s** |
| 门禁汇总（720p@24 交付，同一剧本） | pass **10** / fail 0 / skipped 1——G4 1280x720@24 / 696 帧 / 29.00 s · G6 锐度比 **1.206** · G11 **VMAF 97.10 / SSIM 0.9925 / 7.2 s** · G12 召回 **0.853 / 6.4 s** |
| 720p 与 1080p 的画质差 | VMAF 只差 **0.12 分**（qavmaf 作者独立素材测得 -0.22）——"内部 1080p 构图 + 编码时 lanczos 下采样"是超采样式降规格，不是糊 |
| 门禁判据标定（qavmaf 作者实测，参考帧含字幕与淡入淡出） | crf17 **97.24**（pass）· crf30 **95.74**（pass + warning）· 二次编码 + 缩放坏片 **29.45**（fail）——阈值由此定为 **92 / 96** |
| 另一份参考（1080p 纯测试图，无字幕，不可直接对比） | crf18 **96.98** / 22 96.32 / 26 94.87 / 30 **92.25** / 36 **83.03** / 46 50.23（crf30 恰好压在 92 失败线上，说明这档会抖） |
| G11 抽样模式 | `--vmaf sample`（每 5 帧取 1）**8.0 s** 跑完 184 帧，与全片差 **0.34** 分 |
| G11 线程无关性 | threads=0/1/4/8/16 与跨进程复跑的逐帧分数 sha1 **全同** |
| G12（small / CPU int8） | 加载 1.99 s + 转写 3.79 s = **6.18 s**（第一轮）；干净成片召回 **0.803–0.853**（4 段全对上、缺句 0） |
| G12 丢句反证 | 把 l03 从音轨剪掉 -> 召回 **0.677**、`missing_lines=["l03"]`、gate=fail、exit 1 |
| G12 后备引擎 | ffmpeg whisper 滤镜（ggml-tiny）：19.87 s 音频 3.75 s，召回 **0.723**（只作后备） |
| 词级（模板片） | 4 句 / **64 词**；末词偏差最大 **0.09 s**；词覆盖率约 0.7；`words_shift` 约 0.1 s |
| 词级退化验证 | 不传 `boundary`（默认 SentenceBoundary）时词事件数 = **0**；30 字句开 WordBoundary 得 **13** 个词事件 |
| 渲前预检 | 干净剧本 **< 1 s**（tts / web_page 视情况 skipped）；故意写 ✓ / 🚀 / ↵ 在**渲第一帧之前** FAIL，报出「字符 + 字段 + 句 id」 |
| 画幅（720p@24 交付） | `--stage all` 出片 EXIT=0，G4 = `1280x720@24`、G11 pass；锐度比 1.206（同片 1080p 为 1.009，**跨分辨率不可比**——参考帧也缩到交付分辨率，笔画占比变了） |
| 批量（2 条 29 s 片） | **67.2 s / 60.1 s**，各 `pass 11 · fail 0 · skipped 1`；清单里故意坏一条 -> 预检阶段 exit **1**、一条都没跑 |
| 预览 | `--preview 15` 出 `out/preview/film_preview.mp4` + `.gif`（480 px / 10 fps），音轨按 15 s 截断后混入 |
| 金帧 | 3 帧（36 / 270 / 369）sha256 全等，`status=pass`；故意改主题色 / 改 1 个像素 -> fail 并列出变化帧；字体指纹不同 -> skipped |
| 成本预演（`tools/estimate.py`） | 29 s 模板片 total **58.8–108.2 s**（v0.7 为 28.4 s）；瓶颈识别为 **vmaf 31–50 s**、asr 6–10 s |
| 自检 / 仓库体检 | `selfcheck` **PASS 51 / FAIL 0 / SKIP 0**；`ci_check` **PASS 12 / FAIL 0**（CI 不接受旧的 43 条断言） |

### 已知限制（本版没做，写下来别装看不见）

- **web 模板页仍是 12 s 独立演示**：`assets/web/film.js` 只有 3 幕 12 秒，换剧本要**重写场景**才能出全片；
  "拷模板 + `--engine web`" 只能得到演示片。web 路线也因此没有可重渲的参考帧，**G11 恒 `skipped`**。
- **qa 时间显著上升，已经超过渲染本身**：29 s 模板片全链 **47.3 s**，其中 `qa` **23.9 s**（VMAF 14.2 + ASR 8.7）、
  `frames` 12.5 s。v0.7 的全链约 28 s。**批量出片的瓶颈从渲染转到质检**；要压回渲染量级
  就 `--vmaf off` 或 `--vmaf sample`。另外**同机负载不同能差近 2×**（另一轮同代码 VMAF 测到 28.8 s），
  文档里的秒数只代表"这一跑"，不是承诺。
- **VMAF 成本口径**：全片门禁 = 参考帧渲染 + 比较。1080p 模板场景约 **0.5× 片长**（29 s 片 14.2 s）；
  创意场景 `draw_frame` 更重（30–50 ms/帧），整体按 **0.4–1× 片长** 估，12 分钟片按 0.4× 外推约 **5 分钟**。
  纯 libvmaf 比较本身约 **1.2× 实时**——这是两个口径，别混着引用（12 分钟片纯比较约 10 分钟）。
  720p 交付便宜得多（696 帧 7.2 s），因为帧数与比较分辨率都降了。
- **720p / 540p 的 VMAF 阈值仍按 1080p 标定**：分数不完全可比（比较分辨率变了），qavmaf 会打 warning
  提醒但**不因此改判**。实测同片 720p 比 1080p 只低 **0.12 分**（独立素材 -0.22），
  说明"内部 1080p 构图 + 编码时 lanczos 下采样"是超采样式降规格，不是糊——但跨分辨率比 VMAF 仍要谨慎。
- **ASR 对中英混排专名会掉召回**（"DeepSeek 4.1 Flash" 被听成 "DIXX4.1flash" / "DeepX Carnacy"），
  干净模板片也只有 **0.803–0.853**。所以默认线定在 **0.85 / 0.72**：0.72 以下才说明"整句丢了或音轨不是这一版"，
  0.72–0.85 只给 warning。这条门禁的定位是**抓整句丢失 / 音轨不是这一版，不是逐字校对**。
- **ASR 偏移检查依赖 `voice_start`**：手搓 timeline 缺这个字段时，每句都会多算一个 `lead`（默认 0.55 s），
  全片报偏移 warning。这是判据的已知限制，不是片子坏了。
- **G11 的 SSIM 只是诊断项**：文本画面 SSIM 对字幕边缘过于敏感，低于阈值只记 warning、不阻断。
- **画幅只做 16:9 横屏**：竖屏 / 非 16:9 直接拒绝；2560x1440 在允许列表里但会被上采样规则拒掉
  （要真高清得改内部构图分辨率，不是放大输出）。
- **`layout` 只改标题/导语锚点与卡片栏位几何**（`title_x / title_y / title_w / kicker_y / sub_w /
  panel_x / panel_y / panel_w / panel_h / panel_gap`），**不重排字号**——字号在主题的 `th["scale"]` 里，
  改 layout 不会让字变大。HUD 也不由 layout 决定（在主题的 `hud` 字段）。想改字号改主题，不是改 layout。
- **preflight 的字形检测按 sans（msyh）口径**，serif / kai / round 主题的实际字族覆盖没有逐一核对
  （它会在 warnings 里提示这一点）；金帧只覆盖 PIL 引擎 + 模板片，web 引擎的像素回归不在范围内。
- **批量是串行**（逐条子进程），没有并行跑多条；每条都要付全片 VMAF 成本，批量不是摊销而是线性叠加。
- **`--preview` 不写交付账本**，它只是给人快速看效果；正式结论仍以 `--stage qa` 的报告为准。
- **`gates.json` 的 `inputs.words` 是"文件存在则记 sha1、不存在记 missing"**，
  所以"没启用词级"和"启用了但还没跑 tts"在报告里都显示 `missing`，要结合 G10 的 detail 判断。

## 0.7.2 — 全项目深审：修掉 30+ 处「看着没问题、其实没在查」

> 本轮没有新功能。起因是一次完整的项目复核：把 14 个 Python 模块（约 2.7 万行）、10 篇 references、
> 插件入口与发布链全部过一遍，用**真实出片**验证每一条承诺，而不是只读代码。
> 结论是 v0.7.1 的数字与功能基本可信（selfcheck 38/38、ci_check 12/12、模板片 PIL 路线出片 PASS），
> 但有一类缺陷被系统性低估了：**门禁声称在查，实际一条都没判**。本版主要修这个。

### 修了什么（按严重度）

| # | 问题 | 后果 | 修法 |
|---|---|---|---|
| 1 | `--strict-stale` 完全不生效 | help 说「上游产物过时算失败」，实测退出码仍 0；CI 里把它当门禁用就等于没有门禁 | `_stage_begin` 接住 `stagewatch.report()` 的 errs 并当场失败；单 stage 路径统一走 `_finish_gates` 并按账本 fail 合成退出码 |
| 2 | `ci_check` 的 Markdown 围栏检查**恒过** | 源码里写的是 `startswith("\\`\\`\\`")`，Python 把反斜杠当普通字符保留，永远匹配不到真的围栏 → 计数恒为 0 → 检查永远通过 | 重写为围栏状态机（闭合须同字符、不短于开口）；由「未闭合围栏」负例验证会 FAIL |
| 3 | `ci_check` 的语法检查只查了半边 | `tools/` 下 4 个脚本从未被编译，于是 ci_check.py 自己的 `invalid escape sequence` 一路带到发布 | `_py_files()` 纳入 `tools/*.py`，并把 **SyntaxWarning 记 FAIL** |
| 4 | `--stage style` 连跑两次必报「产物不见了」 | `STAGE_IO[style].outputs` 把 tts 阶段写的 `voice_plan.json` 算成 style 的产物 → 假 stale；开了 `--strict-stale` 就成了硬失败，而 `--stage style` 正是 SKILL.md 第 3 步、全新项目的第一条生产命令 | `voice_plan.json` 归回 `tts.outputs`；`check()` 只对「上次记录到真实指纹、现在没了」报 output-missing（legacy 永久 missing 不再误报） |
| 5 | `--stage accept` 把 QC 报告写到另一处 | all/qa 用 `dirname(--out)`、accept 用 `dirname(work)/out`；`--out` 指到 `deliver/` 时签核更新的是一份没人会交付的文件，交付那份仍是「未签核」——正好打穿「报告是交付凭据」 | 新增 `_report_path(a)` 单点推导，accept 也走它；accept 时把同指纹的旧账本搬回内存（`_reload_ledger_from_disk`），报告不再退化成空矩阵 |
| 6 | 门禁账本为空时报告写「**通过**」 | `gates.json` 被删/写坏/根本没跑 qa 时，交付凭据会宣称通过 | 改为「**未判定**：这不等于通过——先跑 `--stage qa`」；`gates.py --json` 也改成读磁盘账本（原来现场 new 空账本，机读输出等于撒谎） |
| 7 | `--resume` 会复用被截断的分块 | Ctrl-C 留下的半截 mp4 只要超过 1024 字节就被当「已存在」跳过，拼接后 0.07s vs 预期 29.00s 才报错 | 分块先写 `_part_*` 再 `os.replace`；复用前用 ffprobe 头部 `nb_frames` 校验，不符则重渲 |
| 8 | 音画同步门禁会「零超差通过」却其实没在判 | `events` 里只要有一条缺 `t` 的条目，`judged` 就被算成 1，命名约定守卫也被骗过 | 只认带有限数值 `t` 的事件并计数丢弃；新增 `src` 来源过滤——**跨时间基准的 cue 不参与配对**（web 引擎下 film.json/scenes.py/页面三路 cue 的时间基准不同），改为「跨基准未对照 N 条」显式计数 |
| 9 | 插件入口 `index.js`：provider 抛错会让整行 reject 且零日志 | 与文件头「挂不上技能是降级，不是崩溃」直接矛盾 | `apply` 内 try/catch + 警告日志（stub provider 实测：修复前 REJECTED 且 logs 为空，修复后 RESOLVED 且有一句能照做的提示） |
| 10 | `wav_write` / `sfxkit.save` / `scorekit.save` 把 NaN/Inf 静默写进 WAV | NaN 经 `clip` 再 `astype(int16)` 变成 0，经 `rint` 再 `astype(int32)` 变成 INT_MIN（满幅负样本）——成片里一声爆响或随机哑音，且没有任何报错 | 三个写盘入口统一拒绝非有限值并报错 |
| 11 | 极短音频让混音直接崩 | `voice_env` / `duck` 的 `np.convolve(mode="same")` 在信号短于核时返回核长，再 `np.maximum` 广播失败；`duck_voice` 在「旁白比背景短」时同样崩 | 核长上限收敛到 `len(v)`；末尾不足一块向上取整并补零；包络短于背景时补零（旁白结束后背景原样恢复） |
| 12 | `AudioBus.place` 传负起点崩、`music_bed` 传 `seg=0` 死循环 | 负下标切片让长度变 0 后广播崩；`seg=0` 时 `t` 不前进，6 秒片要跑 2 分钟（靠 100000 次上限才停） | 负起点按「从 0 秒开始、裁掉前面 |i0| 个采样」处理；`seg<=0` 在入口拒绝 |
| 13 | `CueBus` 对音效参数错误静默降级 | 任何 `TypeError` 都退化成「只传 seed」，用户改了 cue 参数却听不出变化，日志一个字都没有 | 只对「配方不认识这个关键字」逐个删参重试，其它错误明确抛错 |
| 14 | `theme_overrides` 写 hex 颜色会在渲染期崩 | schema 与文档的示例都是 `"#ff8a3d"`，而 JSON 没有元组，照着写必然踩；旧实现把字符串原样塞进主题，首次 `int("#")` 就 ValueError | `apply_theme_overrides()` 统一接受 `[r,g,b]` / `#rrggbb` / `#rgb` 并做类型校验，错误提前到 `--stage style` |
| 15 | `--engine web` 的 DURATION 契约难以定位 | 报错只说「页面 DURATION 与 timeline 不一致」，不说 DURATION 写在哪（实际在 `assets/web/film.js`）；默认模板片 29s 而模板写死 12s，等于「拷模板 + --engine web」这条路 100% 走不通 | 报错带上入口 HTML + 同目录脚本清单 + 一条可照抄的 grep + 目标数值；模板改为**从场景表推出 DURATION**（`FK.timelineEnd()`），新增 `window.WINDOW_DURATION` 显式覆盖 |
| 16 | `page_meta` / `export_cues` 缺 `window.DURATION` 时报 float() 收到 NoneType | 看不出是「页面契约缺字段」 | 统一 `page_number()`：缺字段/非数字/非正数各有可操作报错 |
| 17 | `filmcheck` 的时长对账按单一语速 4.2 字/秒 | 模板片实测 5.2 字/秒的句子让估算偏短 5.2 s → 假 WARN「剧本与 timeline 差 5.23 s」；`pacing.lead` 也被当成「没写 lead」 | 改成语速区间 3.6–5.6（取 voicekit 校准与 stylekit 的 cps_band 交集）+ 按 `pacing > 顶层字段 > 默认` 的优先级读取 |
| 18 | `voicekit calibrate --only` 拼错声线名 | 静默变成空集合 → 打出「所有音色都合成失败（多半是没网）」，把配置错误伪装成网络错误 | 先点名校验，给出可照抄的可用清单，退出码 2 |
| 19 | `audio_similarity` 的相关系数对常量信号返回 0 | 「配乐渲染成静音」这种最严重回归反而判 PASS（0 <= 0.85）；D2「侧链让位」在侧链被删掉时也能过（guard 兜底被算作侧链效果） | 常量/静音信号返回 NaN 并在输出打印 n/a；测侧链时传 `guard_snr_db=0` 关掉兜底 |

| 20 | `--strict-stale` 把文档主推的**分步跑法**整个打死 | 修好 strict 之后暴露的：`stagewatch` 的 no-manifest 判据是「本 stage 的输入齐了」就报，而分步跑时这本来就是常态 → `--stage style` 之后再 `--stage tts --strict-stale` 必然 EXIT=1 | 判据改成「**本阶段自己的产物已经在 work/ 里**、而 manifest 没有本阶段记录」（产物在 = 有人跑过却没留痕）；同时把 `qa` 的 outputs 从 `gates.json` 换成 `qa/sheet.png`（gates.json 任何交付阶段都会写，不能当证据）；`--stage stills` 自动补跑 tts/layout 也补落 manifest |
| 21 | `engine=web` 的签核指纹漏了页面脚本 | v0.6 承诺「改了画面代码旧签核自动失效」，但 `content_hash` 只含剧本 + scenes.py + 引擎；web 引擎的画面逻辑在 `web/*.js`，改它旧签核仍然有效 | `content_hash(..., web_entry=)` 在 `engine=web` 时纳入入口页同目录的 `.js/.mjs/.html`（按名排序后逐个 sha1）；**pil 路线不参与**（实测 pil 哈希值与改前逐位一致，老项目签核不会无故失效） |
| 22 | `theme_overrides` 不参与主题体检 | `resolve_style` 体检的是**基础主题**，而 scenes 实际用 `plan[theme]`（基础 + overrides）→ 用 overrides 把 ink/bg 调成低对比度，体检照样 PASS，渲完才发现字幕看不清 | 改写为体检最终主题（实测：基础主题 lint 为空，最终主题报「ink 与背景对比度 1.09 < 7.0」） |
| 23 | `--engine web` 静默合并两套时间基准的 cue | `scenes.py` 的 `cues()` 按 PIL 时间轴生成，页面动画按页面时间轴；合并后音效可能响在错误的幕上 | 不静默：在 `st_cues` 里显式 WARN 并给出两条改法（走 PIL 路线，或把 cue 写进页面/film.json 并删掉钩子）。合并行为不变（它有文档依据） |
| 24 | `webengine` 的 ffmpeg stderr 管道死锁 | `stderr=PIPE` 却只在 `wait()` 之后才读，而 `stdin.write()` 是同步阻塞：编码器刷超 64 KB 就互等，整个渲染永久挂死 | stderr 落 `TemporaryFile()`（无缓冲上限），失败时读回错误文本 |
| 25 | `webengine snap --every` 传非正值会死循环 | `--every -1` 在开完浏览器后点数组无限追加（实测 40 s 不返回）；`--every 0` 被当成没写 | 必须为正数、`--times` 解析失败给中文错误，均退出码 2 |
| 26 | `qa_frames` 在 30 fps 成片上白跑一次全文件 `ffmpeg -i` | 兜底条件是 `fps == FPS_FALLBACK`，而 30 正是本项目最常见值 | 加 `fps_parsed` 标志，只在 ffprobe 没给全信息时回退（实测 `_probe` 子进程调用 2 → 1） |
| 27 | `qa_frames --expect-duration nan` 静默通过 | `abs(duration - nan) > 0.5` 恒为 False，传了预期时长但校验静默失效 | 非有限数字 → WARN「本次不做预期时长校验」 |
| 28 | `loudnorm` 拿 `-inf` 的测量值去编码 | 全静音/极短音频时 ffmpeg 给 `input_i=-inf`，塞进 `measured_*` 会被拒（`Value -inf ... out of range`），mux 直接失败 | 量不到有限测量值就返回 None（mux 打 WARN 跳过标准化，qa 的响度门禁照旧兜底） |
| 29 | 旁白录得太轻时，旁白优先/SNR 兜底**整体静默失效** | 活跃区为空 → `voice_snr` 返 NaN → 背景一点不压，日志也不说 | 检测到「有声音但到不了活跃区」时 WARN 并给出峰值 dBFS 与门限 |
| 30 | `estimate.py` 系统性偏乐观 15–20% | 29 s 片实测总 28.4 s，估算只给 17.5–24.8 s；分阶段错得更明显（qa 估 0.97 vs 实测 6.2–6.8，把 qa 算小 6 倍；并行按 jobs 线性折算，实测 2 进程只有 1.51×） | 用实测回填全部基准常量，新增 `PARALLEL_EFF` / `MUX_BASE_SEC` / `QA_BASE_SEC` / `CALIBRATION`（机型·日期·样本·逐 stage 实测值，人读输出与 `--json` 都带），无实测阶段给 ±30% 区间 |
| 31 | `score` 阶段对**任何** TypeError 都换签名重试 | scorekit 内部真报 TypeError 时，用户会看到「不接受任何一种已知签名」，照着这个方向白找；真实原因（内部参数为 None）被吞掉 | 只对 `unexpected keyword argument` 走签名兼容链；其它 TypeError 立刻报「内部报错」并带上本次签名 |
| 32 | `--stage all` 从不往 manifest 记 `style` | `_nm = "style" if stage == "style" else None`，而 `_stage_end(None)` 是空操作 → 跑完 all 之后 manifest 里**没有** style 这一行（实测两个独立目录都是 `tts,layout,cues,score,sfx,audio,frames,mux,qa`）；于是之后任何一次 `--stage style` 都会被判「产物在但没有记录」 | all 模式也记 style 的 manifest 行 |
| 33 | 分步跑 + `--strict-stale` 的两处误杀 | ① `--stage frames` 之后跑 `--stage mux --strict-stale` 必然 EXIT=1（mux 发现自己的输入 silent.mp4 变了，但这正是**本轮要重算的输入**）→「重跑上游再跑下游」这个标准动作在 strict 下永远走不通；② #32 带来的假 no-manifest | ① 把判定拆成三档：**本轮计划内**的输入变化打 `[待重算]`（不判红，前缀也换掉以免 CI 里 `grep '[stale]'` 误报）；**不在计划内、且产出它的上游阶段自己过硬问题**（递归一层、防环）仍硬报，并说明是哪个上游过时；其余保持原 `input-changed`。② 见 #32 |

### 顺手修掉的小项

- `scenes.py` 的 `_bg` 缓存键与 `--jobs` 子进程主题元组往返：补了「JSON 快照后重解风格」的注释与兜底。
- `voice_env` 的块数向上取整：极短音频的最后一段不再被丢掉。
- CI 注释里写错的 `29 条` 改正；`references/quality-gates.md` 的 `PASS 29` 改正；`references/web-engine.md` 的「24 项 + 一次真实浏览器」措辞歧义改正。
- `README.md` 的版本徽章 `0.6.0 > 0.7.2`；补 v0.7.0 / v0.7.1 版本史；补 `Node.js >= 20` 环境前提（与 `package.json engines` 对齐）。
- `docs/styles/demo-results.json`：README 的三行 demo 表按「v0.5 提交信息 + demo-results.json」两处独立证据校正为 88BPM/G、84BPM/F，并在表前注明**这是 v0.5 历史快照、片源脚本未随仓库分发、不可直接复现**（BPM/调性由内容指纹落桶，换一版正文就可能换桶）。
- `SKILL.md` 的 `<SKILL_DIR>/../../../tools/estimate.py` 是死路径（往上三级跑出包外），改为 `<REPO>/tools/estimate.py` 并新增 `<REPO>` 定义：`tools/` 与 `schemas/` 在包根、不在技能目录，quickstart 拷出来的工作目录也没有它们。
- `SKILL.md §13 升级须知` 补上 v0.5 → v0.7.2 的迁移动作（原来只写到 v0.4）。
- 文档里写了一个不存在的参数 `render.py --stage explain --json`（实测 unrecognized arguments），机读路径改为 `stagewatch.py --work work --json`。
- `package.json files` 补 `tools/selftest_noscipy.py`（CI 在用，用户复现「无 scipy 兜底」也需要它）。

### 自检：38 → 43 条

新增 4 条，每条都做过**可证伪性验证**（把对应修复回退 → 断言必须 FAIL）：

| # | 断言 | 回退后是否 FAIL |
|---|---|---|
| 39 | 音频边界：极短旁白不崩 / NaN·Inf 拒绝写盘 / 负起点与 seg=0 有守卫 | 是（移除 NaN 守卫 → FAIL） |
| 40 | QC 报告落点只有一个来源（--out 的目录） | 是（重新引入第二处拼接 → FAIL） |
| 41 | 空门禁账本不许写成「通过」 | 是（把 `if not items` 改回 false 分支 → FAIL） |
| 42 | 单阶段产物归属：不许把别的 stage 写的文件算成自己的（假 stale） | 是（恢复旧 STAGE_IO → FAIL） |
| 43 | `theme_overrides` 必须参与主题体检（否则能用 overrides 造出低对比度成片） | 是（改回只体检基础主题 → FAIL） |

另外把 `run()` 的 SKIP 判定从「精确等于 skip」改成「以 skip 开头」——
带理由的降级（例如 `skip（缺 render.py）`）以前会被记成 **PASS**，而这正是本版最想消灭的「skipped 冒充通过」。

### 实测（本机 Windows 11 / Python 3.12 / ffmpeg 9.0.2）

- `selfcheck`：**PASS 43 / FAIL 0 / SKIP 0**，7–11 s（跑 5 次，7.0–10.6 s）。
- `ci_check`：**PASS 12 / FAIL 0**。
- `sfxkit --selftest` 16/16；`scorekit --selftest` 21/21；`qa_frames --selftest` 22/22；`webengine --selftest` 24/24（含真实无头浏览器与跨会话字节一致）。
- 模板片 PIL 路线：`--stage all` EXIT=0，29.00 s / 1920x1080 / 30 fps / -16.5 LUFS / 真峰 -1.4 dBTP，门禁 pass 7 / fail 0 / skipped 1（skipped 是人工签核）。
- 中文路径 + 中文成片名（`中文工作区/成品/片子.mp4`）：EXIT=0，报告落在同一个交付目录里。
- `--jobs 2` 分块并行：2 段 29.00 s 成片；删掉一段后 `--resume` 只补那一段。
- `--engine web`：`WINDOW_DURATION` 覆盖到 29.011 后能出片（72 s 渲染）。
- `tools/audio_similarity.py --strict`：A/B/C/D 四组全 PASS（D 组 SNR 12.9 dB、侧链让位 6.0 dB）。

### 已知限制（本版没做，写下来别装看不见）

- `--engine web` 与仓库自带的 `scenes.py` 混用：`scenes.py` 的 `cues()` 按 PIL 时间轴发 cue，而页面按自己的时间轴发事件。
  本版不再把这种跨基准配对算成「同步超差」（会显式报「跨基准未对照 N 条」），但**默认模板片仍不能直接用 --engine web 出片**——
  `assets/web/film.js` 是 12 秒 3 幕的独立演示页，出长片必须自己重写场景。这条是设计边界，不是 bug，但之前文档没写清楚。
- 跨平台换行：仓库没有 `.gitattributes`，`core.autocrlf` 在不同机器上不一样，而 `gates.content_hash()` 与
  `stagewatch._fp()` 都按字节算 SHA-1 → 同一份剧本在 LF/CRLF 两种 checkout 上内容指纹不同（旧签核会「内容已变」、`--stage explain` 会假 stale）。
  修法很简单（`* text=auto eol=lf` + `*.png binary`），但它会让**所有已存在的内容指纹一次性变化**，必须单独提交并告知用户重签，所以不在本版混进来。
- `estimate.py` 的耗时模型仍是经验公式：核心常量来自 29.011 s 模板片 + 58 s 变体、`--jobs 1/2`、PIL 路线；  web 引擎与 `--jobs 8–12` 的并行效率仍是外推（`PARALLEL_EFF` 用线性模型），389 s 只有外推锚点。`--json` 里带 `calibration` 字段说明基准来源，换机请重测后回填。- `stagewatch` 对 >8 MB 的文件走 `size+mtime(秒)` 快路径：同一秒内、同尺寸的外部修改会漏检（模块 docstring 早已写明这个取舍，`audio.wav` / `silent.mp4` 恰在这个区间）。- `manifest.json` 没有 stage 级「完成」标记：跑到一半被 kill 与从未跑过在时间轴上无法区分（靠 `output-missing` 与 `_part_` 半成品前缀兜底）。- 被**外部工具**截断的分块，头部 `nb_frames` 仍写着完整值，只有 `-count_frames` 能查出来（实测 390 帧的块要 3.5 s，长片几十块会让每次 `--resume` 多几分钟）；这类残块仍靠拼接后时长校验兜底。- `gates.content_hash` 的 web 资产指纹只看入口页**同目录**的 `.js/.mjs/.html`，不解析 HTML 里的 `<script src>`、不递归子目录。- `qa_frames` 的 `loudness_curve` / `sample_frames` 会把整段音频/整片帧读进内存（`sample_frames` 的 docstring 已警告 389 s ≈ 670 MB，并给了流式替代路径）。- 单跑 `--stage style` 也会写 `work/gates.json`（它在交付阶段清单里），共享同一个 `--work` 的协作场景要留意。- `--stage explain` 是只读查询，不写账本——所以 `--strict-stale --stage explain` 只改退出码，不在 QC 报告留痕。- `filmcheck` 没有 `--work` 参数：`--work` 指到非常规位置时会静默跳过时长对账（不报错）。
- `--stage all` 时 10 个 stage 全在「本轮计划」里，所以 all 内部「本阶段输入变了」一律是 `[待重算]` 提示（这正是 all 的语义：它本来就会把每一步重算一遍）。想看硬 stale 请用单 stage 跑或 `--stage explain`。
- `stagewatch.py` 单独跑时拿不到「本轮计划」，`pending` 默认为空 —— `python stagewatch.py --json` 会把 all 模式下的「待重算」如实报成 `input-changed`（`kind` 不同、不判红）。CI 若直接消费该 JSON，要留意这个差异。

### 升级须知（v0.7.1 → v0.7.2）

1. **QC 报告的位置变了**：`QC-REPORT.md` 现在只落在 `--out` 的目录下（默认还是 `out/`，行为不变；`--out deliver/film.mp4` 时落在 `deliver/QC-REPORT.md`）。以前 accept 会额外往 work 的兄弟目录 `out/` 写一份，那一份不再产生。
2. **`--strict-stale` 现在真的会让命令失败**（退出码 1）。如果你在脚本里带着它跑、且习惯忽略退出码，会开始看到中断。这是修正，不是回归；要放行请显式加 `--allow-stale`（会记进 QC 报告）。
3. **`--engine web` 需要对齐页面时长**：模板页改成从场景表推导 DURATION，要出不同于场景表总长的片子，请在 `index.html` 里写 `window.WINDOW_DURATION = 秒数`。
4. **`theme_overrides` 的颜色可以写 hex 了**（`"#ff8a3d"`），也可以继续写 `[255,138,61]`；类型不对会在 `--stage style` 阶段就报错，而不是渲染到一半崩。
5. 自检条数 38 → **43**；如果你有脚本 grep 自检输出的「PASS 38」，需要跟着改。
6. **`--strict-gates` 在单 stage 上也生效了**：以前只有 `all`/`qa` 这类收尾路径会按账本判失败，现在任何 stage 收尾都统一判定。所以 `--stage layout --strict-gates` 如果账本里有 skipped 条目，会返回非 0（这是「同一套语义」的必然结果，如果你依赖旧行为需要显式去掉这个参数）。
7. 分步跑（`--stage style` → `tts` → `layout` …）现在可以安全地带 `--strict-stale`：旧版会把「输入齐了」误判成「交接了别人的 work 目录」。
## 0.7.1 — 旁白优先：让观众听清字，BGM 与音效退回"可选层"

> 用户的要求很直接：「视频以旁白为主，BGM 和其它音效可有可无，至少不能影响旁白的清晰度」。
> 0.7.0 解决的是"声音都一样"，这一版解决的是"声音不能抢戏"。

### 修了什么

| 项 | 0.7.0 及以前 | 0.7.1 |
|---|---|---|
| 配乐基线 | `music.gain_db=-1.5`：背景只比台词低 1.5 dB | **-12**：人声明显压住背景 |
| 旁白侧链 | 无 | 有人声处再压配乐 **6 dB**、音效 **3 dB**；间隙自动恢复（包络 10 ms 块，起音快释放慢） |
| 旁白自身 | `voice_gain=1.0` | 不变，且**不被任何侧链影响**（旁白优先 ≠ 压人声） |
| **SNR 兜底** | 无 | 混音后实测人声活跃区的人声/背景差，**不足 12 dB 自动补压背景**（最多 30 dB，只动背景） |
| 失败模式 | "代码不测量也不保证"，靠回听 | selfcheck 35/36/37/38 + `audio_similarity.py --strict` D 组硬断言 |

- 新 API：`filmkit.voice_env()`（台词活跃度包络）、`filmkit.duck_voice()`（旁白侧链压缩）、
  `filmkit.voice_snr()`（人声活跃区 SNR）、`filmkit.guard_snr()`（不足就补压的判定）。
- `mix_film` 新增参数：`voice_duck_db=6.0` / `voice_duck_sfx_db=3.0` / `voice_thresh_db=-42` / `voice_floor_db=-60`。
- `film.json` 的 `music` 新增上述四个键（显式 0 = 关闭），模板已写默认值。
- 模板 `film.json` 的 `music.gain_db` 从 `-1.5` 改为 `-12`，`duck_db` 3 → 4。

### 实测

- **真实素材对照**（edge-tts 真旁白 + scorekit 真配乐，22 s）：
  旧混音（配乐 -1.5、无侧链、无兜底）**人声活跃区 SNR = -4.2 dB**——背景比台词还响，正是"听不清"的根源；
  新混音（-12 + 侧链 6 dB + 12 dB 兜底）**SNR = 12.0 dB**。
- `--strict` D 组（真实配乐素材）：**12.9 dB**，旁白处背景额外让位 6.0 dB，间隙背景回到基线。
- `selfcheck` **34 → 38**：新增「35 旁白优先（让位与恢复）」「36 旁白优先默认值（配乐 -12 + 侧链）」
  「37 旁白清晰度 SNR 兜底」「38 无旁白时混音不受影响」。
- 同时修了 selfcheck 第 24 条：原来断言"外部配乐峰值 > 0.3"（绝对阈值），配乐基线降到 -12 后误报；
  改为"比 off 时明显变大"的相对断言——**绝对阈值会被调参牵着走**，这是本版顺手记下的教训。

### 已知限制

- 侧链是"按人声包络整体压背景"，不是频谱避让。旁白与配乐在 1–3 kHz 重叠时，仍靠 12 dB 电平差与人声专注度；
  想更干净可给配乐加一段 1–3 kHz 的 EQ 挖空（本版没做，属于"可选增强"）。
- `voice_duck_db` 压太深会让音乐在每句之间"一抽一抽"；默认 6 dB 是听感与安全的折中，可按片子调 4–8。
- SNR 兜底是**按整片统一补压背景**，不是逐句动态：如果某一句的背景特别响、别处正常，兜底会整体压一次；
  逐句动态压需要更细的包络（本版没做）。补压超过 18 dB 会打印提示，通常意味着该调低 `music.gain_db`。

## 0.7.0 — 声音也要"一片一样"：配乐变奏、音效内容化、片内分离

> 起因：v0.5 解决了"每部片的风格都差不多"，但同一风格下的**配乐仍像同一首**、
> **音效逐样本相同**、**片内配乐和音效像同一套**。用户的原话是
> 「生成的视频为啥背景音乐和音效都差不多」。
> 本版不动画风与旁白，只把音频三件事做成"随内容变化、片内可分"。

### 实测证据（改造前，`tools/audio_similarity.py`）

| 对照 | corr / 结果 | 含义 |
|---|---|---|
| 同风格·同 bpm·同调，只换内容指纹 | **0.966** | 指纹只改 seed，和弦/动机/鼓型不变 → 听感同一首 |
| 换风格 | 0.534 | 差异几乎全由风格承担 |
| 同 cue 序列跨片渲染 | **逐样本相同** | 音效 seed = `seed_base + i`，与内容无关 |
| 提示音音高 | 硬编码 D 小调五声 | 配乐换到 C/G/Am 后提示音"跑调"或同调过强 |
| duck 默认 | 3.0 dB（2.0–4.5 分风格） | 段落过门时配乐与音效几乎等高 |

### 修法（三路并行，契约见 `references/audio-variation.md`）

| 层 | 改法 |
|---|---|
| 配乐和声 | 内容指纹参与**每两小节一次的稳定和弦替换**（不干扰乐句末/片尾规则） |
| 配乐进行 | 指纹在风格自带的 calm/body/drive 三套进行里选一档（同风格素材，只换功能顺序） |
| 配乐动机 | 指纹对级数做 **±1 稳定偏移**（节奏不变，问句/答句独立派生；跨主音带八度修正） |
| 配乐鼓型 | 指纹加 ghost kick + clap ±0.5 拍 |
| 出片接线 | `render.py` 的 `st_score` 把 `fingerprint.full` 传进 `scorekit.render()`（legacy 不传，四级 TypeError 回退保旧 scorekit 可用） |
| 音效 seed | `content_seed(base, style, content_fp, recipe, t)`（filmkit / sfxkit 两侧逐字同公式） |
| 提示音调性 | `in_key(freq, key)`：key=None 保持 v0.6 逐样本行为；给调名则跟随配乐 |
| 提示点生成 | `assets/scenes.py` 的 `cues()` 按 kind 出不同音效设计（hook/body/quote/outro），条目音高由文本派生 |
| 模板 cue | `assets/film.json` 去固定化 + `sfx.content_seed` 开关 |
| 段落边界 | 边界前 2.2 s 内的 whoosh/riser 自动 -3 dB（不撞配乐过门） |
| duck | 按风格加深（mono 3.0 / lo-fi·magazine 3.5 / 默认 4.0 / cinema·epic 5.5） |

### 验收（改造后，`python tools/audio_similarity.py --strict`）

| 指标 | 改前 | 目标 | 实测 |
|---|---|---|---|
| A 同风格换指纹 corr | 0.966 | ≤ 0.85 | **0.645** |
| A 换风格 corr | 0.534 | ≤ 0.52 | **0.511** |
| B legacy 逐样本相同 | True | True（必须） | True |
| B 不同内容指纹 | 逐样本相同 | 必须可区分 | 已不同（逐样本 False） |
| B 同内容指纹可复现 | True | True | True |
| C duck 默认 | 3.0 | ≥ 3.5 | 4.0 |

**验收命令与结论**（本机实测，2026-11-09）：

```bash
python tools/audio_similarity.py --strict   # STRICT PASS（A/B/C 三组）
python skills/video-studio/scripts/selfcheck.py    # PASS 34 / FAIL 0 / SKIP 0
python skills/video-studio/scripts/scorekit.py --selftest   # 21/21 PASS
python skills/video-studio/scripts/sfxkit.py --selftest     # 16/16 PASS
```

配乐变奏的实测 `variation`（20 s / tech-deep / 110 BPM / content-a）：`{"chord_swaps": 4,
"motif_shifts": 4, "drum_ghosts": 6}`；同一剧本换 content-b 得到 `{"chord_swaps": 3,
"motif_shifts": 4, "drum_ghosts": 7}` —— 三处结构变奏都在随内容变化，不是只改了 seed。
真实出片链路（`--stage score`）里 `work/score.json` 也能看到这个字段，可直接审计。

### 门禁与回归

- `selfcheck` 32 → 34：新增「33 音效跨片可区分（内容派生 seed + legacy 逐样本兼容）」
  「34 配乐/音效片内分离（duck 加深）」。
- `tools/audio_similarity.py` 新增 `--strict`：把 A/B/C 三组阈值变成可执行的验收，失败 exit 1。
- legacy（不写 `style` 字段 / `sfx.content_seed: false`）逐样本不变：selfcheck 20/26/33 三条守着。

### 已知限制

- **同风格不同指纹有约 1/3 概率落到同一和弦进行档位**：此时两段配乐 corr≈0.93（仍有七和弦色彩与鼓型 ghost 的差别，但听感更接近）。想再降需要"每段独立选档"，会削弱片内连贯性，本轮不做。固定验收的 content-a/content-b 落在不同档。
- `fixture` 级别的验收脚本 `tools/audio_similarity.py` 用固定指纹串（content-a/b），真实剧本走的是 sha1 指纹，分布一致但不是同一组样本。
- 音效"跨片可区分"在**同一组 cue 序列**上只保证逐样本不同（corr 仍可能 0.9 量级，因为 cue 时间点相同）；真正的差异来自 `scenes.py` 的 `cues()` 按 kind 与文本生成不同序列。

### 升级须知（v0.6 → v0.7）

1. 老项目照旧能跑：不写新字段 = v0.6 行为（配乐逐样本一致、音效 seed 位置派生）。
2. 想让配乐/音效随内容变化：保持 `style: auto`（已是默认），**不要**写死 `music.seed`/关掉 `seed_from_content`。
3. 想让提示点更丰富：把音效写进 `scenes.py` 的 `cues()`（模板已按 kind 生成），`film.json` 的 `sfx.cues` 只留少量固定重击。
4. 改音频代码后跑 `python tools/audio_similarity.py --strict`（约 1–2 分钟），它比"听起来差不多"可靠。

## 0.6.0 — 交付可信化：让"我查过了 / 我签过了 / 改一句要重跑什么"都能拿证据

> 这一版不加生成能力，加的是**可追责性**。起因是一次对照：把本项目与另一个成熟插件
> （本地 ComfyUI 短剧工作室）逐项对比，发现对方的执行层本机完全跑不动，
> 但它的**编排层**——"人怎么被叫住""改一句要重跑什么""这笔账记在哪"——写得极细，
> 而这三件事在本项目里全是散文承诺。
> 对照后确认了五处"文档承诺了、代码没做"，本版全部补上并补了回归断言。

### 修掉的五处「承诺 vs 实际」

| 现象 | 根因 | 修法 |
|---|---|---|
| `out/QC-REPORT.md` 在 G6 交付清单里被点名，**全仓 grep 只有那一处命中，没有任何代码写它** | 质检结论只活在 stdout | 新增 `gates.py` 门禁账本 + 报告渲染，`--stage qa` / `--stage all` 收尾自动写 |
| "先确认风格""亲眼看 3 张静帧"全是散文，**换会话就无法证明看过哪一版** | 没有签核账本 | `--stage accept --gate style\|stills\|facts\|release` 写 `work/signoff.json`，绑内容指纹 |
| 除了 `frames` 的分块指纹，**其余 stage 全裸奔**：改 `style` 后 audio 仍读旧 `music.wav`、改 `hold` 后 frames 仍用旧 `cues.json`，且都不报错 | 只修过一个点 | 新增 `stagewatch.py`：每 stage 记输入/输出指纹，`--stage explain` 报过时 + 给最小重跑命令 |
| `SUB_MAX_CHARS = 24` 定义后**零引用**（SKILL `4 自己承认"别指望它拦你"） | 常量接了没人调 | 由 `filmcheck` 与报告矩阵接管超长字幕/契约类判据（见下） |
| `film.json` 未知键**静默忽略**：`hold→holds` / `kind` 拼错 / `cues[].at→time` 全都"跑得通但效果没了" | 只有 Python traceback 兜底 | 新增 `schemas/film.schema.json` + `filmcheck.py`（未知键给"是不是想写 X"），接进 `ci_check` 第 12 项 |

### 修掉一个**已发布版本里的功能性 bug**

`--jobs >1` 的并行渲染**一直是崩的**——而 SKILL/README 都在教用户用它。

- **形状**：worker 从 `work/_script_snapshot.json` 读剧本，JSON 把主题色的 `(r,g,b)` 元组变成 `list`；
  `scenes._bg()` 拿 `th["bg"]` 当缓存键 → `TypeError: unhashable type: "list"`。
- **为什么一直没被发现**：默认 `--jobs 1` 在父进程内渲染，不经过快照反序列化，所以单进程永远正常。
- **修法**（根因 + 防御）：worker 反序列化后**按剧本重解风格**（纯函数，拿回元组，也保证父子主题逐字段一致）；
  `scenes.py` 的 `_bg` 缓存键加 `_hashable()` 冻结兜底（它是用户会拷走改的模板）。
- **回归**：`selfcheck` 第 32 条断言"JSON 往返后重解必须回到 tuple"，并验 `_hashable` 可哈希。

### 新增

- **`scripts/gates.py`（约 440 行，纯标准库）**：`GateLedger`（pass / fail / skipped 三档）、
  `out/QC-REPORT.md` 渲染（gate matrix + 实测值 + 签核 + 耗时台账 + 结论话术）、
  `signoff` 读写与内容指纹校验、`append_cost` / `read_cost` 耗时台账、`atomic_write_json`。
- **`scripts/stagewatch.py`（约 260 行）**：`STAGE_IO` 依赖表、指纹（小文件 sha1 / >8 MB 走 size+mtime）、
  快照、`check` / `explain` / `report`。
- **`scripts/filmcheck.py`（656 行）** + **`schemas/film.schema.json`（528 行）**：draft-07 子集手写校验，
  未知键 WARN 带拼写建议、枚举/范围 ERROR、跨字段（cue 引用的 `l0x` 必须存在、hold+语音预估与 timeline 对账）。
  `style` 枚举从 `stylekit.STYLE_IDS` **单向读取，不复制**；stylekit 缺失时降级 WARN 不报错。
- **`tools/estimate.py`（578 行，纯标准库）**：开渲前算帧数 / 各阶段耗时 / 磁盘峰值 / 分块建议，
  `--json` 可机读。基准常量集中在文件顶部，换机请重测回填。
- **`references/change-impact.md`**：改了 `text` / `sub` / `hold` / `kind` / `style` / `scenes.py` / `crf` / `engine`
  分别失效什么、最小重跑什么、成本量级，外加三个真实犯过的错误做法。

### 命令面变化（全部向后兼容，老项目不用改）

| 新增 | 作用 |
|---|---|
| `--stage accept --gate <闸> [--note] [--by]` | 人工签核一道闸（`style / stills / facts / release`） |
| `--stage explain [--json]` | 哪些阶段过时了、为什么、最小重跑命令 |
| `--strict-gates` | 把 `skipped` 升级为失败（对齐 `QA_REQUIRE_SYNC` 语义） |
| `--strict-stale` / `--allow-stale` | 阶段过时：失败 / 显式放行（放行会留痕） |
| `--no-gate` | 跳过签核检查（**会在 QC 报告里留痕，不算通过**） |
| `--cost` | 每个 stage 往 `work/cost.jsonl` 记一行实测墙钟 |

### 门禁与回归

- **selfcheck 29 → 32**：新增「30 门禁账本与签核」「31 阶段新鲜度守卫」「32 并行渲染主题序列化」。
- **三个变异测试确认断言真的会失败**（不是橡皮图章）：
  把 `skipped` 当通过 → 第 30 条红；签核不绑指纹 → 第 30 条红；`stagewatch` 永不报过时 → 第 31 条红。
- **ci_check 11 → 12**：新增「film.json 契约」，直接调 `filmcheck.py`（校验规则只留一份，不在 CI 里重写）。
- 依赖白名单补 `gates / stagewatch / filmcheck`（同目录本地模块，不是三方依赖）。

### 实测（本机，2026-11-09）

- 模板片全链 `--stage all --jobs 2 --cost`：**门禁 pass 7 / fail 0 / skipped 1**（skipped = 人工签核未做），
  `work/manifest.json` 记录 9 个阶段，`--stage explain` 干净，`out/QC-REPORT.md` 正常生成。
- `--jobs 2` 修复前后：修前 `TypeError: unhashable type: "list"` 直接崩；修后 870 帧两段并行正常出片。
- `python selfcheck.py` → PASS 32 / FAIL 0 / SKIP 0；`python tools/ci_check.py` → PASS 12 / FAIL 0。

### 已知限制

1. `estimate.py` 是**预演**不是实测：没有 `work/timeline.json` 时按 4.2 字/秒粗估（±10–20%），
   `layout/cues/audio/sfx` 四行是经验模型；`--jobs` 按 12 核封顶线性折算。
2. `stagewatch` 的大文件（>8 MB）走 size+mtime 快路径，**内容变了但大小与 mtime 都没变**的情况查不出
   （代价考量：1080p 的 `audio.wav` 每 stage 算 sha1 会让 QA 慢一倍）。
3. `filmcheck` 的 cue `type` 不校验 sfxkit 配方名（配方表会演进，硬编码会误杀），
   timeline 对账是启发式，只 WARN。
4. 签核的证据检查是**"产物存在"级别**（如 `stills` 要求 `work/qa/sheet.png`），
   无法证明人真的看了——本会话拿不到会话记录钩子，退化方案到此为止。
5. `ffmpeg -version` 只能证明"能跑"，不能证明有 `xfade` / `drawtext`；
   缓解是把来源写进 `ffmpeg_source()` 并在探测顺序里把便携/WinGet 排到 PATH 之前。

### 升级须知（v0.5 → v0.6）

1. **必需**多拷两个文件：`scripts/gates.py`、`scripts/stagewatch.py`——
   `render.py` 直接 import 它们，少一个就是 `ModuleNotFoundError`。
2. 老项目照旧能跑：不写新字段、不加新开关 = v0.5 行为。首次跑会多出
   `work/manifest.json` / `work/gates.json` / `out/QC-REPORT.md`，都是新增文件。
3. `--stage qa` 的退出码语义不变（仍按 error 判定）；只有显式加 `--strict-gates` 才会因 `skipped` 失败。
4. 想用长片并行：现在可以真的用 `--stage frames --jobs 4` 了（修之前会崩）。

## 0.5.1 — 修 CI：selfcheck 第 29 条把"系统装了几族字体"当成产品缺陷

> 症状：`skill selfcheck (Linux)` 红，Windows 的 repo check 绿。
> 根因：新增的 case 29 断言"四个字体族量出来的宽度必须不同"，但 GitHub 的 ubuntu runner
> 只装 `fonts-noto-cjk`，没有雅黑/宋体/楷体 —— 四个族全部回退到同一个 `NotoSansCJK-Bold.ttc`，
> 宽度当然一样。**断言写死了本机的字体环境**，产品代码本身没问题。

### 修法

把 case 29 拆成两层，各验各的：

| 层 | 验什么 | 依赖环境吗 |
|---|---|---|
| 机制（必过） | 字体缓存键必须按 family 分键（否则 wrap 与绘制会用不同字体，文字溢出安全区） | 不依赖 |
| 语义（有条件） | 仅当系统**真的解析出 ≥2 个字体文件**时，才要求"宽度必须不同" | 依赖 |

单族系统（CI 的 fonts-noto-cjk、极简 Linux 容器）会打印
`4 个字体族 / 单族回退（NotoSansCJK-Bold.ttc）/ 只验缓存分键`，**跳过宽度比较而不是判失败**。

### 验证

- 在本机把 `os.path.exists` 换成"Linux 视角"（Windows 字体 -> False，Noto -> True）复现：
  修前 `FAIL 29`，修后 `29/29 PASS`；本机原生环境同样 `29/29 PASS`。
- **变异测试**（防止新断言变成"永远为真"）：故意把 `font()` 的缓存键改成 `(size, weight)`
  （丢掉 family），case 29 必须失败 —— 实测报 `字体缓存键没带 family（换族会串味）`，说明门禁仍在。
- CI 后续 4 个 selftest（sfxkit 16、scorekit 21、qa_frames 22、无 scipy 兜底）本地逐个复跑全绿。

## 0.5.0 — 风格包：让每部片的画风 / 配乐 / 旁白都不一样

> 这一版解决的是**同质化**，不是加功能。用户的原话：
> 「背景音乐风格都差不多、旁白声音都差不多、整体画风也差不多，希望随内容变化，生动活泼不死板。」
>
> 根因不是"参数不够多"，而是**身份参数全是模块级常量**：画风锁死在 scenes.py 的 THEME、
> 配乐锁死在 scorekit 的 Dm/120、旁白锁死在 render.py 的单个 voice，而 SKILL.md 教的流程
> 是"拷模板 -> 只改 lines[].text" —— 内容换了，气质不可能换。

### 新增：风格包（style packs）

| 层 | 之前 | 现在 |
|---|---|---|
| 画风 | 深蓝底 + 橙，3 个写死的绘制函数 | 8 套主题（8 组配色/材质/字体族/版式/HUD）+ 3 种版式骨架 |
| 配乐 | Dm / 120BPM / 3 套进行 / 固定动机 | 8 套配乐风格（调池/BPM 梯度/进行/动机/配器/鼓型/空间）+ 大调与七和弦 |
| 旁白 | 全片一个 voice/rate/pitch | 9 个 persona × 6 档 tone，按 kind 与文本规则自动切换 |
| 节奏 | 全局 lead/tail/min_dur | 每个风格一套 pacing，逐句可覆盖 |

- **一个 style id 同时决定三者**（不允许各配各的，否则会"极简黑白画面 + 史诗管弦"）。
  内置 `tech-deep / magazine / paper / vivid / mono / cinema / lo-fi / epic`。
- `"style": "auto"` 按内容自动选：关键词命中即锁定，零命中按指纹稳定落桶。
- **三级内容指纹**（full/tempo/style）：改一个错别字不会换整首曲子，换一部片三个都变。
- 片内也有变化：版式按章节轮换、镜头缓推、入场位移、配器渐入渐出、主奏轮换、语气档切换。

### 新增文件

- `scripts/stylekit.py`（909 行，纯标准库）：8 套主题 + 8 套风格包 + 内容指纹 + 对比度门禁 + CLI。
- `scripts/voicekit.py`（872 行）：9 个 persona + 6 档 tone + 逐句 voice_plan + 实测响度校准。
- `references/style-packs.md`：字段表、指纹规则、加第 9 套风格、常见误用。

### 修掉的两个静默 bug

| 现象 | 根因 | 修法 |
|---|---|---|
| 把 `trim_silence` 改成 false，旁白仍是被裁过的 | 缓存 key `sha1(text|voice|rate|pitch)` 不含 trim，旧 meta 的 trimmed=True 仍命中 | 升 v2 key（含 volume/trim/trim_db）；v1 key 保留给老缓存 |
| `voice_gain` 一调就偏（1.2 变成 1.44） | 在 `_voice_track` 和 `mix_film` 里**各乘一次** | 全局增益只在 mix_film 乘一次；逐句 gain 只在 voice bus 乘一次 |

### 门禁与回归

- **新增对比度门禁**：`stylekit.theme_lint()` 在 `--stage style` 就拦
  （ink≥7 / muted≥4.5 / dim≥3 / accent≥4.5 / bg-bg2 亮度差≥0.002）。
  8 套主题全部实测通过；v0.4 全仓 `grep 对比度` 是 0 处命中。
- **selfcheck 24 → 29 条**：新增风格层一致性、legacy 精确兼容、指纹确定性、声线计划、
  字体族与主题字幕 5 条。
- **legacy 逐字节兼容**（实测，不是承诺）：`scorekit.render(style=None)` 的 PCM sha256
  与 v0.4 完全一致（两个用例：12s 无锚点 + 10s 带锚点）；`assets/scenes.py` 的 hook/body/outro
  三帧 sha256 与 v0.4 一致；没问题就是没问题，不是"应该一样"。
- **性能**：styled 配乐比 legacy 慢 2–3 倍（24s 约 5.2s、60s 约 15–25s），仍在原预算内。

### 升级须知（v0.4 -> v0.5）

1. **老项目不用改**：film.json 里没有 `style` 字段就自动走 legacy，配乐逐样本一致。
2. 想用新特性：加 `"style": "auto"`（或一个风格 id）；模板 film.json 已经是 auto。
3. 新工作目录要多拷两个文件：`scripts/stylekit.py`（必需）、`scripts/voicekit.py`（可选）。
4. `--stage` 多了一个 `style`，且 `all` 的顺序变成 `style -> tts -> ...`（style 必须先跑，它决定声线）。
5. 改过 `trim_silence`/`voice_gain` 的项目，第一次跑会重新合成 TTS（key 变了），属预期。

## 0.4.0

> 这一版不是加功能，而是**修"门禁看着干净、其实没在查"**。上一版（0.3.0）把四条质检腿都补齐了，
> 但复盘时发现其中三处在**默认配置下根本不会失败**——这比没有门禁更危险。
> 同时把仓库从"一个人本机能跑"提升到"任何人都能验"：仓库级体检、CI、依赖清单、打包卫生。

### 修掉的静默失效（每一条都先复现、再修、再写回归断言）

| 现象 | 根因 | 修法 |
|---|---|---|
| 改完台词 `--resume` 拼出的片子**画面和旁白对不上**，且时长门禁照样通过 | 分块只按"文件存在"skip，不校验时间轴/场景/编码参数是否变过 | `work/segments/_plan.json` 存计划指纹（timeline+scenes.py sha1+剧本 sha1+crf/preset/chunk）；指纹不符时**拒绝拼接**并提示删目录。实测旧代码在 t=10 s 处有 27305 个像素差异却 EXIT=0 |
| 把 `music.mode` 改成 `off`，**旧配乐还在响** | `st_audio` 无条件读 `work/music.wav`；`st_score` 甚至打印"沿用已有 music.wav" | 新增 `K.music_plan()` 统一判定 8 种来源（score/file/bed/off/none/missing-file/missing-bpm/unknown-mode），score 与 audio 共用；off 时既不读也不删 |
| PIL 路线 `sync: []` 看着"零音画差"，其实**一条都没在查** | 同步门禁依赖页面导出的 `events`，PIL 路线没有 | cue 支持 `visual_at` 锚点自校验 + `QA_REQUIRE_SYNC=1` 把"没查"升级为 error + `sync_info.judged` 暴露查了几条 |
| 自带模板片报 4 段"亮度长时间无变化"，画面其实一直在动 | 判据用全帧平均亮度，对局部动画天生不敏感 | 换成"最活跃 8×8 块在 0.5 s 内的漂移"，阈值 1.5 级灰度；模板片 4 段 → 0 段，合成"真冻结 6 s"仍能报出 |
| Windows 管道里 `render.py \| tee` 的中文全是乱码 | stdout 在非 tty 时是 GBK，且 render/selfcheck 没有像其它模块那样切 UTF-8 | `_setup_stdio()`：仅非 tty 时 reconfigure 到 UTF-8，真控制台保持系统编码 |
| 跑一次 `--stage qa` 就在仓库里留一个 250 KB 的 `_dec_tmp.png` | 锐度比的解码帧写到了 cwd | 写进系统临时目录 |
| 锐度比偶尔把"不同时刻的参考帧"拿来比 | 部分参考帧渲染失败时仍用 `refs[0]` | 参考帧按时刻配对，并补 `_total` 与 frames 阶段一致 |

### 新增的"会失败"（不是新玩具）

- **浏览器确定性开关**：`--deterministic` / `WEBENGINE_DETERMINISTIC=1`。实测默认参数下
  **同一会话内**字节一致、**跨会话**有 ≤4 像素 ±1 级抗锯齿差异；开关打开后 8/8 会话字节一致，
  代价约 +22%/帧。文档相应从"同帧两次截图 byte 完全一致"改成带条件的说法。
- **`open_page` 契约检查**：缺 `window.ready` / `renderFrame` 时不再是裸 Playwright 超时，
  而是带上页面异常、控制台错误与契约快照的可操作报错。
- **`qa_text` 契约修正**：`frames` 字段改为真实采样帧数（原来放的是累计文本实例数），
  另加 `texts`；CLI `textqa` 对"重叠/出画/一闪而过/从没露面"四类都 `exit 1`（原来只看前两类）。
- **sfxkit 参数健壮性**：枚举值写错从"一个硬崩、一个静默"统一成明确报错（`_enum()`：
  `wind(env)` / `ui_blip(kind)` / `text_stream(voice)` / `whoosh(direction)` / `riser(end)` /
  `knock_wood(door)` / `metal_hit(obj)` 全部收口）；`sub_drop(start_hz=0)`、负/非整数 seed、
  `relay_click(gap<0)`、`typing_at(times` 含负数/NaN`)`、未知 `room` 都从裸
  `ZeroDivisionError`/`KeyError`/静默哑音改成可读 `ValueError`。
- **无 scipy 的性能门禁分档**（`PERF_BUDGET_SCIPY=1.5` / `PERF_BUDGET_FALLBACK=3.5`）：
  两条实现路径**不共用同一个数字**，自检输出里明写"当前无 scipy，按 fallback 预算判定；
  装 scipy 可加速并回到 1.5 s"——修掉"没装可选件 = 自检失败"这个假红灯，但没有偷偷放宽。
- **`film.json` 前置校验**：坏 JSON / `lines` 为空 / id 重复 / bpm 非法 / music·sfx·web 类型错，
  全部给一句能照着改的错，而不是 Python traceback；顶层加 `except` 兜底（`RENDER_DEBUG=1` 看栈）。

### 仓库工程化

- **`tools/ci_check.py`（9 项，不需要 ffmpeg/字体/网络）**：py 语法、`node --check`、JSON、
  SKILL.md frontmatter、三方依赖白名单、`npm pack` 打包卫生、文档路径引用、Python 3.9 语法、单文件体积。
- **`.github/workflows/ci.yml`**：`repo` job 在 ubuntu+windows 跑 ci_check；`skill` job 在 ubuntu
  装 ffmpeg + `fonts-noto-cjk` 后跑 `selfcheck.py` 与可选模块 selftest。
- **`skills/video-studio/requirements.txt`**：依赖分"必需 / 强烈建议 / 可选"三档并写明缺了会怎样。
- **打包卫生**：`files` 增加 `!skills/**/__pycache__` 与 `!skills/**/*.pyc`；补 `publishConfig.access`、
  `engines.node`、`homepage`、`bugs`。实测修前包内混入 `__pycache__`（922 KB），修后 431 KB / 35 文件。
- **插件入口不再用静态 `import` 引可选 peer**：改成 `apply` 内按需 `import`，缺依赖时只降级
  （不挂载 bundled 技能根）并打一条能照着做的日志，不让整行插件加载失败。

### selfcheck：23 条 → 24 条

新增第 24 条「配乐来源判定」：11 条 `music_plan` 断言 + 真跑一次 `st_audio` 验峰值
（`mode=off` 混音峰值 0.000 / `mode=file` 0.673）。模块自测同步扩到：
sfxkit 16、scorekit 17、qa_frames 22、webengine 24。

### 文档

- SKILL.md：`--stage qa`"零写入"改为"只读输入、只写 `work/qa/`"；分块目录 `work/segments/` 与
  默认 chunk 计算方式写清；新增"PIL 路线的同步门禁怎么真的生效"与"画面长时间静止"判据；
  硬约束补确定性模式；实测表修正"同帧 byte 完全一致"的适用条件。
- references/frame-qa.md 新增 §2.4b（静止判据实测分布与调阈值方法）、§2.5 补 v0.4 两条补救；
  web-engine.md 修掉指向不存在的 `assets/web/fonts/`；pitfalls.md 的分块命名改为真实格式。
- THIRD_PARTY_NOTICES：edge-tts 许可 GPL-3.0 → **LGPLv3**（实测元数据分类器）；Python 版本声明
  补"语法已验证、运行期未实测"的边界。

### 文档"真话化"（对账 100+ 条承诺 vs 实现）

这一轮专门做了一次**文档逐条对账**（读代码 + 跑命令，不是读文档推断），修掉三类问题：

**A. 抄了就失败（最高优先级）**

| 位置 | 问题 | 修法 |
|---|---|---|
| quickstart 第 4 步 `--stage stills` | 干净目录必失败（`没有 work/timeline.json`，实测 EXIT=1） | 代码侧让 `stills` **自动补 tts/layout**（会打印在补哪一步）；文档同步说明 |
| `audio.md` `trim_tail(...)` | 本仓库没有这个函数（实际 `trim_silence`） | 换成正确签名 |
| `SKILL.md` 的 `find ~ -path '*/skills/video-studio/filmkit.py'` | 少 `/scripts/`，永远匹配不到 | 补全路径 |
| `pipeline.md` 字幕公式 `min(..., voice_start + 5.2)` | 5.2 s 硬钳 v0.2 就移除了 | 更新公式，删"上限 5.2 s" |
| `pipeline.md` 注释写"只渲 3 帧"却给 `--stage frames --jobs 4` | 照抄会白渲全片 | 改成 `--stage stills` |

**B. 门禁口径不符（影响"能不能交付"的判断）**

- SKILL §7 那张表 8 行里 **5 行实际只出 warning**（48 kHz、长黑帧、字幕安全区、缺字形、画面静止），
  标题却写"交付前必过"。已拆成 **error 档 / warning 档两张表**，逐行标注级别。
- 响度「-16 ± 1 LUFS」既不是 error 带（< -19 / > -12）也不是 warn 带（< -17.2 / > -14.5），
  改成写真实两级阈值，并说明"±1 是目标区，不是判定阈值"。
- 音画同步行补上"**默认可能根本没在查**"，并指向新增的 `visual_at` / `QA_REQUIRE_SYNC` 两条补救。

**C. 描述了不存在的实现 / 内部矛盾**

- §5.5「母带压缩 threshold -9 / ratio 1.5」：**代码里没有压缩器**，链路只有 求和→duck→峰值保护→loudnorm。已改为如实描述。
- §5.5「旁白比配乐高 12 dB」「配乐比音效低 1.5 dB」：代码不测量也不保证，改标"人耳经验值 / 默认增益"。
- `audio.md` §3「各轨目标 LUFS + 前瞻限幅器」：本仓库没实现，标为"设计建议"并给出实际链路。
- `quality-gates.md` G3 音频判据与 `sfxkit.qc()` 实际判据不同 → 改为以 `qc()` 为准。
- `SUB_MAX_CHARS=24` 定义后**无任何代码引用** → 文档改为"像素宽度折行为准，24 字是大致上限"。
- `scene-authoring` 的「正文安全区到 974，天然满足 880 规则」**是错的**（SAFE 974 与字幕带 872 重叠 102 px）→ 改为"正文实际止于 ~860；SAFE 是硬边界不是排版建议"。
- 「120 BPM 的八分音符 = 0.5 s」算术错（八分是 0.25 s）→ 改为四分音符。
- `CHANGELOG` v0.3「新增 5 个 stage」实为 3 个；qa_frames「18 项」实为 19 项；§11/§12 编号漂移 → 全部校正。
- `README`「SKILL.md 第 10 节是实测基准」→ 实为 §12；stage 列表补全为 10 个。
- `web-engine.md`「可以按段混用两条路线」→ render.py 的 engine 是全局单选项，不支持按段切。
- `scene-authoring` 的 JPEG q94 数据属**上游经验**，本仓库固定 PNG → 标注来源与适用范围。
- `sfx-design.md` 引用不存在的 `MODAL` 符号 → 改为可指认的"模块顶部模态区"。

**D. 同一事实多套数字 → 统一成一个权威值 + 条件**

浏览器引擎速度曾有 4 处互斥数字（190–400 ms/帧 / 3–6 fps / 82 ms/帧 / 70–120 ms/帧），
统一为「80–130 ms/帧（核显、PNG、空载）」并注明条件；PIL 统一「40–80 fps（模板片 68–82）」；
scorekit 389 s 统一「4–8 s（随负载）」；sfxkit 389 s 环境声标出区间与"rain 余量最小"。
**原则：区间可以宽，但同一个事实只能有一套。**

### selfcheck / ci_check 之外新增的两道静态检查

- `ci_check` 从 9 项扩到 **10 项**：新增 **Markdown 围栏平衡**（这次真的发现
  `quality-gates.md` 里有个被反斜杠转义、从未闭合的围栏，会让后面整篇渲染成代码块）。
- `cv2` 从"文档说可选、代码硬 import"改成**真的可选**：缺 cv2 时 `sharpness`/`encode_quality`
  返回 `None`，`qa_report` 记一条**明确说明"锐度比门禁本次未执行"**的 warning，
  而不是抛 `ImportError` 崩掉整个 `--stage qa`。

### 已知局限（写在这里，因为门禁干净时最容易忽略）

1. **锐度比在 web 引擎路线仍是跳过**（没有参考帧），只打 WARN。web 路线要查锐度，得先让
   `webengine` 提供一个"渲染单帧并截图"的参考帧接口。
2. **`_peak_bound_ratio` 不是严格上界**（实测 300 组输入有 14 例超出，最坏 0.8 dB），
   当前靠 `finalize` 的第二道真峰校验兜底；36 次真实渲染未发现越限。
3. **`sync` 依赖命名约定或 `visual_at` 锚点**：两者都不写时，`sync` 恒空但会有 warning 明示
   "没在查"。看到 `sync: []` 请先看 `sync_info.judged`。
4. **跨机器性能数字只是参考**：所有 fps / 耗时都标注了机型，换机须重测（SKILL.md §12）。

## 0.3.0

> 这一版来自一次"把两个项目放在一起看"的复盘：本项目擅长**旁白驱动的图文科普片**（TTS 实测时间轴、
> 字幕安全区、质检门禁），而 `ai-history-film` 擅长**画面与声音本身**（浏览器逐帧渲染、程序化配乐、
> 物理建模音效、帧级质检）。v0.3.0 把后者**已经用一部 6 分半成片验证过**的能力，按本项目的约束重写进来。

### 新增能力（四个新模块 + 提示点系统）

- **`scripts/sfxkit.py` —— 物理建模程序化音效库**（v0.2 只有 `tone/pad_chord/noise_burst/whoosh` 四个函数）。
  24 个配方：界面/文字/转场/环境/撞击五类；模态合成（材质 × 形状 × 敲击位置 × 接触时间）、
  泊松/Cox 纹理事件、镜像声源混响、BS.1770 响度、块级压缩限幅。
  **scipy 可选**：没装 scipy 时所有 IIR 走"短冲激响应 + FFT 卷积"，长片不会卡死。
- **`scripts/scorekit.py` —— 程序化配乐**。一张贯穿全片的和弦表 + 分段能量（pad/bass/kick/hat/arp）+
  段落边界对齐小节线 + 重击前"吸气"（`suck`）。同 seed 逐采样一致。
- **`scripts/webengine.py` + `assets/web/` —— 浏览器逐帧渲染引擎**。
  v0.2 的 SKILL.md §3 推荐"浏览器 Canvas/WebGL 路线"但**没有任何代码资产**（文档承诺、代码没做到），
  v0.3 补上：Edge/Chromium + CDP 截图 → image2pipe、分块并行、断点续跑、缺口检测、崩溃重开、cue 导出、页面文字质检。
  页面用**原生 Canvas2D + 自写补间**，不 vendor GSAP / three.js（许可干净、体积为零）。
- **`scripts/qa_frames.py` —— 帧级/时间轴级深检**（当时 19 项自测，v0.4 扩到 22）。单帧闪烁
  （二阶差分 + 孤立性 + **"回到原位"双闸**，见下文集成期修正）、画面空窗（≥0.8 s 近黑）、
  音画同步（cue vs 视觉事件 dt）、亮度/响度曲线，出 JSON + PNG（PIL 手绘，不引 matplotlib）。
  这些是**唯一靠"看完全片"才能发现**的问题，单看任何一帧都正常。
- **提示点系统（cue）**：画面在"该响一下"的地方登记提示点（`film.json` 的 `sfx.cues`、
  `scenes.py` 的 `cues()` 钩子，或 web 页面的 `S.cue()`），音频阶段按 `work/cues.json` 合成音效轨。
  **改台词/加停留窗口/换 BPM 之后，音效不用重新对时间。**
- **三总线混音**：`filmkit.mix_film` 把旁白/配乐/音效分开处理，音效响起时配乐自动让位（`duck`），
  最后才交给 ffmpeg loudnorm。v0.2 是"配乐床 + 旁白"两路简单叠加。

### filmkit 的变化（向后兼容）

| 变化 | v0.2 | v0.3 |
|---|---|---|
| `AudioBus` | 只有单声道 | `channels=2` 立体声 + `pan_pos`；默认仍单声道 |
| `wav_write / decode_pcm` | 只支持单声道 | 自动识别单/双声道，新增 `wav_read` |
| `build_timeline` | 只有 lead/tail/min_dur | 新增 `hold`/`hold_map`/`bar`（停留窗口 + 小节对齐） |
| 混音 | `AudioBus.mix()` 一条总线 | `mix_film(voice, music, sfx)` 三总线 + `duck()` |
| 提示点 | 无 | `CueBus` / `cue_time` / `CUE_ALIASES` / `CUE_BASE_DB` |

**旧调用全部还能用**（selfcheck 第 13 条守着 v0.1 签名兼容）。

### render.py 的变化

新增 3 个 stage（`cues` / `score` / `sfx`，v0.2 的 7 个变 10 个），`--stage all` 顺序变为：

```
tts -> layout -> cues -> score -> sfx -> audio -> frames -> mux -> qa
```

新增 `--engine pil|web`（默认 `pil`，老项目行为不变）、`--force-music`。
`qa` 阶段会顺手跑帧级深检（没有 `qa_frames.py` 就跳过，不阻断）。

### selfcheck：14 条 → 23 条

新增 9 条，全部对应"v0.3 新代码可能出的错"（另外每个新模块还自带 `--selftest`：
sfxkit 16 项、scorekit 17 项、webengine 18 项、qa_frames 19 项，全部不联网、合计约 40 秒）：
立体声总线形状与声像、`cue_time` 三种写法、`CueBus` 落盘/读回/别名展开/越界丢弃、
`duck` 真的压低了配乐、`mix_film` 时长与峰值、以及四个新模块的存在性/确定性/契约检查
（模块缺失标 SKIP，不影响只用 PIL 路线的人）。

### 文档

- SKILL.md：§5 新增"声音：配乐 + 音效 + 提示点"、§6 新增"停留窗口"、
  §3 引擎表补上浏览器路线的真实用法与取舍、§7 质检门禁分四层（容器/信号/**时间**/页面）并给出 `deep.json` 判读表。
- 新增 references：`sfx-design.md`（音效设计流程 + 诊断表）、`web-engine.md`（页面契约 + 渲染器实现要点）、
  `frame-qa.md`（闪烁/空窗/同步判据）。
- `references/audio.md` 新增 §10 提示点系统、§11 程序化配乐、§12 程序化音效。
- `assets/film.json` 增加 `engine/bpm/hold/music.mode/sfx.cues/web` 字段；
  `assets/scenes.py` 增加 `cues()` 提示点钩子示范。

### 集成期发现并修掉的问题（都用实测定位，不是猜的）

| 现象 | 根因 | 修法 |
|---|---|---|
| `--stage cues` 在"剧本改短、cue 还指向老场景 id"时整个炸掉 | `CueBus.extend` 直接抛 `ValueError` | 逐条跳过并汇总 WARN；**全部落位失败才报错**（"少了两个提示点"和"一个都没落上"不是一回事） |
| 浏览器引擎的片子被帧级质检报 3 处"单帧闪烁" | 二阶差分分不清"单帧闪烁"和"加速运动最快的一帧"（3.7/7.7 s 是交界黑场起坡，0.733 s 是最后一个字入场） | `qa_frames` 加"回到原位"闸门：`|F[t+1]-F[t-1]|` 必须 ≤ 1.6×中间帧偏离量；两个演示片 flicker 归零，注入白闪的用例仍 PASS |
| 音画同步报 -0.40 s / -0.32 s 超差 | 跨 kind 的"最近事件"被当成"预期事件"（闪白去配 data_chirp） | 异 kind 只在 `|dt| ≤ tol` 时作佐证，不再据此判超差 |
| `scorekit` 写的 24-bit WAV 读不进来 | `filmkit.wav_read` 只支持 16-bit | 支持 16/24/32-bit PCM（含 24-bit 符号扩展） |
| 场景分块改了画面却不重渲 | 分块只按"文件存在"跳过 | 这是**已知语义**：改画面必须清掉分块目录（0.3.0 时靠人记；**0.4.0 起改为计划指纹 + 显式拒绝拼接**，见上） |

### 帧级质检的两条已知盲区（**故意的取舍，不是遗漏**）

写进这里是因为它们都会让"门禁看起来很干净"，而这正是最危险的失败模式。

1. **"回到原位"闸会放过快速运动段里的真实单帧闪**：如果前后两帧因**运动**产生的差异
   大于 1.6×闪烁幅度，真实闪烁会被判成运动。缓解：分数 ≥10 却被拒的候选**不进 error、但进 warning**
   （`高分异常被判为运动（建议人工复核）`），命令行摘要也会打"高分异常待复核 N"。
   **原则：门禁可以保守，但不能静默。**
2. **音画同步检查依赖命名约定**：`events.kind` 与 cue 配方名不同名时，同 kind 配不上、
   跨 kind 只做确认，`sync` 会恒为空（看起来"零超差"，其实一条都没在查）。
   约定与自查方法写在 `references/frame-qa.md` §2.5：**故意把 cue 改错 0.3 s，必须能报出来**。

### 许可

新增 `THIRD_PARTY_NOTICES.md`：sfxkit / scorekit / webengine / qa_frames 中**算法思想**改编自
`ai-history-film`（MIT）；本项目未复制其文件、未引入其三方依赖（three.js / GSAP 均未使用）。

## 0.2.0

> 这一版全部来自一次 **11 分钟真实成片** 的复盘：用 0.1.0 做出了《817 → 16 → 1》，
> 过程中发现 10 处"文档承诺了、代码没做到"的地方，逐条修掉并补了回归护栏。

### 修掉的实质缺陷（每条都曾真的造成误导）

- **stage 假独立**：`--stage mux` / `--stage qa` 都会重渲全片（qa 甚至会把成片重编一遍）。现在 7 个 stage
  真正各做各的，qa 是纯只读。
- **TTS 缓存不校验文本**：只判断 mp3 存在，改一句台词会静默复用旧音频。现在缓存 key 是
  text+voice+rate+pitch 的 sha1，变了就重合成；另加网络重试 4 次与尾静音裁剪。
- **字幕窗口硬钳 5.2s**：10 秒长句读到一半字幕就消失。现在默认覆盖整句（`end-0.06` 封顶），要钳短显式传
  `sub_max_hold`。
- **真峰门禁是摆设**：`ebur128` 没开 `peak=true`，解析不到 Peak，"真峰 ≤ -1 dBTP" 永不触发。
- **锐度比恒 ≈ 1.0**：参考帧用成片自己抽的帧，等于自己跟自己比。现在参考帧由场景函数重新渲染。
- **mux 二次编码**：对已 CRF18 编好的 silent.mp4 又编一遍。现在 `-c:v copy`，只在 `reencode_video=True` 时重编。
- **码率当门禁**：暗底大字 0.5–1 Mbps 是正常值，却被报成错误。现在只做参考，真门禁看锐度比。
- **FrameSink 静默 resize**：场景写错分辨率会被悄悄缩放。现在 `strict=True` 直接报错。
- **缺字形无人发现**：`✓ × ↵` 在 msyhbd 里不存在，会被画成方块。新增 `glyph_missing_chars` /
  `check_glyphs`，layout 阶段自动扫剧本。
- **分块拼接路径错**：concat.txt 里写相对路径，ffmpeg 按自身 cwd 解析会拼成 `work2/work2/...`。现在写绝对路径。
- **音轨变成 96 kHz**：mux 没指定 `-ar`，loudnorm 内部升到 192 kHz 后 AAC 取了 96 kHz。用 11 分钟成片重合成复现，现在显式 `-ar 48000`。

### 新增能力

- `scripts/selfcheck.py`：14 条回归断言（真峰、ASS PlayRes、尾静音裁剪、缺口检测、缓存 key…），
  不联网 10 秒出结论，换机自检用。
- 分块并行渲染 `--jobs N`（按**绝对帧号**命名、显式缺口检测、`--resume` 断点续跑）。
- 母版预览 `--stage stills --stills "l01:3,l02:5"`：只渲关键帧 + 联系表，P6 不再靠手写脚本。
- `K.write_ass`：直出 ASS，头里声明 `PlayResX/Y=1920/1080`，避免 libass 按 288 排版。
- `K.AudioBus.music_bed`：连续配乐床（和弦交叉淡化），替代逐段硬拼。
- `K.wrap_cn_cached` / `text_w_cached`：场景每帧排版走缓存，**实测单帧 12.3ms → 4.6ms**。
- 预烘焙背景（渐变+暗角 + 柔边圆点精灵池）：再省约 5ms/帧。
- `qa_report` 新增字幕条数校验、音轨采样率校验；`notes`/`expected_subtitles` 参数。

### 模板与文档

- `assets/scenes.py` 重写：示范缓存排版、预烘焙背景、精灵池、HUD 的正确定时方式。
- `assets/film.json` 增加 `trim_silence` / `tts_workers` / `sub_max_hold` / `chunk_frames` / `reencode_video`。
- SKILL.md：§1 上手加自检/母版/并行；§5 门禁表重写（真峰/字幕条数/缺字形）；§6 故障速查补 7 条实测坑；
  新增「升级须知」「换机 60 秒自检」两节（v0.2 时编号为 §11/§12，v0.3 起后移为 §13/§14）。
- references：quality-gates 的锐度比示例改用 `ref_img`；pipeline 更新 stage/mux；audio 补 TTS 缓存与裁剪。

### 兼容性

`filmkit` 公共 API 保持向后兼容（`tts`/`build_timeline`/`sub_window`/`mux`/`qa_report` 旧参数仍可用），
但默认行为有变，迁移项见 SKILL.md §13。
