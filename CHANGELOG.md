## 4.9.0 — 富视觉默认：环境柔光 + 5 类富场景 + 章节配色（2027-01-01）

> 来源：本会话对 376s 五插件宣传片的风格验收（低干扰柔光背景、富场景、章节色变化）。默认从「素净/calm」切到「rich」，旧设计/素净 brief 走 calm 逐像素兼容。

### 默认与设计 DSL

- **`visual.scene_style` 默认 `rich`**：环境柔光 + 5 类富场景 + 章节配色增强；`calm` 回退旧渲染。采样器默认 rich（brief 含「素净/极简/克制/留白/安静/calm/plain/minimal」时自动回落 calm）。默认母题仍是 `plain`（不画装饰细线），富的丰富感不靠细线。
- **`visual.ambient`**：`enabled` / `strength`（off/low/medium/high，默认 low）/ `chapter_hue_shift`（-40..40，每章旋转柔光色相）。两团很慢的柔光 + 稀疏微尘；letterbox 遮幅保持纯黑（先环境光后贴遮幅）。
- **`visual.chapter_accents`**：章节强调色轮换列表（hex 字符串数组或 null）；用于章节卡、compare 左栏与富场景强调色，按章节号取模。
- **5 类新场景 type**：`showcase` 图文主视觉 / `gallery` 多图画廊 / `ui_mock` 界面演示 / `node_graph` 节点关系 / `timeline` 时间轴（`SCENE_TYPES` 10→15，grammar/filmcheck/scenes/schema 四处同步）。字段驱动自动选型：`media/image/images/items[].media` → showcase/gallery；`ui/mock/panel` → ui_mock；`nodes/edges/graph` → node_graph；`timeline/milestones` → timeline。`items[].media` 现也会被识别。
- **素材槽与字段**：`media: [{path, caption}]`、`items[]` 支持 `media/image/images/path/caption/tag/icon/note/alt` 等；`stats[]` 新增 `delta`/`trend`（up/down/flat）；`ui`/`nodes`/`edges`/`timeline`/`milestones` 行级字段（`schemas/film.schema.json`、`filmcheck` 契约同步）。

### 富风格的旧场景增强（仅 rich；calm/旧设计逐像素不变）

- `stat`：数字上方 `delta`/`trend` 涨跌胶囊（▲绿 / ▼红 / ●强调色）；主统计 `note` 作为口径小字；次要统计追加 delta。
- `compare`：双栏圆角卡片；左栏章节强调色、右栏用 `accent2`；竖屏上下双卡。
- `list`：行卡 + 焦点条、`icon` 图标字符、`tag` 胶囊与 `note` 注脚；非 full 版式 `panel_x` 增加 SAFE 夹紧（修复竖屏 bias 推出版心）。
- `chapter`：大号编号 / kicker / 光带使用章节强调色；环境光色调随 `chapter_hue_shift` 旋转。

### 修复

- **降级丢正文**：`compare/timeline/node_graph/ui_mock/showcase/gallery` 因段长 < `MIN_DUR` 降级为 `list` 时，原字段不在 `items[]`，画面只剩标题。`grammar.plan_scenes` 现调用 `_downgrade_items` 把原 payload 派生为 `items`（并记入 `scene_reason`）。
- **环境光盖住遮幅**：`_ambient_blend` 移到 letterbox 之前，遮幅保持纯黑、高度恒 40px（selfcheck #71 守住）。
- **selfcheck #72**：固定 foreground 回归用例显式切回 calm（rich 环境光按设计会缓慢移动）。
- **schema 排版**：两 schema 按原排版最小增补（diff 仅真实字段，无整文件重排）。

### 文档与版本

- 版本号 4.8.1 → 4.9.0（package.json、README 徽章、docs/compatibility.md）；README.md / README.en.md / marketplace-entry.json 补 rich 默认、calm 回退、新字段与素材槽说明。
- `references/appearance.md`、`references/scene-grammar.md`、`SKILL.md` 同步 15 类场景与 `visual.scene_style/ambient/chapter_accents` 用法。

### 验证结果

- `python skills/video-studio/scripts/selfcheck.py`：**PASS 148 / FAIL 0 / SKIP 2**（150 条口径不变；#56 追加 rich 默认、calm 回退、新字段 fail-closed 与 5 类场景渲染断言）；#53/#71 重新通过。
- `python tools/ci_check.py -v`：**18/18 PASS**（含单文件体积、断言条数、文档路径与开关）。
- `python tools/golden_frames.py --check`：本机 numpy 2.5.5 与基线 2.5.4 不同被工具 skipped（**skipped ≠ 通过**）；calm 路径按代码分支保持逐像素不变。
- 多题材静帧：`work/demo_rich`（五插件链路 5 段）、`work/demo_launch`（产品发布 7 段，含 showcase/gallery/ui_mock/node_graph/timeline）、`work/demo_data`（数据科普 7 段，含 stat/compare/chart/showcase/timeline）均产出联系表并目检通过。

## 4.8.1 — 背景静态环境光配方与课程线工作流沉淀（2026-12-30）

> 来源：课程仓 learn-gis-with-ai 1-03 单集交付会话（30 分钟长片、15 镜、55,274 帧）的两轮实测反馈沉淀。判据/阈值零改动，唯一代码变更是 G20 `bg_cycle` 告警文案的处置建议升级。

### 修复（背景闪动专题，承接 4.8.0 检测侧）

- **`qa_frames._bg_cycle_warnings` 处置建议升级（判据不动）**：4.8.0 只报“背景在闪”，修复配方留在项目侧摸索。课程线实测确认：命中 `bg_cycle` 后“错开周期/降幅度”不可靠（实测整屏亮度摆幅 23.55 级、帧步进峰值 2.79、`(t*f)%1.0` 取模回绕处单帧瞬跳 22.47 级，仍被读成呼吸），**静止预烘焙**是唯一干净解法。告警文案改为首选“时间平均后静止预烘焙”，并写明静态化后 flatFilm/低活动度告警属预期权衡、不要为过 G20 把扫光加回来。
- **scene-authoring.md 新增 §12「背景环境光：静态预烘焙」**：症状签名（量化三特征表）、可复制配方（`_static_glow()`：光带按相位时间平均 Σ amp/N·exp(…)、低分辨率烘一次缓存、`ImageChops.add` 恒定叠加；保均值亮度与色调、纯函数不变）、局部脉冲收敛口径（`16+3*pulse(t,1.8)`）、成片级验收法（ffmpeg 抽纯背景条逐帧亮度：范围 ≤0.05 级 / 帧步进 ≤0.01 级判“已消除”；对照旧版 1.08/2.79/22.47 分层）、**权衡条款**（静态化后 `motion_health` flatFilm/死时间/冻结×有声转 advisory 是“删掉假运动”的正确结果——旧版 G20 达标本就靠背景呼吸；正确收口=内容动效承担运动感+签核 note 显式接受+独立评审实测像素差 0 为证）。
- **aesthetic-rules.md Q4 处置口径**：`bg_cycle` 命中后首选静止预烘焙（指向 §12 配方）；G20 flatFilm 属预期权衡，不是把扫光加回来的理由。
- **pitfalls.md 反模式 #18**（17→18 条）：靠给整屏背景叠逐帧扫光带“制造运动感”——`flicker`/`motion_health` 全绿而人眼看着闪，附修复与验收路径。
- **frame-qa.md §7.2 边界**：`bg_cycle` 与 `motion_health` 是同一现象两面；静态化后以前者 `ok`、后者 flatFilm 告警为预期终态。
- **machine-facts.md 实测行**：背景静态化收益——55,274 帧 ×8 jobs 墙钟 520s→282s、成片码率 2.94→0.61 Mbps（静态暗底熵低，VMAF 仍 97+）。

### 新增（课程线会话验证的工作流）

- **references/narration-anchors.md**：`words=false`（复用逐句 TTS 缓存、无词级时间戳）时让自写渲染器阶段切换/音效 cue 逐短语贴嘴的一次性 ASR 对齐工作流——faster-whisper 词级时间戳（含 `transcribe(路径)` 在新版 PyAV 下 `metadata_errors` TypeError 的 ffmpeg→float32 数组绕法，与 qaasr.py 同源）、短语模糊匹配（数字/专名时间戳缺失的滑窗兜底+人工手填口径）、锚点表内嵌 scenes.py 保持纯函数、`_CUE_SPEC` 按锚点键声明使“画面改了提示点自动跟”（铁律 9；实测 G9 同步实判 233/233）。SKILL.md 目录与 README 清单同步登记（references 34→35 篇）。
- **review-loop.md §8.5「签核与闭环终态」**：accept 写 gates/QC → 回执 `GATES_STATE_CHANGED`/`QC_REPORT_CHANGED` 自伤 stale 的收口序（QA→review→prepare→评审→score→accept→status）；已 stale 的正规收口（`prepare --reset-loop` 重发终态模板+旧结论原样回填 body、loop 块用新模板，不重评不改分数，审计链进 history/）；封装脚本两个实测陷阱——`score --refresh-r1` 内部裸参数重跑 review（漏 `--scenes` 打翻指纹/账本，封装层默认别开）、reviewloop `film` 路径必须与发放时同源（派生剧本在 work/ 下时不传会假报 `INPUTS_CHANGED_AFTER_REVIEW`）。
- **quality-gates.md G0 探针纪律**：机制/因果类断言（“缓冲会自相交”“点判断会矛盾”）先对真实数据跑只读探针（记录 shapely/GEOS/pyproj/GDAL 本机版本），复现到的数字与现象才允许上屏；未复现的断言不得写成“实测”，改等价演示或注明“通用风险+环境版本”。附反例（本机未复现缓冲自交 → 改为 buffer(0) vs make_valid 差异演示后评审放行）。

### 工程

- SKILL.md 常驻预算（4200 token）通过目录行合并与措辞压缩腾出空间，未调预算上限；README.en.md 的 references 计数顺带修正（30→35，此前已漂移）。

### 验证结果

- `python tools/ci_check.py -v`：**18/18 PASS**；`python -m ruff check .`：All checks passed!
- `python skills/video-studio/scripts/qa_frames.py --selftest`：28 PASS / 0 FAIL（bg_cycle 判据未动，仅文案）；`python skills/video-studio/scripts/selfcheck.py`：150 条不变。
- 课程线实证：1-03 成片重渲（静态背景版）7 个区段纯背景条逐帧亮度范围 0.00 级、帧步进 ≤0.0064 级；完整 QA pass 19/fail 2（G20、G21 均 advisory）/skipped 5；独立终检两轮（加权 86.41→静态版重评 84.41）0 阻断；五闸签核、reviewloop `scored-pass/matches=True`。

## 4.8.0 — 背景周期扫光/呼吸闪动检测（2026-12-30）

### 修复

- **整屏背景扫光/呼吸型闪动漏检（`qa_frames.py` → G20 advisory）**：`flicker_scan` 只抓孤立单帧尖峰、`motion_health` 只量平均活动度，两层都放过“多条全屏扫光带/漂移点阵/扫描线按 2–10 s 周期叠加”造成的背景明暗起伏。新增纯函数 `bg_cycle_check(means, fps)`：160×90 逐帧均值去趋势后做 rFFT，周期 0.8–10 s 内主峰能量占比 ≥0.35 且摆幅 ≥0.035（≈9/255）判 `warn`；20 s 滑窗取最差窗，长片不被转场稀释；结果写入 `deep.json` 的 `bg_cycle` 字段并生成 advisory warning，接入 G20 汇总（不产生 error、不改退出码；`--no-motion`/`motion_scan=False` 记 skipped）。`aesthetic-rules.md` Q4 增补“不要给整屏背景叠逐帧扫光层、背景保持静态预烘焙”的硬约束；`frame-qa.md` §7.1/7.2/7.4 与 `delivery-gates.md` §8.3 同步。自检并入既有 #146 与 `qa_frames --selftest`（5 s 周期命中 / 线性漂移不误报 / 短片 skipped），条数口径仍为 selfcheck 150 条、qa_frames selftest 28 项。实测 1-02 旧成片 `deep.json` luma：周期 6.67 s、摆幅 0.106（27.1/255）、主峰占比 0.71 → `warn`；正常片：周期 10 s、摆幅 0.009、占比 0.07 → `ok`。

### 验证结果

- `python tools/ci_check.py -v`：**18/18 PASS**；`python -m ruff check .`：**All checks passed!**
- `python skills/video-studio/scripts/qa_frames.py --selftest`：**28 PASS / 0 FAIL / 0 SKIP**；`python skills/video-studio/scripts/selfcheck.py --case 146`：**PASS**
- 远程 CI（repo Ubuntu/Windows、skill、web、py39、skill-windows）以 GitHub Actions 实跑为准。


## 4.7.0 — 开源对标 P0/P1 全量落地：参考逆向、素材粗剪、门禁补强、审片真实性、发布矩阵与剧本评审（2026-12-28）

> 依据 2026-12 对标调研（22 个 2026 H2 同类项目，报告见 work/benchmark-2026-12/；落地清单见 docs/OPEN-SOURCE-BENCHMARK-2026-12.md）。全部为借鉴机制后的独立实现，未引入任何外部运行期依赖；新增门禁一律 advisory、不改既有退出码；既有默认路径保持向后兼容。

### 功能

- **P0-1 参考片逆向（`scripts/refbreak.py` + `intake.py --ref`）**：输入参考片输出 `work/ref/` 分层拆片包（`REFERENCE.md` 卡片/概览/时间线/逐镜 + `timeline.json` + `shots.json` + 联系表 + 每镜 md）；确定性取证（切镜、逐镜时长、动幅/亮度/饱和、静帧推拉、重复帧/噪声/边缘密度），制作方式推断（实拍/AI/3D/代码渲染/录屏/静态）全部标 `~` 与 alternatives；给出复刻路线与 `user_assets` 清单；`--ocr` 缺工具显式 skipped；重复运行核心文件逐字节一致。
- **P0-2 素材线粗剪决策层（`footage.py --stage roughcut`）**：`footagekit.roughcut_scan/build_roughcut` 扫描静音/口癖/重拍/假起句/结巴候选（中文保守词表、句首/独立条件），产出 `work/roughcut.json`（keeps/removes/review/timemap/reasons/confidence/params/caps）；**只作候选，`--confirm` 后才 `confirmed=true` 被 EDL 消费**；删除 >35% 或 >400 段硬拒绝（`--list` 可只看不写）；`--audition` 导接缝试听包；`--asr-words` 保留词级时间戳用于句中停顿/结巴/切词检查；`make_edl` 按 timemap 把原片 `shot.at` 映射到粗剪后域并保留 `orig_at`。
- **P0-3 首帧/钩子/运动健康/冻结×有声（`qa_frames.py` → G19/G20 advisory）**：`motion_health`（前 5s 峰/均值、最长静止、死时间、硬切密度、flatFilm）、`first_frame_check`（空/近黑/淡入）、`hook_check`（前 2 秒弱钩子）、`flash_colors`（非黑纯色闪）、`freeze_runs/classify_freeze`（冻结×有声强信号）；报告新增 `motion_health/hook/first_frame/flash_colors/freeze_audio` 字段，旧 flicker/black 判据与退出码不变；`--no-motion` 记 skipped；`pre_freeze_probe` 供渲前低成本静止探针。
- **P0-4 屏幕文字真实性与可读性（`qatext.py` → G21 advisory）**：`audit_scan` 同帧补画字幕并审计：屏幕数字可追溯（口播/剧本/brief 数值集合，2+ 有效数字允许舍入，排除编号/时钟/URL/版本）、WCAG 对比度（正文 4.5/大字 3.0）、手机宽度 854px 等效字号 <16px、文字遮挡比例（正文 0.15/原子标签）；结果写 `work/qa/text_audit.json`；G13 原判据不变。
- **P0-5 声明式变更校验（`scripts/changecheck.py` → G18 advisory）**：`--expect-changed/--expect-audio-changed/--expect-removed`（`[t0,t1]`、`@x,y,w,h`、组合、`@all`）对源/前版 vs 成片做分块 SSIM/PSNR 与 0.1s 音频窗 RMS/相关性对比，验证声明区域确实变了、未声明区域未变；`render.py` 新增 `--changecheck-before/--changecheck-after` 并在 QA 接线；`film.json` 的 `qa.changecheck` 同样生效；未声明记 skipped。
- **P0-6 审片证据包与评审真实性（reviewkit/evidencepack/reviewpacket/reviewbrief/reviewloop/critic）**：`render --stage review` 增抽 beat 帧（场景起点 +0.3s）与切点 seam 条（±0.2/±0.1/0s，最多 6 切点）；证据包每帧带 sha256/bytes/generation + `MUTATION` 指纹，`reviewpacket` 增审片预算块（默认 visualRounds 3 / audioSegments 6 / rerenders 2 / exports 1）、三问分开判、`unverified[]`；`reviewloop` 支持 `--strict-claims/--enforce-budget/--pairwise/--budget-limits`，做锚点/引文指纹/时长核验、修改后必须复核、FAIL 自动抽帧到 `_failframes/`；旧回执与默认口径向后兼容。
- **P0-7 外部调用与缓存纪律（`scripts/callledger.py`）**：规范请求指纹（sha256）、写前 claim、成功后原子写回执、`unknown` 阻塞自动重放直到 `callledger --resolve` 解除、`KnownCallError` 不阻塞；已接 filmkit TTS 与 `llmroute.record` 回执；`media_license_gate` 提供外部音乐/音效授权三态校验（缺登记 fail / 无声明 skipped，不外发）。
- **P1-1 定位式审片反馈 + 人工覆盖层（`scripts/overrides.py`、issueledger/evidencepack/changekit）**：`work/overrides.json`（JSON Pointer，target=design/film/scenes）叠加在 design 之上，重生成 design 不覆盖人工改动，空覆盖自动清理，非空指纹纳入 `gates.content_hash`；问题带 `{sceneId, frame, at, objectId, bbox, sourceRef, expectedChange}` 并随内容哈希自动标 stale；`evidencepack query --frame/--object/--bbox/--source-ref` 返回评论上下文与裁剪放大；`changekit` 记录逐条改动与 `diff/revert --confirm`，`make.py changes/revert-change` 可查/可回滚。
- **P1-2 失鲜原因 / 降级账本 / 检查缓存（stagewatch/degradations/checkcache）**：`stagewatch.explain/stale_reasons` 输出人类可读失鲜原因与最小重做集；`degradations.py` 记录运行期 fallback 并渲染进 QC 报告（不改门禁三态）；`checkcache.py` 提供“只缓存 pass、失败永不缓存、指纹+工具身份键”的昂贵检查缓存与分段重渲合并计划（模块已自测，尚未默认取代 G11 现场计算）。
- **P1-3 素材定位/EDL 不变量/接缝质量**：`footagekit.detect_scenes`（ffmpeg scdet + 缓存）与 `footage.py --stage locate --by-scene`；`qaasr` 词级切缝丢词 advisory 与 `cut_word_loss_from_edl`；`footageedit` 词级 EDL 映射不变量；`footageqa` 新增 F10（素材 sha256 台账/同源区间不重叠/词级映射/粗剪确认绑定，硬门禁）与 F11（接缝静音 0.17–0.30s / 0.05–0.15s，**advisory**）；`footage_selftest` 旧用例保持通过。
- **P1-4 字幕负载与逐词高亮**：`sublint` 新增分语种提示档（zh/ja 8 CPS、en 12 CPS，仅显式传 `--language/--warn-cps` 时产 warn，默认行为不变）；`qaasr` 新增切缝丢词 advisory 与 ASR 置信度字段；`filmkit.draw_subtitle` 支持 `visual.subtitle.highlight`（true/active/all/对象，含高亮色对比度校验）逐词高亮，默认关闭且逐像素不变；G22 在 QA 中读 ASR 片段与词级时间戳做切缝丢词 advisory。
- **P1-5 可选本地 TTS 与配音时长适配**：`scripts/tts_local.py` 为 `filmkit.TTS_BACKENDS` 增加可选本地后端（piper/kokoro 探测或自定义命令模板，配置走环境变量/`work/tts_local.json`，`film.json` 可写 `tts.local_cmd/local_engine/local_timeout`）；edge 仍是默认，缺命令明确报错；`voicekit` 放行本地声线；`fit_tts_to_slot` 给出变速/重合成公式（仅纯函数与文档）。
- **P1-6 生成前剧本评审 + EVAL 答案键 + 故障注入**：新增 `scripts/scriptjudge.py`（节奏/口语/新鲜度/结构四维规则评审，advisory、只出建议不改稿，`propose.py --script-judge [--strict]` 可选接入）；新增 `docs/EVAL.md` 答案键式行为评测（含 critical failures 与保密声明）；新增 `tools/fault_inject.py --run`（G7/G8/G9/G11/G13/G14/G15 注入 26 条故障，存活 0）。
- **P1-7 源级确定性扫描与字体体检**：新增 `scripts/sourcelint.py`（Date.now/Math.random/未封装 rAF/CSS 动画/网络/定时器/缺本地资源，advisory + `sourcelint: ignore` 白名单）并接入 `precheck.py` 的静态建议（由 precheck 调用）；`preflight.py` 增字体回退映射、字体文件 sha256/许可元数据、CJK 就绪与 web 字体检查；`webengine.font_ready_report/fontcheck` 缺 playwright 时 skipped（不冒充通过）。
- **P1-8 多平台发布矩阵**：`publishkit.py` 新增 `matrix/verify/all` 动作与 `make.py publish-matrix`：douyin/xiaohongshu/shipinhao/kuaishou/bilibili 的标题/简介/章节/话题、横竖屏封面（含 1080x1920 竖屏）、封面帧与单页规格表、`publish-manifest.json`（film/timeline sha256 校验、stale 检测）；仍只本地生成、不上传；缺 film/timeline 严格失败。
- **P1-9 系列层扩展**：`series.json` 的 `episodes[].mode` 支持 `draw/footage/hybrid`（hybrid 走形态 3）；素材/hybrid 集复用 F1–F11 门禁，系列锚点锁定声音/配乐参数/节奏/字幕等；`--from-episode` 只读反提风格锚点候选（草稿→人工确认，不覆盖 style.json）；`publish --platforms` 增系列多平台矩阵与竖屏系列封面。
- **P1-10 评分/台账/编码质量增强**：`reviewscore.py` 增 root_cause 去重、严重度扣分表（CRITICAL 45/MAJOR 25/MINOR 5，可配置）、`evaluator_versions`/`rule_version` 冻结与 hard_gates/quality 分层（旧 passed/weighted_score 不变）；`qavmaf.py` 增可选 `--vmaf-model v0/v1`、`--cambi`、`--dist-delay`、逐帧最差/分位；非有限值直接拒绝；缺 libvmaf v1/CAMBI 时按项 skipped 并写明原因。

### 测试与验收

- `python tools/ci_check.py -v`：**18/18 PASS**（新增模块已入白名单、README 结构块 75 脚本/7 工具/34 参考文档全覆盖、SKILL 常驻 4194/4200 token、文档开关 677 处一致）。
- `python skills/video-studio/scripts/selfcheck.py`：**150 条**（原 144 + 新 145–150：advisory 契约与接线、新纯函数、粗剪保护与字幕 tier、调用账本/源级扫描/refbreak、覆盖层/预算/证据计划、剧本评审/发布矩阵/系列契约）；全量实测结果见下方「验证结果」。
- 新增/扩展自测：`tools/qa_gates_selftest.py`（5）、`footage_roughcut_selftest.py`（15）、`footageqa_invariants_selftest.py`（7）、`callledger_selftest.py`（8）、`tts_local_selftest.py`（6）、`refbreak_selftest.py`（9）、`sourcelint_selftest.py`（7）、`wg_review_selftest.py`（19 tests）、`script_judge_selftest.py`（5 tests）、`publish_matrix_selftest.py`（10 tests）、`series_footage_selftest.py`（39）、`series_selftest.py`（53，既有保持）、`fault_inject.py --run`（26 注入 / 0 存活）均已进主套件或 `.github/workflows/ci.yml`（repo 离线 job 7 个新 selftest + skill job 5 个含 ffmpeg 的整链自测/故障注入）。
- 既有回归保持：`reviewloop_selftest` 37、`review_integration_selftest` 15、`changekit_selftest` 6、`platform_delivery_selftest` 27、`platform_gate_selftest` 24 断言、`design_contract_selftest` 18 变异、`render_core_selftest`、`filmkit --selftest` 24、`qa_frames --selftest` 28、`qavmaf --selftest` 14、`qaasr --selftest` 21、`sublint --selftest` 18、`issueledger --selftest` 17、`reviewscore --selftest` 20、`voicekit --selftest` 6、`llmroute --selftest`、`refscan --selftest` 4、`footage_selftest` 25 全部通过；细节见下方「验证结果」。

### 验证结果（2026-12-28 本机终态实测）

- `python tools/ci_check.py -v`：**PASS 18 / FAIL 0 / SKIP 0**；`python -m ruff check .`：**All checks passed!**
- `python skills/video-studio/scripts/selfcheck.py`：**PASS 148 / FAIL 0 / SKIP 2**（SKIP 为 #51/#76 金帧基线环境性跳过；新增 #145–#150 全 PASS）。
- 定向回归（全部退出码 0）：reviewloop_selftest（37）、review_integration_selftest（15）、changekit_selftest（6）、platform_delivery_selftest（27）、platform_gate_selftest（24 断言）、design_contract_selftest（18 变异一致）、render_core_selftest、wg_review_selftest（19 tests）、script_judge_selftest（5 tests）、publish_matrix_selftest（10 tests）、footage_roughcut_selftest（15）、footageqa_invariants_selftest（7）、qa_gates_selftest（5）、callledger_selftest（8）、tts_local_selftest（6）、refbreak_selftest（9）、sourcelint_selftest（7）、footage_selftest（25）、series_selftest（53）、series_footage_selftest（39）、fault_inject.py --run（26 条注入 / 0 存活）。
- 合并过程中修复的真实缺陷：qaasr 两套切缝丢词实现同名冲突（wg-footage 的词级 `cut_word_loss` 与 wg-gates 的切缝函数重名，后者统一改名 `cut_word_loss_at_seams` 并更新 report/自测调用）；证据包/系列脚本在 ruff 清理中误伤的逻辑已恢复并复测通过。
### 未验证 / 已知边界

- 所有新 advisory 判据（G18–G22/F11）阈值来自外部项目与合成夹具，**未在真实中文片单上系统标定**；默认只告警不阻断，`--strict-gates` 也不升级（ADVISORY_GATES）；标定后再决定是否升级。
- `changecheck` 的未声明区域稳定性目前用全帧 SSIM/PSNR；带 `@x,y,w,h` 矩形声明时未声明区稳定性记 skipped+warning（无法从全帧拆出）；SSIM 对重编码敏感，需按片单调 `--ssim-unchanged-min`。
- `refbreak` 的 `code_render` 与 `screen_capture` 在静态信息卡场景最易混淆，始终标 `~` + alternatives + 需人工看 `frames/`；未接 OCR 引擎时 `--ocr` 显式 skipped；素材线未自动消费 `timeline.json`（保持只读，由人工/后续接入）。
- 粗剪重拍/假起句相似度按中文语料标定，无词级时间戳时句中停顿/结巴/切词不可用（显式告警并降级，不静默）；能量阈值按全局底噪 +6 dB，整段数字静音时退回转写句区间并告警；`--stage all` 不自动跑 roughcut（需显式 `--stage roughcut`）。
- `checkcache.py` 已自测但**未默认接入 G11**（避免缓存改变既有 VMAF 现场重渲口径），供调用方显式使用；`degradations` 已接入 QC 报告渲染，但仅 TTS 回退等少数调用点写入事件。
- 本地 TTS 仅在假命令模板上端到端验证，未在真实 piper/kokoro 可执行文件上实测；本地后端无词级时间戳；`fit_tts_to_slot` 暂为纯函数与文档，未接自动变速/二次合成。
- `webengine.font_ready_report/fontcheck` 本机无 playwright 只验证了降级（返回 skipped）；真实字体就绪/CJK 检查待有浏览器环境执行。`qavmaf --vmaf-model v1` 本机 libvmaf 无 v1 模型，按设计 skipped；CAMBI 可用（走诊断输出）。
- G18–G22 的 `render.py` 接线已覆盖自动出片/QA 路径；`make.py verify --review` 尚未透传 `--strict-claims/--enforce-budget/--pairwise`（需直接调用 `reviewloop.py score`），`make.py` 的 `auto` 未默认开启 `--script-judge`；发布矩阵未默认接入 `render --stage all`（用 `make.py publish-matrix` 或 `publishkit.py matrix` 显式生成）。
- 混合合集（footage/hybrid）仅离线合成夹具验证（`series_footage_selftest` 39 项），未跑真实 ffmpeg 素材线端到端；`hybrid` 仅支持形态 3；素材线集配乐 seed 不自动派生。
- `docs/EVAL.md` 为公开答案键文档，未做真实模型评测跑分；`work/benchmark-2026-12/` 为 gitignore 的本地调研产物（上游报告保留作依据）。

---

## 4.6.0 — 视频合集（系列）支持：一次确认风格锚点，每集派生、出片、验收、发布（2026-12-28）

> 解决多集连载/课程逐集制作的漂移问题：视觉、声线、配乐参数、字幕与节奏各集各做，没有整套合集的一致性与观看体验凭据。单集管线（propose/render/gates）保持不变，本版只在其上新增『系列层』。当前只支持**零素材自绘线**（`design` + `scenes.py` + `film.json`），素材线与 hybrid 集留待后续扩展。

### 功能

- **新增 `scripts/series.py`**（15 个命令）：`new`（建合集与分集 `film.json` 骨架）/ `add` / `remove`（文件保留不删）/ `reorder`（维护集序）/ `propose`（出系列锚点候选，每个候选带多集离线预览与并排对比图 `series/proposals/rev<N>/_compare.png`）/ `confirm`（冻结 `series/style.json` 锚点，写入 `anchorHash`、旧锚点自动备份）/ `plan`（从锚点派生每集 `work/design.json`、`work/series-film.json` 有效剧本、绑定锚点的 `work/proposal.json`）/ `render`（全量 `filmcheck`+`precheck` 预检，一条不过一条都不跑；逐集隔离出片，单集失败不阻断其余；按输入指纹增量复用）/ `verify`（S1–S5 系列门禁，写 `series/gates.json` 与 `series/QC-REPORT.md`）/ `receipt`（生成终检回执模板 `REVIEW.template.md` 并只读显示回执绑定状态）/ `next` / `status` / `report`（只读排程与交付摘要）/ `publish`（系列封面、简介、分集索引、播放顺序与带快照校验的发布 JSON，本地生成不上传）。
- **契约与默认值**：`series.json` 采用 fail-closed 校验（未知键、类型/枚举/取值越界、重复 id/order、绝对路径与 `..` 逃逸均报出）；`format.video` 只许同比例下采样、fps 限 24/25/30/50/60；`templates.intro/outro` 默认注入系列片头 `sx-intro`、下集预告 `sx-next`、大结局 `sx-finale`（占位符未知即报错）；`qa` 默认阈值按 `episode_seconds` 推导（时长 0.6×–1.5×、均镜 1.2–16.0s、口播 2.8–6.8 cps、字幕停留 ≥0.5s / 峰值 ≤9.0 cps、时长离散度 ≤1.8、跨集重复台词 0 组、开场相似度 ≤0.92、响度 −17~−15 LUFS、真峰 ≤−1 dBTP）。
- **三档一致性（strict / balanced / loose）**：锚点锁定声线、配乐 `mode/scale/key/gain_db/duck_db`、音效与 `pacing`；`balanced` 每集派生 `seed+order-1` 与 `layout_cycle` 轮换，允许白名单 override（`structure.target_sec`、`structure.target_mode`、`audio.music.seed`、`visual.layout`、`visual.layout_cycle`）；`loose` 另允许 `audio.music.bpm`（锚点 ±12）、`audio.music.mood`（`designkit.MOODS`）、`visual.palette`（bg 色相差 ≤25° / accent ≤35° 且底色深浅族一致）；`strict` 禁止任何 override。偏离锚点必须写 `episodes/<id>/series-overrides.json`（`schema`/`reason`/`design`，带取值校验）后重跑 `plan`，不允许手改 `design.json`。
- **有效剧本规则**：单集 `film.json` 禁止写 `design`/`style`/`voice`/`rate`/`pitch`/`bpm`/`seed`/`music`/`sfx`/`whoosh`/`whoosh_amp`/`lead`/`tail`/`min_dur`/`hold`（顶层）/`pacing`/`visual`；`tts` 只允许 `pronunciations`；禁止逐句换声线与保留 id 冲突；`film.video`/`film.platform` 若写必须与系列一致。
- **系列门禁 S1–S5**：S1 风格身份（锚点/派生/override 绑定、proposal 绑定、`design.json` 不得手改、scenes 一致、只支持零素材线）；S2 声音一致（声线/锁定配乐参数/音效/seed 策略 + 从各集 G5 提取响度/真峰复核）；S3 节奏结构（有效剧本首尾 kind、时长/均镜/语速、`sub.srt` 最短停留与峰值 cps）；S4 交付规格（成片与单集 QC 存在、`gates.inputs` 输入指纹新鲜度、单集门禁 fail/skipped、G4 分辨率帧率对齐系列、可选 G17 平台、`--full-qa` 下 G11/G12 必须 pass）；S5 观看体验（集序连续、标题去重、跨集重复台词、开场相似度、时长离散度、片头/下集预告/大结局模板齐全且预告指向正确下一集）。三档状态 `pass/fail/skipped`，`--strict` 下 skipped 算失败；`--full-qa` 默认生成系列评审包（`--no-review` 关闭）。
- **多集预览**：`propose --frames` 默认 3（首/中/尾三帧，范围仍 1~4），多集并排对比图标签用内置 CJK 字体（`_label_font`，中文不再画成方块）。
- **系列评审包**：`series/review/{PACKET.md,packet.json,REVIEW.template.md,frames/,_sheet.png}`，含 X1–X10 审查清单与逐集画面项；评审帧优先复用 `work/review/frames` 或 `work/stills`，其次 ffmpeg 抽 3 帧，都不可用则记 `framesMissing` 并在 PACKET 标明「无抽帧→无法验证」；生成包 ≠ 评审完成，需干净上下文评审者逐条回执写入 `series/review/REVIEW.md`。
- **评审回执绑定快照**：`REVIEW.md` 必须写明当前 `snapshotHash` 与 `anchorHash`；`_review_receipt_state` 状态机 `missing → unbound → stale → incomplete → complete`（占位符/未写哈希/旧快照/缺结论/✗无证据/需修订均不算完成）。`receipt` 生成模板并只读显示状态；`verify` 把状态写入 `gates.reviewReceipt`（不影响机器 `passed`）；`next` 在发布物料就绪后停在 `review`（缺/过期/未填完）并在 `complete` 时才给 `done`；`status`/`report` 同步显示。
- **重跑保护用户评审帧**：`_clean_review_frames` 只清理旧 `packet.json` 记录的生成帧或符合 `frames/<epId>/<epId>_NN_*.png` 命名约定的生成物，用户自放文件保留并记入 `packet.preservedFrames`（不再整目录 `rmtree`）。
- **增量复用**：每集按 `qaMode/engine/layout/video/platform` + 有效剧本/design/scenes 哈希与 `gates.inputs` 判断能否复用；改某集只重渲该集，`next` 给出 `render --episodes ...`；锚点/档位/格式变化会使旧锚点 `stale`，需重新 `propose`→`confirm`→`plan`。
- **低 token 入口集成**：合集根执行 `make.py next` 转发到 `series.py next`；`make.py auto` 在合集目录拒绝并提示改用系列流程（合集不是单集工程）。
- **移除斜杠命令（2026-12-28 修订）**：原 `/video-status`、`/video-next` 在实际使用中几乎用不到，已从原生入口彻底移除；同时删除 `NATIVE_COMMAND_NAMES`、`createVideoStudioCommands`、`formatStatusText`/`formatNextText`、`ctx.commands` 注入/注册与 `handle.commands`。工具 `video_status` / `video_next` 保留不变（模型仍可调用；终端用 `make.py next` / `series.py next`）。原生入口现在只依赖 `tools` 服务，`index.js` 不再等待/探测 `commands`。验证：`node tools/native_entry_selftest.mjs` 167 条断言 PASS；`node tools/native_entry_host_check.mjs` 在 DSH 0.4.0-rc.1 上 87 条断言 PASS（5 工具，无命令）；README / native-entry.md / package.json / compat_report 同步。
- **文档**：新增 `skills/video-studio/references/series.md`（合集概念、目录结构、`series.json` 字段、命令全流程、三档锁定/可覆盖清单、`series-overrides.json` 格式、有效剧本规则、S1–S5 判据与阈值、评审包与回执、发布物料、增量复用、已知边界）；`SKILL.md` 仅在「脚本入口」追加 `series.py`（不改写无关原文）；`pipeline.md` / `script-index.md` / `change-impact.md` / `final-review.md` / `change-experiment.md` 只做 series 条目与链接的增量补充；`README.md` / `README.en.md` 增加合集能力简介、最短用法示例与文件结构条目，徽章升 4.6.0；`marketplace-entry.json` 与 `locale/{zh,en}.json` 补充合集能力描述（保持既有自检/体检口径）。

### 测试与验收（本机如实记录）

- `python tools/ci_check.py -v`：仓库体检仍为 18 项，自检仍为 144 条口径；本次文档改动覆盖第 7 项（文档路径/链接）、第 11 项（常驻上下文 4199/4200 token，符合预算；纯增量受 5 token 余量限制，故 SKILL.md 只追加 `series.py`）、第 14 项（断言条数口径未变）、第 17 项（README 文件结构覆盖全部 scripts/tools/schemas/references）、第 18 项（文档命令行开关全部能在对应脚本找到）。
- `python skills/video-studio/scripts/series.py --help` 与各子命令 argparse 核对：文档中出现的 `series.py` 开关均在 `build_parser` 中存在。
- 合集层离线回归 `tools/series_selftest.py`（53 项用例）已实跑通过：**PASS 53 / FAIL 0 / SKIP 0**（离线、无 ffmpeg；已接入 CI repo job）；契约文件 `schemas/series.schema.json`、`schemas/series-style.schema.json` 已随本次交付落地；含真实端到端暴露的缺陷回归（7.10 S4 按设计 skipped 豁免、9.4 真实模板填写尾注不误判 unbound、9.5 帧保护、7.11 素材/hybrid 产物 S1 拦截、10.1 总时长与分集一致）。
- `python skills/video-studio/scripts/exec_locate.py --selftest`：**PASS 15 / FAIL 0**（新增 `FILMKIT_FFMPEG`/`FILMKIT_FFPROBE` 显式覆盖与 Windows WinGet Links 自动发现；旧终端 PATH 未刷新也能定位 ffmpeg）。
- 提交前独立审查补齐：`tools/series_selftest.py` 已接入 CI 的 repo job（Linux 装 fonts-noto-cjk；缺中文字体时预览/封面子项显式 SKIP，不冒充通过）；交付档 verify 在评审包生成失败时 `passed=false`/退出码 1（新增用例 9.3）；`_infer_qa_mode` 缺 G11/G12 证据时返回 `unknown` 而非 `quick`；`_atomic_write` 在 Windows 占用冲突下短暂重试并清理临时文件；`series_selftest.py` 用例 52 项。
- 独立审查发现并修复 3 处真缺陷并补回归：`add --insert-after` 因旧 `order` 最大被排回末尾（11.1b）；改 `film.json` 后不 `plan` 直接 `verify` 仍通过（现 S1 校验有效剧本新鲜度，8.2 增加断言）；禁止字段写 `null` 被放行（现出现即拒绝，4.2 增加 3 组 null 变体）。
- 既有单集 `selfcheck.py`（144 条）、`footage_selftest.py`、`changekit_selftest.py` 等未改判据与用例。

### 未验证 / 边界

- **真实多集 `render --full` 已实测（2026-12-28，本机 Windows + ffmpeg 9.1-full + edge-tts + faster-whisper small）**：2 集 1280×720@30 短样片《城市清晨》（30.09s / 31.21s）跑通 `new → propose → confirm A → plan → render --full → verify --strict --full-qa --review → receipt → publish`：render 2/2 成功（42.9s / 41.2s）；真实 G11 VMAF 97.09 / 97.11（SSIM 0.9980）、G12 ASR 召回 0.815 / 0.946、G5 −16.0 LUFS / −2.7 dBTP；verify S1–S5 全 pass、真实抽帧 6 张（`framesMissing=[]`）、生成评审包/模板；publish 生成 8 个文件。真实端到端暴露并修复：S4 曾把按设计 skipped 的 `signoff/G9/G14/G16/G17` 当未完成导致交付档永远失败；模板尾注 `<...>` 导致填完仍 `unbound`。
- **独立评审未发生**：系列评审包与 PACKET 模板只做生成逻辑与回执状态机验证（含按模板填写→`complete`→`next=done` 的自测，真实项目最终保持 `review/missing` 未评审状态），未派真实干净上下文评审者逐条回执；不得把 `verify` 机器通过当作独立终检完成。
- **未验证边界（2026-12-28 第二轮边界验证后更新）**：已真实验证 3 集 1920×1080 `--platform bilibili`（G17 pass、S1–S5 全 pass、9 帧抽帧、独立子代理评审通过）、2 集竖屏 1080×1920 `--platform douyin`（G17 pass、6 帧抽帧、独立子代理评审通过）、换字体族 serif 竖屏变体（首轮独立评审发现 outro 横线穿字与抽帧撞转场空窗两处阻断，修复后重渲重验并复审）、素材线/hybrid 拒绝（intake、work/footage.json、work/overlay.json）、独立评审回执写回 `REVIEW.md` 后 `receipt=complete` / `next=done`。
- **第二轮边界验证修复**：① 竖屏真实渲染 G13 10 处冲突（`_draw_statement` 1400/1180 与 `_draw_list` full 1620 宽度常量 + 含 tracking 行宽超出 SAFE）→ `scenes.py` 竖屏改用 SAFE/竖屏 profile 宽并按实际行宽收缩字号；② 3 集 bilibili ep01 硬切边界被 G9 误判单帧闪烁 → `render._qa_deep` 把 timeline 场景切点传给 `qa_frames` 的 `shots_json` 降级通道（只降级为 warning 并单列 `flicker_shot_cut`）；③ `work/footage.json`、`work/overlay.json` 未被 S1 检出 → 检测范围扩到 `work/`；④ `series.py` `totalDuration` 改为分集四舍五入之和（消除 0.01s 差）；⑤ `render.py` `timeline.voice` 改为取声线计划主声线（不再误落默认 Yunxi）；⑥ serif 变体首轮独立评审发现：`_draw_outro` 横线沿用横屏 840 上限在竖屏居中布局下穿字 → 竖屏跟随自身 `bottom` 并钳在 `_BODY_LIMIT`，outro 副标题宽改竖屏 SAFE；评审抽帧固定 12%/50%/88% 撞 wash 转场空窗 → `_extract_episode_frames` 改用 `lookrange.plan_range` 取时间轴场景中段（无合法 timeline 才回退分位）；回归：selfcheck 75/88 扩展、series_selftest 7.11 与 10.1 扩展（53 项）。
- **仍未验证/已知边界**：人类评审者与真实平台播放器/手机预览；真实竖屏平台 9:16 系列封面（系列 publish 仍只出 1920×1080/1146×717 封面，单集 out/publish 仍默认 B 站物料）；不同机器/Pillow/numpy 版本的金帧逐像素一致性（本机 numpy 2.5.5 与基线 2.5.4 不同，golden 检查按设计 skip）；G9 pil 路线音画同步对照因 cues 无 events 仍未判定；评审抽帧已改为场景中段（远离切点与转场窗口）。
- 本机 2026-12-28 真实 ffmpeg 下 `selfcheck.py`：**PASS 142 / FAIL 0 / SKIP 2**（SKIP 51/76 金帧因 numpy 版本与基线不同按设计跳过）；repo 组 falsify：**33 KILLED / 0 SURVIVED**。
- **只支持零素材自绘线**：素材线（footage）与 hybrid 集未纳入系列锚点；`intake` 模式为 `footage`/`hybrid` 或存在 `footage.json`/`overlay.json` 时 S1 判 fail；P0–P3 推荐范围仅覆盖零素材自绘线。
- **竖屏仍为 experimental**：`format.layout=portrait` 支持 1080x1920 / 720x1280 / 540x960，但未按系列逐集复核版式与节奏。
- **本机无 ffmpeg 时的评审抽帧降级**：若既无 `work/review/frames`/`work/stills` 既有帧、又无 ffmpeg，评审包 `framesMissing` 会列出缺帧集，PACKET 标「无抽帧→无法验证」，不会伪造证据。
- `publish` 只生成 `out/publish/` 本地物料，不自动上传、不调用平台 API；封面依赖字体与 `publishkit`，失败即报错（可 `publish.cover=false` 或 `--no-cover` 跳过）。
- 未在不同机器/字体/平台环境复核系列视觉一致性；也未验证 `series.json` 与 `style.json` schema 文件被编辑器/外部校验器的兼容性（执行校验仍以 `series.py` 为准）。

---

## 4.5.0 — 适配 DSH 0.4.0-rc.1：兼容判据放宽到 0.4.x（2026-12-27）

> 来源：本机 DSH Desktop 升级到 **0.4.0-rc.1** 后，插件被宿主以 `incompatible-version` 拒绝——
> `engines.dsh` 写的是 `>=0.1.0-rc.6 <0.4.0-0`，而 0.4.0-rc.1 在范围外。先分清“声明过期”还是“接口真变了”。

### 结论：0.4.0-rc.1 没改本插件用到的契约，属声明过期

- 逐条比对 0.4.0-rc.1 安装内的 `dsh-skill` / `dsh-tools` / `dsh-commands` / `dsh-skill-filesystem` 源码：`ctx.skills.registerProvider(create)` 的形参（`{ signal, invalidate }`）与候选/定义校验、`BUNDLED_SKILL_RANK=600`、`invocation: { modelInvocable, userInvocable }`、`tools.register` / `commands.register` 与执行流水线均未变；插件主路径仍不 import 任何 `@deepseek-ai/*` 包。
- 对照安装内升级指南 `docs/upgrade-guide/README.md` 的 v0.4.0-alpha.1 / alpha.2 / alpha.3 全部条目与本插件使用面：`ctx.on` 布尔第三参、关联服务键冒号化、`ctx.agentLoop.create`、`timer` → `std:timer`、Workspace/Forge/Client 槽位等均未被本插件使用（`native-entry.js` 的 `.on` 是 ChildProcess 事件，不是 Cordis 监听器），无需改运行时代码。
- 因此 `index.js` 只更新头部说明注释，改的是声明与证据：`engines.dsh` → `>=0.1.0-rc.6 <0.5.0-0`，`peerDependencies` 的可选 `dsh-skill-filesystem` 同步到 `<0.5.0-0`。上界没有直接开到 0.6：0.4.0-rc.1 已实测，0.4.x 其余版本按 `assumed` 记录并提示升级前先跑两个真宿主脚本。

### 声明与证据

- `package.json`：`version` 4.4.0 → 4.5.0；`dsh.compatibility.verified` 新增 `0.4.0-rc.1`（2026-12-27，evidence=`tools/host_contract_check.mjs`）；`assumed` 切分为 `>0.3.0-rc.4 <0.4.0-rc.1` 与 `>0.4.0-rc.1 <0.5.0-0` 两段（均为未逐一实测范围）。
- `README.md` / `README.en.md`：徽章、兼容性判据、已实测版本与“上界为什么是 0.5.0”说明同步；技能注册接口表改为 0.2.x / 0.3.x / 0.4.x。
- `skills/video-studio/references/native-entry.md`：真实宿主实测更新为 0.4.0-rc.1（`dsh-tools@0.4.0-rc.1` / `dsh-commands@0.4.0-rc.1` / `cordis@4.3.0`），保留历史实测语境。
- `docs/compatibility.md`：由 `npm run compat:report` 重新生成。

### 验收（0.4.0-rc.1 的真实运行时上）

- 放宽前：`node tools/host_contract_check.mjs` FAIL（宿主拒绝 `engines.dsh`）；放宽后 PASS：宿主 `evaluatePluginCompatibility` 判本包兼容，真 `SkillRegistry` 上 `list()` 列出 `video-studio`、`get()` 读出 8742 字与磁盘 `SKILL.md` 逐字节一致，带 config 的真实宿主路径通过。
- `node tools/native_entry_host_check.mjs` PASS：真 Cordis / ToolRuntime / NativeToolRegistry / CommandRuntime 上注册 5 工具 / 2 命令，宿主流水线执行 status/next/evidence/preview/experiment/review/history 与两条命令，`index.apply` 自动接入，99 条断言通过。
- `node tools/plugin_entry_check.mjs` PASS；`node tools/native_entry_selftest.mjs` PASS（180 条断言）；`python tools/ci_check.py -v` 18/18 PASS。

### 未验证 / 边界

- 未逐一安装验证 0.4.x 的其他预发布/正式版本，也未验证 0.5.0；`assumed` 已如实写明，不用版本豁免代替实测。
- 真实 GUI 中手动输入斜杠命令的端到端呈现、完整模型轮次自主选择调用工具仍未实测（与 0.3.0-rc.4 时的边界相同）；真宿主验证只覆盖注册表与流水线。
- 未改 `engines.node`（仍 `>=20`）：那是本插件自身 JS 的运行要求，DSH 0.4.0-rc.1 自己要求 Node `^24.22.3 || >=26.13.1` 是宿主安装约束，不跟着抬。

## 4.4.0 — 签核主体与无人值守可靠性（2026-12-25）

- **签核不再缺省成 user**：`gates.write_signoff` 要求显式 `by`，新增 `signer_kind`（`user`/`agent`/`policy`）与 `basis` 并写入 `work/signoff.json`；`render.py --stage accept`、`gates.py --accept`、`footage.py --stage accept` 缺 `--by` 直接失败。`by=user` 只能对应 `signer_kind=user`，制作代理复核用 `--by <名字>` 自动记 `agent`；无人值守自动验收用 `--signer-kind policy --by policy:auto --basis <依据>`，明确不是用户本人签名。旧记录缺 `signer_kind` 按 `by` 推断兼容。
- **只读预检**：`reviewloop.py check --work work --json` 在 `score` 前模拟回执与台账迁移，返回每条既有问题的 `legal_next` 与违规原因（如 `VERIFY_BEFORE_FIX`），不写盘、不消耗轮次；新模板 carried 项带 `legal_next`，`_instructions` 写明上轮 OPEN 只能先 RESOLVED、不得直接 VERIFIED，并提示先 check 再 score。
- **R1 原子刷新选项**：`reviewloop.py score --refresh-r1` 在本轮 passed 时自动调用 `render.py --stage review` 刷新派生 R1/QC（未通过不刷新；不传选项行为不变）。
- **未写账失败回执可受控纠错**：新增 `reviewloop.py score --amend`，仅允许对最近一轮且 `ok/passed/ledgerWritten` 均为假（典型：VERIFY_BEFORE_FIX 或字段误填）的回执修改后就地重算，不消耗新轮次；旧归档与历史记录保留并追加 `amended:true`。已通过、已写账、非最近一轮的回执仍返回 `RECEIPT_ALREADY_SCORED`；不传 `--amend` 行为与旧版一致。
- **无人值守入口**：`make.py auto --unattended` 未答问诊按推荐值补齐、首个候选自动确认、强制全量 QA 并默认 B 站经验平台；仅在 QA 成功后以 `policy:auto` 签核 `style/stills/release`（不签 `facts`/`review`，不冒充用户），随后生成评审包；`facts` 只能经独立事实核查员 `factcheck.py finalize` 以 `signer_kind=agent` 签署。
- **G9 片头片尾淡变误报修复**：渲染器无条件做片头 0.5s 淡入 / 片尾 0.8s 淡出（`render.py` `_render_range`），其连续淡变会触发闪烁二阶差分孤立峰（实测 t=22.133s、score 8.18、ratio 1.64、agree 1.0），而 `qa_frames` 的闪烁豁免只认设计转场窗口，不认这两个固有淡变窗口。`_qa_deep` 现将片头/片尾淡变窗口并入 `transition_windows`，窗口内候选按原 `FLICKER_AGREE_MIN` 门槛降级为 warning（计入 flicker_transition / flicker），不改 FLICKER_THRESH 或闪烁判定；代价是这两个窗口内的真实单帧闪会被降级为 warning 需人工复核。
- **无人值守时长波动容差**：`make.py auto --unattended` 对 brief 自动推得的"N 秒"下限加实测余量（至少 1 秒或 3%，取大者，如 22→21 秒）；brief 未写可识别时长时采用 `auto`（按台词实测，不设下限），避免 `--defaults` 落入 `at_least_3m` 让短片必挂 G15。显式 `--set duration:` 永远优先，非 unattended 行为不变。
- **seal 快照纳入最终交付摘要**：`seal.py` 封装时生成 `FINAL.json` 与 `FINAL-REPORT.md` 并计入 MANIFEST 文件哈希，内容含 gate 计数、独立评审分数/passed/delivery_allowed、问题台账状态与开放阻断、各签核的 by/signerKind/basis、`userReleaseSignoff`（只有 release 同时 `by=user` 且 `signerKind=user` 才为真，policy:auto 明确不算）；缺文件如实写未知，被改会被 `seal --verify` 抓到。
- **事实核查草表与闸控签核**：新增 `factcheck.py`：`draft` 从 film.json 抽取版本号/日期/数字/技术标识主张并查找来源命中行，输出 `work/FACTS-AUTO.md` 与 `work/factcheck.json`（无出处如实标 unverified，不补引用；装饰序号跳过；零主张拒绝 finalize）；独立事实核查员填 `work/factcheck.review.json` 后 `finalize` 校验 film/来源指纹与全员 verified，才写 `FACTS.md` 并以 `signer_kind=agent` 签 facts。facts 从 `--unattended` 的 policy 自动签核移除，必须经独立核查员签署。`make.py auto --unattended` 收尾自动生成草表。
- **自动评审/事实核查编排契约**：`references/review-loop.md` 新增 §3.1.3，写明宿主 agent 自动派干净上下文评审员/事实核查员的步骤、`check` 预检、`score --refresh-r1`、自动修订硬上限 3 轮、阻断未清零交用户、收口用 `seal` 等规则；`reviewloop.py`/`factcheck.py` 本身不调模型。
- **stat 数字卡 count-up 过冲修复**：`assets/scenes.py` `_draw_stat` / `_draw_stat_portrait` 的 `p=ease(...)` 在 `outBack` 下会短暂 >1，导致目标 178 实际显示到 190/196（与字幕“178 个目标”矛盾）。现对计数进度钳制到 0..1（仅数值显示，保留入场缓动）；实测修复后 l02 enter 帧显示 178。`factcheck.py` 只核查文本声明，渲染期数字过冲属独立评审发现并由本修复关闭。
- **文档与样例**：更新 SKILL.md、review-loop.md、final-review.md、delivery-gates.md、pipeline.md 的 `--by`/自动验收说明；新增 `tools/signoff_policy_selftest.py`（7 项）、`tools/factcheck_selftest.py`（3 项）；`tools/reviewloop_selftest.py` 新增 check/refresh-r1（跳过与通过）/amend 的 4 个用例（共 37 项）。

## 4.3.0 — 全面复审修复（2026-12-25）

> 本轮全面复审覆盖渲染编排、审片/发布、素材线、质检、声音路由、插件/契约/工具链六条线，共修复 39 条可复现缺陷（P1 10 / P2 29）；版本 4.2.0 → 4.3.0，证据与未决项见 docs/REVIEW-2026-12-25.md。

- **渲染/编排**：修复 `_apply_type_hold` 只有 hold 段平移导致后续非 hold 段重叠；`_scene_chunk_stamp` 纳入 `_no_subs` 防止 `--no-subs --resume` 复用带字幕分块；`batch` 补透传 `--qa-quick/--no-asr/--no-publish/--deterministic/--llm-routing/--llm-cache-min/--llm-output-budget/--reset-segments/--frame-chunks` 并把 `--plate` 加入互斥；`st_layout` 外挂 SRT/ASS 传 `max_hold=sub_max_hold`；G9 读取 `sync_info.blockers`（无 cues 不再 pass）；`render --stage review` 对第 2 轮仅 carried 种子的未填模板不再误记 R1 fail；TTS 缓存命中改比较 spoken_text 并修复自定义后端命中；`hybrid.py` 统一使用 `FILMKIT_FFMPEG/FILMKIT_FFPROBE` 解析结果，ffprobe 失败不再被吞成无音轨。
- **审片/发布**：`reviewloop.score` 空模板判据改读解包后的 body（包装回执可正常评分）；`make next`/`verify --delivery` 对 reviewloop 状态白名单化（no-packet / LOOP_STATE_INVALID / 未知状态不再落 done）；`prepare --reset-loop` 可归档损坏 LOOP；`make` 以 intake.json 的 brief 为唯一真源；`changekit.run` film 分支预检传真实 work（G17 时长超限不再 skipped）；`publishkit` 缺/坏 film.json 或 timeline.json 时结构化失败不写伪物料，简介按产线生成，物料带 verification，`verify_kit` 区分 verified/unverified/stale；`seal --verify` 校验 MANIFEST 结构（坏条目 rc2 不 traceback）。
- **素材线**：`_run_deep_check` 要求真实合法报告（缺报告/坏 JSON/坏结构 fail-closed）；`_clean_claim` 只认布尔声明，非法类型 F2/F3 fail；`load_footage` 按 schema 正则校验 sources[].id 与 lines[].id，阻断 `../` 路径注入，cut_shots 再校验 EDL id；transcribe 缓存键含解析路径与 mtime_ns；`audio.music_file` 相对 footage 目录解析；`jianying_check` 补齐空 materials 的悬空 material_id 与多 body 的 draft_id/关键字段一致性。
- **质检/测量**：qavmaf/filmcheck 拒绝 NaN/Infinity 阈值（不再恒 pass）；qatext 文字字段补 chapter/midcap/lead/by/sub；refscan 记录 frames_ok/frames_total/degraded，duration<=0/无镜头/全无帧返回 2 不写伪报告；qaasr `--limit-seconds` 按语音窗口裁文本并标 limited；sublint.weighted_cues 预留 min_dur 后不产生负时长/重叠；silhouette_qa 指标缺值且无 error 时记 skip；estimate 对非对象 footage 友好报错退出 2。
- **声音/路由/音频工具**：voicekit 明确 `lines[].voice > tts.voice（给出即整体接管）> design/style > 旧 script.voice(dict)` 的优先级，tts.voice 压过旧顶层单值（新增 `--selftest` 6 项）；llmroute `rule_only` 旧/无 content_hash 不再判 pass、costGate 数字字符串归一化、`--file` 支持 Windows 盘符绝对路径、record/declare-rule-only 配合 `--json` 输出纯 JSON；musicgen `--json` stdout 纯 JSON；sfxkit.render 不再捕获配方体内 TypeError 重试；audio_offset 修复短音频大 `--max-lag-ms` 越界、缺 ffmpeg 退出 2 且无 traceback。
- **插件/契约/工具链**：index.js 与 providers/flash.js 对齐 llmroute 的 routing 校验（stages/costGate/tier 的 null/[]、stages[].spec 数组等 11 例对称矩阵）；native.python 多词命令（如 py -3）告警回退，带空格真实文件路径仍可用；asset_license `--check` 真正只读（与 --credits/--ledger 冲突 exit 2）；design.schema.json 与 designkit.validate_design 对齐（music.mode=file 条件必填 file、key/scale、subtitle.align=null、voice.id/map 等，18 个变异对照）。
- **CI/证伪矩阵**：falsify `--scope` 改为 tools/mutants/scope.json 显式责任矩阵（repo 47 / skill 131，不重不漏覆盖 178），benched 按 scope 过滤（不再负数），`--only` 局部探测标 partial；新增 ledger:G17 的真实 script probe mutant 与 delta 组（142-144）；修复 py_compile 遗留变异字节码污染 `--env-skip` 基线的问题；falsify `--self-test` 23→24 项，docs/falsify.md 同步；CI 新增运行 render_core_selftest、platform_gate_selftest、asset_license_selftest、design_contract_selftest 的步骤。
- **跨平台测试**：四个新增 tools selftest 在非 tty（CI 管道）统一 UTF-8 stdio，避免 Windows cp1252 打印中文导致 UnicodeEncodeError；render_core_selftest 在无中文字体的 Linux repo job 对依赖字体的 st_layout 字幕窗口用例显式 SKIP（由自带雅黑的 Windows repo job 与装 fonts-noto-cjk 的 Linux job 覆盖），其余 10 项照常执行。
- **回归**：新增/扩充 tools/render_core_selftest.py（11）、tools/platform_gate_selftest.py（24）、tools/asset_license_selftest.py（19）、tools/design_contract_selftest.py（18）、tools/footage_selftest.py（25）、reviewloop_selftest（33）、review_integration_selftest（15）、changekit_selftest（6）、plugin_entry_check（23 类坏配置 + 11 例对称矩阵）、native_entry_selftest（180 断言）及各模块 `--selftest`（filmkit 24、sfxkit 17、musicgen 27、qaasr 20、qavmaf 12、sublint 15、voicekit 6、audio_offset 3、qatext、filmcheck 6、refscan 4、estimate 3 等）。

---

## 4.2.0 — 会话审计修复（2026-12-24）

- **声线/TTS 契约**：`tts.voice` 现有真实优先级（design.audio.voice < tts.voice < lines[].voice），文件存在 design 时旧顶层单值 voice 由 filmcheck 提前报 `removed_voice_string`；`tts.pronunciations` 读音词典与 `tts.backend_module`（本地模块自动加载）落地，tts 缓存键纳入 backend/读音文本，显示文本保持原文。
- **环境可靠性**：新增 `FILMKIT_FFPROBE`，preflight 启动即检查 ffmpeg/ffprobe；Windows 下 `filmkit.snap` 单帧抽图默认 `-threads 1`，规避 PNG Permission denied。
- **工作区/CLI**：make.py 写 `work/project.json` 绑定工程归属，冲突默认拒绝（`--allow-mixed-work` 显式接管，`--project DIR` 独立工程）；`auto --json-questions` 为只读最高优先级分支，stdout 仅一个 JSON（含错误结构化）；新增 `verify --delivery` 统一交付清单、`cover` / `publish-kit`（仅 B 站本地物料，不上传）与只读 `diff` 两版 film 变更。
- **静态门禁/默认值**：`derive_stats` 不再以 sub 当数字卡 label；hero/legacy 封面不再硬编码“00/01 · 开场”；precheck 对 items>6 给 list_capacity 警告（保守阈值，自定义 scenes 容量不在静态检查内）。
- **回归**：selfcheck 141→144 条（143 断言：契约、读音/后端缓存、题目 JSON/归属/封面）；文档与 README 计数同步。未做/调查项：G9 亮色候选误报缺原片无法复现，见 docs/G9-flicker-diagnosis-2026-12-24.md；章节增量主要提供 diff+既有 explain 路径。

---

## 4.1.0 — 全面复审补丁、素材/hybrid 路由与外部配乐契约（2026-12-20）

> 两部分内容一并随 4.1.0 发布：① v4.0.0 实际出片复盘的修补（原 Unreleased，见下）；② 2026-12-20 全面复审报告（docs/REVIEW-2026-12-20.md）的补丁。证据口径：已修项均附代码与回归；未闭环的「未修/待决」单列。

### 全面复审补丁（2026-12-20，见 docs/REVIEW-2026-12-20.md）

- **审片闭环模板守卫**：第 2 轮模板带入上轮未闭合项（`carried: true`）后，未填写的模板不再被 `score` 当评分归档并消耗轮次；只有出现维度分数 / `claimed` / 非种子问题时才算已填写。
- **`reviewloop.status` 不再信任可改写的顶层结论**：当前 `SCORE.json` 必须与 `history.archive` 归档原件一致且顶层 `passed/delivery_allowed` 与复算子结果自洽，否则 stale + `SCORE_MISMATCH`；`reviewloop_selftest` 24→26。
- **QC 报告结论行与门禁账本绑定**：自动结论行只有与 `gates.json` 可推导的类别一致时才归一化；把“未通过/有条件通过”原地改成“通过”触发 `QC_REPORT_CHANGED`。合法签核/R1/耗时刷新仍不使回执过期（test_13 改用真实 `gates.render_report`）。`gates.render_report` 兼容 ISO 字符串 `at`。
- **素材线门禁**：`--strict-qa` 计入通用质检 `errors` 与 `qa_report` 执行失败；F6 整轨静音不再判 pass；F3 坏水印声明/自相矛盾先于“可见区未知”的 skipped；`footage_selftest` 16→19。
- **帧级质检**：`qa_frames` 的 `judged` 只认同 kind 命中（异 kind 的 near 佐证不再冲抵），`require_sync` 在“同 kind 窗外 + 异 kind 近命中”时正确报未判；`--shots` 正式支持 timeline.json（`scenes[].shot_start/start`）、`{"shots":[...]}` 与直接 dict；`qa_frames --selftest` 仍为 25 项（新增断言并入锚点用例）。
- **渲染编排**：竖屏逐类停留触发上限时先缩放再单趟平移全部绝对时间，修复旁白/字幕越界（selfcheck #84）；`--segments` / `--only-stale` 真正隐含 `--resume`；`--batch` 始终透传 `--jobs`（显式 1 不再丢失）并给选择器补 `--resume`；多阶段重入把 `--segments` 重组为单个逗号值（#139）。
- **voice 失败关闭**：`voicekit` 在场但解析失败时带 `[voice]` 原因失败退出，不再吞异常回退后把 dict 传入 TTS；`_voice_arg` 解 `{default,map}` 对象形态的顶层 voice（#28）。
- **中文时长解析**：`propose._cn_number` 正确累加百位与零占位（一百二十秒=120、一百零五秒=105）；brief→intake→设计目标时长不再静默少算。
- **低 token 编排器**：`make.py next/auto` 对已定稿 footage/hybrid 不再要求零素材线的 film.json，直接给侧线命令；hybrid 默认形态 3 给 `footage.py → compose.py`，仅 `hybridForm=1` 给 `hybrid.py`；`auto --candidate` 与已确认候选不同明确停 2 并给切换命令；无 film.json 但给了 `--brief/--set` 时先完成问诊再按产线分流（#125）。
- **外部配乐契约闭环**：`design.audio.music.mode=file` 的 `audio.music.file`（及顶层 `music.file`）真正进入 `design_to_plan → audio_overrides → script.music`，`filmkit.music_plan` 识别并解析相对 film.json 目录的路径，`render.st_audio` / `_music_path` 与之同源；缺文件时明确报出所缺路径（#24）。显式 `work/music.wav` 兼容不变。
- **证伪矩阵加固**：`falsify` 的 `equivalent:true` 不再免检（照常注入、编译、跑探针，坏了/变红均 DIRTY，探针绿才记 EQUIVALENT）；`_baseline_runnable` 改为三态，基线崩溃/非零退出/伪造汇总不再记 ENV_SKIP；目标用例自身因缺 ffmpeg 记 FAIL（FileNotFoundError + rc=1 + 真实汇总）仍按 ENV_SKIP 处理，普通断言失败/别的用例报错仍是 DIRTY；self-test 5→13。
- **插件配置与入口**：JS（index.js / providers/flash.js）与 Python（llmroute.py）统一 schema 严格为数值 1、stages 仅已知阶段、capabilities 仅布尔/字符串/null、costGate 仅有限十进制；plugin_entry_check 非法配置 15→20 类。手写 frontmatter 解析拒绝未知双引号转义、重复键、tab 缩进、闭合引号后多余内容，并修正裸标量中撇号被当引号起点；`ci_check` 的 `t_manifest` 增加重复键/tab 检查与可选 PyYAML 真解析。
- **工具链边界**：`native-entry.resolveProjectFile` 用 realpath 复核项目内符号链接/ junction，指向项目外一律拒绝（native 桩自检 173→175）；`asset_license` 拒绝非布尔 `commercial`（"false"/"no" 不再被判可商用）、畸形 film/assets 结构化报错（#108）；`drift_check --json -v` 不再向 stdout 打逐条命中（selftest 13→14）；`refscan` 在全部抽帧失败时失败退出，不再输出 ok:true 的全 0 伪指标。

### 未修 / 待决（如实记录）

- `refscan.probe/scene_cuts` 对 ffprobe/ffmpeg 启动失败与“确实无切点”仍未区分，本轮只封住“全部抽帧失败”这一假绿出口。
- `ci_check --strict` 下 PyYAML 真解析仍属可选强化，未加入三方依赖白名单；frontmatter 的完整 YAML 兼容性仍由官方解析器与本仓库手写解析器共同约束。
- `tools/mutants/targets.json` 中 render.py 行号随源码位移自动刷新（`falsify --enumerate`）。完整证伪矩阵需 4 个 job 全跑，本机仅重跑 `--self-test` 与仓库级检查。

### v4.0.0 出片复盘修补（原 Unreleased）

> 来源：用本仓库 v4.0.0 生成 4.0.0 版本介绍片的实际全过程复盘。以下为工作树修复，不改变版本号；验证结果见本节末尾。

### 移除审片工作台（用户决定：无实用意义）

- 删除 `clients/workbench-core.js`、`clients/workbench-host.js`、`clients/workbench-client.js`、`tools/workbench_host_selftest.mjs`、`tools/workbench_client_selftest.mjs`、`tools/workbench_client_render_selftest.mjs`、`skills/video-studio/references/workbench.md`。
- `index.js` 去掉 `attachWorkbench` 与动态导入；`package.json` 去掉 `exports["./client"]`、`dsh.client`、`workbench:selftest` 与 `files` 里的 `clients`；`tools/ci_check.py` 的 JS 语法扫描 / 打包目录 / README 结构三处不再要求 `clients`（第 17 项汇总改为按目录名计数，不再用会越界的下标）；`.github/workflows/ci.yml` 去掉工作台 `node --test`；README / README.en / SKILL.md 同步（references 29 篇）。

### 修复

- **P1 · 中部标签缺省回退 sub 导致同一句在画面上出现两遍**（`assets/scenes.py`）：hero / statement / list / outro 的 `scene.get("midcap") or scene.get("sub")` 回退去掉——`sub` 本来就会画在底部字幕带，缺省再画一遍就是同帧重复文字（实测 11 段中招，预检报的是另一条无关近似，直到亲眼看帧才发现）。现在 `midcap` 不写则中部不画副标；`selfcheck` #120、qatext 注释、appearance.md / frame-qa.md 同步。
- **P1 · 审片回执被正常流程自己判过期**（`scripts/reviewloop.py`）：`gatesStateSha256` 排除 `signoff`（人工签核）、`R1`（由本回执的评分结果派生，要等 score 通过后重跑 review 才刷新）、`stale`/`proposal`（随阶段重跑变化）；机器质检门禁（G0、G4..G17）仍逐条绑定。`qcReportSha256` 改为规范化摘要：去掉生成时间 / 运行编号 / 门禁合计 / 人工签核行、整节人工签核与耗时台账、R1/signoff 派生行与「用时 xx.xs」计时，把自动生成的结论行归一为占位但逐行保留（手工追加伪造结论仍改变摘要）。修复前：签一次 review/release 或刷新 R1 都会让旧回执变 `GATES_STATE_CHANGED / QC_REPORT_CHANGED`，本次会话因此多跑了两轮评审。
- **P1 · `render.py --stage review` 的续跑与自动发放**：无 `REVIEW.json` 时自动调用 `reviewloop.prepare` 发放带 loop 绑定的模板；已发放但尚未填写的模板不再被 `reviewloop.score` 当空答卷归档消耗（`RECEIPT_TEMPLATE_UNSCORED`，不写盘、不计轮次）。`st_review` 生成的 manifest 排除 R1/signoff 派生门禁，且内容未变时复用已有 `packet.json / PACKET.md / REVIEWER-BRIEF.md`（不再因仅 `generatedAt` 变化改写包，导致刚通过的回执 `RECEIPT_STALE`）。
- **P1 · 深检告警与「同步未判」在 QC 报告里看不见**（`scripts/render.py`）：G9 detail 现在写入 `deep.json` 的 warnings 条数与摘要（完整清单在 `work/qa/deep.json`）；有 cue 但 0 条可判定（缺 `visual_at` / events）时不再记 plain pass，改记 `skipped`（`QA_REQUIRE_SYNC=1` 仍升级为 fail），detail 明写「同步未判」。
- **P1 · 提案闸执行太晚，白跑 TTS/配乐/混音**（`scripts/render.py`）：`--stage all` 原先依次跑 style→tts→score→beats→cues→sfx→audio，直到 frames 分支才检查 `--require-proposal`；现提前到 preview 与只读 explain 之后、任何出片阶段之前。
- **P2 · `make.py auto --json-questions` 没有 film.json 时不输出题目**（`scripts/make.py`）：改为直接调用问诊并输出问题 JSON（返回码 2），不再只提示「先写剧本」。

### 验证

- `ruff check .` 0 告警；`ci_check.py` **18/18**（第 2 项 JS 13 个；第 6 项 177 文件 / 2223 KB；第 17 项 29 篇参考文档 / 2 个插件模块）；`drift_check.py` 0 漂移 + selftest 13/13。
- `reviewloop_selftest.py` **24/24**（新增 test_13 签核/R1/R1 派生行不致 stale、test_14 未填模板不被评分消耗）；`review_integration_selftest.py` 6/6；`native_entry_selftest.mjs` 173 条断言；`plugin_entry_check.mjs` PASS。
- `selfcheck.py` PASS 139 / FAIL 0 / SKIP 2（#51/#76 金帧基线因本机 Pillow/numpy 环境指纹与录制基线不同而 SKIP，未重录；其中 #120 已按新语义通过；本次未重录任何金帧基线）。
- 复制本次介绍片工程到临时沙箱实测新流程：`--stage review` 自动发 round 1 模板 → 填回执 `score` 通过（85.6）→ 再跑 `--stage review` 后 R1 转 pass，`reviewloop status` 仍为 `scored-pass`、`stale=false`、`codes=[]`（修复前此处会变 stale 并被迫多评一轮）。

## 4.0.0 — 受控修改实验、平台交付门禁与最小审片工作台

> 仍只使用 DSH 已配置的模型通道；不新增直调模型 API 适配器，不锁定模型。渲染、混音、门禁底座不更换。

### 全面复审补丁（2026-12-19，见 docs/REVIEW-2026-12-19.md）

- **Windows 子进程文本解码**：11 处 `subprocess(..., text=True)` 补 `encoding="utf-8", errors="replace"`；原实现在 GBK locale 下遇到非 GBK 字节会让 reader 线程抛 `UnicodeDecodeError`、`p.stdout=None` 而 returncode 仍是 0。`ci_check` 第 5 项加 AST 守卫，`selfcheck` #141 加真实非 UTF-8 字节探针。
- **受控修改沙盒 TOCTOU**：`changekit.run` 将 `runId/revision/candidateSha256/designSha256/filmSha256` 写入 `META.tested`；`patch` 清除旧 tested；`apply` 逐项核对，篡改 candidate 或测试后改设计/剧本一律拒绝；写回与备份改临时文件 + `os.replace`。`changekit_selftest` 3→5 项。
- **静默复用与转义**：`compose.st_silent` 改为 `silent.json` 指纹 sidecar（每段 resolved 路径、fps、帧数、size/mtime），换素材/改 cut 必重拼；concat 清单复用 `filmkit._concat_quote`（路径含单引号可拼接）。
- **sfx.enabled=false 全局生效**：`st_cues` 不再登记 film.json / scenes.py / 页面导出去向提示点；`st_sfx` 清理旧 `sfx.wav`；`st_audio` 不混入旧 wav、不走 whoosh。
- **证据包截断计数**：`evidencepack._push` 只把超限被拒绝的行计入 `dropped`，per-source 上限按“已接受 + 已丢弃”判定；正常工程不再被标记 `truncated.evidence=True`，超限时 `dropped` 精确。`reviewloop_selftest` 修恒真断言并新增 `test_07_truncation_counts_only_dropped_rows`（17→18 项）。
- **编排与入口**：`make.py` 缺题提示正则从双反斜杠改回单反斜杠（`--json.missing` 能解析出题名）；`native-entry` 显式相对 `project` 锚定会话 workingDirectory（不再静默用 `config.projectRoot`；省略 project 仍用 config）；`changekit` design 实验 precheck 传真实 `--work`；`ci_check` 的 JS 语法/包面/README 结构检查纳入 `providers/` 与 `clients/`（19 个 JS、5 个插件模块）；`README.en.md` 同步 30 篇参考文档与 rc.4。
- **契约如实**：`film.json` 顶层 `voice` 的 `auto/jitter/max_distinct/rate_range/cps_band` 当前无消费者，`filmcheck` 改标 `inert_key` WARN（保留类型/长度校验）并指向 `design.audio.voice`；schema 描述同步更正。
- **漂移守卫**：`tools/drift_check.py` 豁免 DSH 运行时服务/事件名（`tools/commands`、`tools/result`、`tools/section/getSectionOrder`、`tools/fs/agents/workingDirectory`），消除 7 处误报并加自测（12→13 项）。
- **第二轮补完（用户确认执行原待决项 1–3）**：① `review.schema.json` 的 `dimension.required` 去掉 `score`（可省略=未评/null，仍要求 `evidence`）；`reviewscore` 对缺 id / 空白 / 非字符串的 issue 报 `ISSUE_ID_REQUIRED:issues[i]` 且 `ok=false`（不再用 `issues[i]` 兜底放行）。② `reviewloop.score()` 幂等重放优先用 `history.archive` 记录的目录（相对 root），修复带 `-xxxx` 后缀归档目录读错；旧记录无该字段回退 `round-%04d`。③ 回执绑定新增 `gatesStateSha256`（`gates.json` items 的 id/status/detail + bypassed 规范化摘要）与 `qcReportSha256`（QC-REPORT 内容摘要），写入 `binding` 与 `issued`；同 contentHash 下门禁状态或 QC 报告变化 → `GATES_STATE_CHANGED` / `QC_REPORT_CHANGED` + stale，不写台账；`prepare` 保留条件纳入两摘要；时间戳变化不影响摘要。`reviewloop_selftest` 18→22 项，`references/review-loop.md` 同步。
- **未修/待决**（不冒充已解决；用户确认第 4 项暂不做）：多阶段入口子进程统一超时（`render.py --stage a,b` 重入、`make.py`/`compose.py`）；`design.audio.voice.max_distinct` 与 `cps_band` 仍只是被携带未消费；film schema 未做 jsonschema↔filmcheck 自动一致性校验；`video_experiment` 的桩自测覆盖不足。
- **自检口径不变**：`selfcheck` 仍为 141 条（新断言并入 #65/#125/#141）；`ci_check` 仍为 18 项。
- **最终验证**：ruff 0 告警；`ci_check` 18/18；`selfcheck` PASS 139 / FAIL 0 / SKIP 2（#51/#76 金帧像素基线在本机 SKIP，≠ 通过）且日志 0 条 `UnicodeDecodeError`；`drift_check` 0 漂移 + selftest 13/13；reviewloop 22、integration 6、changekit 5、platform 27、native 173 断言、workbench 16 均通过。
### 受控修改与前后对照（阶段 2 补齐）

- 新增 `skills/video-studio/scripts/changekit.py` 与 Host 工具 `video_experiment`：对 `film.json` 或 `work/design.json` 的候选改动只在 `work/experiments/<id>/` 副本应用（JSON Pointer `set/delete`，禁止内部/保留键与越界路径）；`run` 用真实 `previewkit.py` 出前后静帧与联系表并对比 `filmcheck`/`precheck`；`apply` 必须用户明确同意并 `confirm:true`，且候选 `tested`、正式文件未被外部改动，写前备份。不修改正式文件直到显式应用。
- 边界：不支持 `scenes.py` 代码修改、正式 QA 或完整渲染；预览是固定 1080p/内置场景的离线合成静帧，竖屏或自定义场景可能不同。
- `tools/changekit_selftest.py` 3 项离线回归通过；真实 DSH rc.4 工具流水线 `create → patch → run → 未确认 apply 被拒 → 确认 apply + 备份` 通过。

### 平台交付规格接入（G17）

- `platformcheck.py` 以 `platforms.check_delivery` 为单一真源；`platformcheck.py --film … --work … --platform <id> --json` 输出检查单，优先级为显式 `--platform` > `film.json.platform` > `intake.json` 推断（推断始终带警告）。
- `precheck.py` 支持 `--platform` / `--work` / `--intake` 并输出 `platform` 块；`render.py --stage qa --platform <id>` 写入 G17（阻断型门禁），`make.py auto/verify --platform` 透传，`next/report` 与 QC 报告的 `## 三·六、平台交付规格（G17）` 可见。规格未核实、时长未知或尺寸未确认时记 `skipped`/未确认，不冒充通过；无平台时 `n/a`，不默认 generic。不自动上传发布。
- `platforms.py` 只增加公开 `canonical_id()`，未改任何规格数值或官方声明状态；`film.schema.json` / `filmcheck.py` 支持可选 `platform`。`tools/platform_delivery_selftest.py` 27 项回归通过，未做完整出片端到端 G17 实测。

### 最小只读审片工作台

- 新增 `clients/workbench-core.js`、`clients/workbench-host.js`、`clients/workbench-client.js`：无构建依赖的客户端 bundle，注册 `sidebar.panellist` + `main`（审片工作台）；Host 通过可选 `ctx.webServer` 注册三条只读 exact 路由（`auth: "required"`），聚合 `reviewloop.status` / `evidencepack.query`、回执/台账/SCORE/门禁/签核，显示问题清单、对应证据帧或联系表回退、阶段概览。
- 安全：不向浏览器返回任意绝对路径；项目仅来自受控根/工作区；图片限 `work/review/frames/` 或 `_sheet.png`，扩展名+魔数+大小+realpath 检查；只读、无写操作。
- 已测：Host/核心、bundle 契约、沙箱状态流共 16 项 Node 自测通过。**未验证**：未安装或重启运行中的 DSH profile，真实 GUI 渲染、真实 Cookie/鉴权与真实 workspaceRegistry 注入尚未实测；固定中文，未接 locale 字典。详见 `skills/video-studio/references/workbench.md`。

### 3.11.0 基线（本版一并纳入）

以下内容在本版前已经落入工作区，作为 4.0.0 的组成部分一并记录；版本号与兼容报告统一为 4.0.0：

## 3.11.0 — DSH 原生入口、审片证据包与结构化回执闭环

> 模型无关的能力增强：优先使用 DSH 已配置的模型与通道，不新增直调模型 API 的适配器；这些改动不更换渲染、混音或门禁底座。

### 阶段 0：兼容与配置边界

- **实测 DSH 0.3.0-rc.4**：真宿主契约脚本同时验证默认配置与带 config 的路径（配置块注入 + 能力降级提示）；`package.json` 写入 `verified: 0.3.0-rc.4`，保留 `<0.4.0-0` 上界。
- **示例路由改用官方模型 ID**：`deepseek-flash` / `deepseek-v4-pro`，并声明 `capabilities`（视觉、工具、结构化输出、长上下文）；`llmroute.py` 与路由块会提示 `review.final` 的视觉能力是声明支持、未声明还是不匹配。声明不探测账号可用性，模型可换。
- **说明提示词层边界**：`config.routing` / `mode` / `optionalModules` / `strictGates` 仍是给模型的建议；执行侧需通过 `--routing` / `--llm-routing` 或 `LLM_ROUTING_JSON` 读取同一份配置。不会切换 DSH 当前会话模型。

### 阶段 1：证据包与审片回执

- `skills/video-studio/scripts/evidencepack.py`：从现有时间线、验收帧、门禁、帧级/文字版式质检与预检生成 `work/review/EVIDENCE.json/.md`；按场景/时间查询，有界输出，记录来源 sha256 与过期检测；缺图/缺源明确标 skipped，不造证据。
- `reviewloop.py`：`prepare` 发放绑定当前材料的 `REVIEW.json` 模板并在同材料未评分时保留；`score` 原样调用 `reviewscore.evaluate`，叠加绑定、视觉证据、台账与幂等校验，写 `SCORE.json` 并归档；`status/history` 只读。无视觉证据时 visual 打分被拒；篡改 claimed、过期绑定、漏提上轮阻断项都不放行、不写回台账。
- `schemas/review.schema.json` 与 `references/review-loop.md`：回执字段契约和使用说明；不改 reviewscore/issueledger 原有规则。
- `render.py --stage review` 生成证据包；带 loop 绑定的回执走 `reviewloop.score`，不再用裸复算覆盖 `SCORE.json`。旧式无 loop 回执保留原复算路径。
- `make.py next/fix` 保持只读：模板待填、无回执、复算不通过或过期时优先显示审片阻断与下一步，不因人工签核齐全误判 done。旧工程无 REVIEW/SCORE/LOOP 文件时行为不变。

### 阶段 2：DSH 原生只读入口与局部预览

- `providers/native-entry.js`（可选、零第三方依赖，由 `index.js` 动态接入；异常不影响技能）：Host 工具 `video_status` / `video_next` / `video_evidence` / `video_preview`，斜杠命令 `/video-status` / `/video-next`。工具/命令经 rc.4 真 Cordis ToolRuntime、NativeToolRegistry、CommandRuntime 实测。
- `video_preview` 必须 `confirm:true`，只写新建的 `work/native-preview/run-*`，受控调用 `previewkit.py` 生成少量静帧/联系表；有超时与取消，不覆盖 out/ 与已有产物，不是正式成片。
- `present` 在 DSH rc.4 是模型侧工具而非 `ctx.present` API；本版不伪造交付事件，交付仍由模型调用内置 present。
- Node 桩自检 165 项校验；真实 rc.4 宿主验证 74 项校验（含经 `index.apply` 自动接入）；`tools/reviewloop_selftest.py` 17 项、`tools/review_integration_selftest.py` 6 项通过；仓库体检 18 项全过，技能自检原有结果不退化。Windows 2 项环境相关金帧基线跳过（未执行不等于通过）。
- **未验证范围**：真实 Web GUI 手工输入命令的呈现、完整模型轮次自主调用、远端执行主机实际联调；这些不写成已通过。

### 阶段 3：平台交付规格接入（G17）

> 只接线与标注不确定性：不新增平台官方数值、不联网核对最新规则、不自动上传发布。判定全部委托 `platforms.check_delivery()`（单一真源）。

- **`scripts/platformcheck.py`（新增，纯标准库）**：平台解析优先级为显式 `--platform` > `film.json` 的 `platform` 字段 > `work/intake.json` 的 `platform`（`intake.detect_platform` 关键词推断，带 `platform_inferred` 提醒，不算显式确认）；都没有 -> `status=n/a`（不默认 generic）。`check()` 真正执行 `platforms.check_delivery`，并补充来源/未确认项：`duration_unverified`（没有实测或排轴时长）、`size_unverified`、`spec_observed_not_official`、`spec_inferred`、布局安全区/字幕带超出平台经验安全区的提醒。有未确认项记 `skipped` 而不是 pass。CLI 支持 `--film/--work/--platform/--width/--height/--duration/--json/--out/--strict`，`--out` 生成不声称官方最新的交付检查单（不自动上传）。
- **`platforms.py`**：只新增公开的 `canonical_id()` 包装（别名 -> 规范 id，未知仍抛 ValueError），不改任何规格数值或 `check_delivery` 判据。
- **`precheck.py`**：新增 `--platform/--work/--intake`，`platform` 块与 `platform_*` 行进入 JSON/文本结果；静态预检尺寸取 `film.video`、时长只取 `work/timeline.json` 的 total（没有就 `duration_unverified` 并 skipped，不按字数猜）；无平台写 `platform_absent` 警告，`check_delivery` fail 与未知平台是 error 行（退出码 1）。
- **`render.py --stage qa` / `all`**：新增 `--platform` 与 `_qa_platform_gate`（账本 `G17`，阻断型 fail）：用 probe 实测宽高与 `format.duration` 执行 `check_delivery`，平台块写入 `work/gates.json` 的 `platform`、`work/platform.json` 与 `out/QC-REPORT.md` 的「三·六、平台交付规格（G17）」专节（目标平台 / 平台来源 / 规格来源与快照 / 安全区经验值 / 缺口与建议）；`_reload_ledger_from_disk` 同步恢复旧账本的 platform / llmCost 摘要，accept 不会把它们擦掉。`--batch` 透传 `--platform`。
- **`make.py`**：`auto/verify` 新增 `--platform` 透传（同时进 `RENDER_ARG_ALLOW`）；`next` 只读打印平台摘要与 `platform` JSON 字段（intake 推断标未确认）；`verify` 成功后摘平台结论；`report` 摘 `| 目标平台 |` / `| 平台结论 |` / `| 平台缺口 |` 与 `G17` 行。
- **契约与文档**：`schemas/film.schema.json` 增加可选 `platform` 字段；`filmcheck.py` 校验类型并在 `check_cross` 用 `platforms.py` 判定 id/别名（未知报 `bad_platform`）；platform 字段随 film.json 进入 content_hash，改平台会让旧签核失效。README / README.en / `references/precheck.md` / `delivery-gates.md`（新增 §3.11）/ `quality-gates.md` / `script-index.md` 已更新；SKILL.md 仅把 G 编号范围改写为 G0/G10–G17（不增加常驻预算）。
- **自测（`tools/platform_delivery_selftest.py`，纯标准库，27 个 unittest 用例）**：覆盖解析优先级/别名/非法值、pass、尺寸/比例/时长 fail、时长上限未核对/时长未知/尺寸未知 skipped、无平台 n/a 且账本 skipped、intake 推断警告、observed/inferred 规格警告、安全区经验值提醒、precheck（film/intake/显式覆盖/未知平台/缺时长/--strict）、filmcheck 与 schema、GateLedger/QC 报告渲染、make next 摘要、CLI 退出码与 `--out` 检查单。
- **验证范围**：上述自测 27/27 通过；`python -m ruff check .` 通过；`python tools/ci_check.py -v` 在本分支上受其他进行中改动影响的结果以主线程最终复核为准。未做真实成片端到端 G17 验证（本项只跑模块级/接线测试）；未核对平台官方最新规格、未修改安全区经验值。

## 3.10.0 — 适配 DSH 0.3.0：兼容判据改在真实宿主上验

> 来源：本机 DSH Desktop 升级到 **0.3.0-rc.1** 后，插件被整行禁用，界面上只显示
> "已安装但未启用"。`list_bundles` 给的是 `incompatible-version`：
> `engines.dsh` 写的是 `>=0.1.0-rc.6 <0.3.0-0`，而 0.3.0-rc.1 在范围外。
> 关键判断是：这到底是**声明过期**还是**接口真变了**——两者的处置完全不同。

### 结论：0.3.0 没改 `SkillProvider` 契约，所以是声明过期

- 逐条比对了 0.3.0-rc.1 的 `dsh-skill` 源码与升级指南里与技能相关的条目：
  `ctx.skills.registerProvider(create)` 的形参（`{ signal, invalidate }`）没变；候选字段
  （`name/description/invocation/source/provider/rank/locator/path/resourceBase`）没变，
  `invocation` 仍是 `{ modelInvocable, userInvocable }` 布尔对象；`list()` 仍接受
  `{ candidates, complete }`；`get()` 仍返回 `SkillDefinition | undefined`；`BUNDLED_SKILL_RANK`
  仍是 600。插件主路径不 import 任何 `@deepseek-ai/*` 包，所以版本升级也带不进新的依赖面。
- 因此 `index.js` **一行没改**（只把头部注释里的 "0.2.x" 补成 "0.2.x / 0.3.x"），
  改的是声明与证据：`engines.dsh` → `>=0.1.0-rc.6 <0.4.0-0`。
- 上界没有直接开到 `0.5.0`：0.3.0 是实测过的，0.4 的契约没人验过，留着这条线才有意义
  （下次大版本升级会像这次一样先被拒，再按实测结果放宽）。

### 新增：`tools/host_contract_check.mjs`（兼容判据不再只靠桩）

> 上一版把 `plugin_entry_check.mjs` 当兼容性哨兵，但它用的是**自造的 ctx 桩**——
> 只证明"入口跑得通"，证明不了"宿主的校验器收得下这些返回值"。这次被拒的正是后者。

- **判据只有一份，就是宿主里那份**：从 `DSH_INSTALL_DIR` 指向的**正在运行的**安装里 import
  真实的 `dsh-app-boot` / `dsh-skill` / `cordis`，先调宿主的 `evaluatePluginCompatibility()`
  判本包 `package.json`，再 `new cordis.Context()` + 挂真 `SkillRegistry` + 调本包 `apply()`，
  走真注册表的 `list()`/`get()`，断言 `video-studio` 能被列出、正文与磁盘 `SKILL.md` 逐字节一致。
  脚本里没有第二份 semver 判定、也没有第二份候选校验——复刻判据等于承认判据不可信。
- **asar 自动换运行时**：DSH 装在 `app.asar` 里时普通 node 连 `package.json` 都读不到，
  脚本检测到路径含 `.asar` 就用 `DSH_NODE_EXECUTABLE` + `ELECTRON_RUN_AS_NODE=1` 重跑自己
  （带 `DSH_HOST_CONTRACT_REEXEC` 标记防递归），用户不需要手工拼这串环境变量。
- **三档退出码**：`0` 真跑且通过 / `1` 真跑但契约不成立 / `3` 没条件真跑（没设
  `DSH_INSTALL_DIR`、拿不到宿主模块）。`compat_report.mjs` 认这个口径：退出码 3 记 `not-run`，
  **不折算成 pass**。
- 同时进 `dsh.compatibility.verified`（`0.3.0-rc.1`，evidence 指向本脚本），`assumed` 按
  实测点重新切段；新增 `npm run host:contract`。

### 修：`ci_check` 第 17 项一直是空转的（新增工具时被抓个正着）

- 加完 `tools/host_contract_check.mjs` 后，README 的「文件结构」块里没有它，第 17 项
  （包面清单完整）**照旧 PASS**。根因是 `groups` 里存的是 `glob()` 生成器：
  `empty_groups = [... if not list(files)]` 先把它耗尽，随后 `for files, pat in groups`
  遍历到的四个生成器全是空的——脚本、工具、契约三组的登记检查一条都没跑过。
- 修法：建表时就 `sorted(...)` 落成 list，`empty_groups` 与计数都从同一份数据取。
  修完之后本项立刻红了（"README 文件结构块漏列 1 项：tools/host_contract_check.mjs"），
  补上 README 条目才转绿——这才是它应有的行为。
- 判据一修好，`tools/mutants/benched.json` 里给 `ci:17` 的那条"证明不了"就该退休：补上
  mutant `m-ci17-surface-missing-tool`（把 README 结构块里的 `tools/golden_frames.py` 改成不存在的
  名字），`falsify --run --only m-ci17-surface-missing-tool --scope` 实测 **KILLED**。
  benched 从 6 条降到 5 条——"证明不了"的清单变短，才算真修好。

### 验收（0.3.0-rc.1 的真实运行时上）

| 项 | 结果 |
|---|---|
| `node tools/host_contract_check.mjs` | PASS：宿主判本包兼容；真 `SkillRegistry` 上 `list()` 1 个技能、`get()` 8619 字与磁盘一致 |
| 同一个脚本在 `engines.dsh` 未放宽时 | FAIL（正是被拒的那条：`requirements: {engines.dsh: ">=0.1.0-rc.6 <0.3.0-0"}`），证明它不是"永远绿" |
| 同一个脚本在无 `DSH_INSTALL_DIR` 时 | 退出码 3 + "未执行，不等于通过"，`compat_report` 记 not-run |
| `node tools/plugin_entry_check.mjs` | PASS（入口 / 配置面 / 诊断 / 契约回归全过，行为与 3.9.3 一致） |
| `python tools/ci_check.py` | PASS 18 / FAIL 0 / SKIP 0（第 17 项修好后重跑） |
| `npm run compat:report` | 三行执行记录：入口 pass / 真实宿主 pass / 仓库体检 pass |
| selfcheck | **141 条不变**（本版不碰产线代码，只动插件声明与仓库工具） |

### 没做的事（写清楚，免得下次又猜）

- **没改 `engines.node`**：DSH 0.3.0 自身要求 Node `^24.22.3 || >=26.13.1`，而本插件的
  `engines.node: ">=20"` 描述的是"插件自己的 mjs 要能跑"。跟着宿主抬到 24 会让
  Node 20/22 上的 `npm i` 直接报错，而插件那部分代码根本不依赖 24。README「环境前提」已写明
  真正的约束来自宿主。
- **没把 0.2.3 ~ 0.3.0 的每个预发布版都装一遍**：`assumed` 里按实测点切了段，
  没有实跑过的范围就写"未逐一实测"，不假装验过。

## 3.9.3 — 门禁证伪矩阵：从"全绿"到"每条检查都能变红"

> 来源：对 141/141 + 18/18 全绿基线做的一次质量复核。changelog 里 3.8.0 / 3.9.1 / 3.9.2
> 连续三个版本都在修同一句话——"看着过了、其实没查"。全绿只证明判据没在被测输入上报错，
> 证明不了判据**会失败**：v3.9.1 全绿时仍挖出 16 个真缺陷（含 G5 判据比文档宽 4 LU、
> 评审两个核心维度整块缺席仍 passed）。所以这一版不加第 142 条断言，而是让每条现有检查
> 当着你的面失败一次。

### 新增：`tools/falsify.py` 门禁证伪矩阵

- **目标从代码枚举，不认手写清单**：selfcheck 的 `CASES`（141）、`ci_check` 的 `checks`
  （18）、账本判据 id（`lg.ok/fail/skip("G…")`，15）共 **174** 个目标，由 `--enumerate`
  用 ast/正则从源码抽出来写进 `tools/mutants/targets.json`。
- **每个目标 ≥1 个 mutant**，mutant 只准改生产代码（`selfcheck.py` / `ci_check.py` 在
  `PROTECTED` 里，改了直接 DIRTY）；`find` 必须在目标文件里恰好出现 1 次。
- **三重防自欺**：① 补丁后必须能编译，语法炸记 DIRTY 而不是 KILLED；② 目标用例必须
  **自己**报 FAIL（按汇总行的 PASS/FAIL 数字判，不搜 "FAIL" 子串——汇总行本身就含 "FAIL 0"）；
  ③ 每次另跑哨兵用例 `--case 1`，它必须仍然 PASS，否则说明你把 import 环境弄炸了，同样记 DIRTY。
- **测试文件指纹**：补丁前后对 `selfcheck.py` / `ci_check.py` 做 sha256，变了即 DIRTY。
- **benched 单列**：证明不了的写进 `tools/mutants/benched.json`（理由 + 证据位置），
  报告里单列并打印数量——**benched != pass**；`--strict` 只对"说得出却没做到"的
  幸存/MISMATCH/DIRTY/ERROR 报错（benched 已显式承认，不再重复计失败）。
- **工具自己也要被证伪**：`--self-test` 五条负例（no-op 必须 SURVIVED、改测试必须 DIRTY、
  语法炸必须 DIRTY、伪造 FAIL 行 + 汇总 FAIL 0 不算 killed、真 FAIL 行 + 汇总 FAIL 1 才算
  killed），CI 里先跑自证再跑矩阵。
- **对抗组默认不并入主矩阵**：`group=review` 的三条 mutant 用 `expect` 声明"预期就是
  SURVIVED/DIRTY"，它们证明的是工具能识破伪造，不该参与"每条检查都能被杀死"的结算
  （`--include-review` 才并入）。

### `selfcheck.py` 加 `--case` 子集选择

- `--case 3,30,t_gates`：编号全等 / 函数名 / 名字子串。纯数字只做**编号全等**——写前缀会让
  `--case 1` 顺带跑 10~19 与 100~141，变异测试就会把"目标用例没跑"错记成"跳过/通过"。
- 未知选择器 `exit 2`，`--case` 一条都没选中也 `exit 2`（按"没查"处理）。
- 用途：注入 mutant 后只跑该红的那一条，整轮耗时从 40s 降到亚秒级，矩阵才可能在 CI 里跑。

### 被矩阵逼出来的补口

- **`gates.merge_status` 一直是"不可能失败"的绿**：它的口径（fail > skipped > pass）
  只写在 docstring 里，把 SKIP 分支提到 FAIL 前面（旧 bug 原样复活）时 #30 照样 PASS。
  #30 补外部契约断言：7 种非空组合的最坏档 + 未知状态 fail-closed，不绑实现细节。
  实测：该 mutant 注入后 #30 立刻变红。

### 基线（口径不变）

- `selfcheck.py` **141 条**（新增断言并入 #30，条数不变）；`ci_check.py` **18 项**；
  `ruff check .` 0 告警；Python 3.9 语法兼容；金帧基线未变。
- CI 按 job 拆分矩阵：skill job 跑 `--group alpha,beta,gamma`（有 ffmpeg + 中文字体），
  repo job 跑 `--group lead,gamma`（github runner 没有 ffmpeg，跑 ci_check 的 18 项）。
  两边都带 `--env-skip --scope`：
  - **ENV_SKIP**：基线探针在本机就 SKIP、或**注入后目标用例本身 SKIP** 的目标
    （缺 ffmpeg / npm / 字体、跨机字体指纹不同导致金帧基线不可比）单列，
    **不算被杀掉、也不算通过**——不装依赖的 job 不该声称"杀掉了这条判据"。
    3.9.3 首次推送实测：Linux runner 的中文字体指纹与本机不同，`sc:51`/`sc:76` 的金帧
    比对整体走 SKIP 分支，却被旧判定记成 SURVIVED（假门禁），已修；
  - **`--scope`**：UNCOVERED 只按本次选中 mutant 的责任范围结算，否则 repo job 会因
    "没跑 selfcheck 的 125 条"永远红，那不是漏网而是另一个 job 在跑。
  本地全量跑（不带 scope）语义仍是"174 个一个都不能少"。

### 证伪矩阵实测（174 个目标 / 175 条 mutant）

| 指标 | 数字 |
|---|---|
| 目标（selfcheck 141 + ci_check 18 + 账本 15） | **174** |
| mutant 总数 | **175** |
| KILLED | **172** |
| SURVIVED（仅对抗组，按 expect 声明） | 2 |
| DIRTY（仅对抗组，改测试本体被拒） | 1 |
| 已证伪目标 | **168** |
| benched（证不了，附理由 + 证据行号） | **6** |
| UNCOVERED | **0** |
| 全矩阵耗时（jobs=2） | ≈ 233 s |

benched 六项各带理由：`sc:9` / `sc:47` / `sc:86`（用例纯内联复刻，不经过生产代码）、
`ledger:G4` / `ledger:G6`（判据写成条件表达式，falsify 的 ledger 正则抓不到，且没有用例
观测那条 verdict）、`ci:17`（实测删掉结构块里的一行后 t_surface_complete 仍 PASS——
这是被判据自身的缺口，先记账）。

分组结果：alpha 70/70、beta 67/67、gamma 13/13（ledger 13/15）、lead 18/18（ci 检查）。

## 3.9.2 — 渲染与会话复盘：逐字显现的两个排版错位 + 五处"门禁看不见"的补口

> 来源：一次真实成片会话（7 分 54 秒，73 句）。用户的反馈只有一句——"某一帧最后两个字
> 会重合一下，之后又变好"。顺着这一句挖出了 2 个渲染器缺陷、5 处门禁盲区。
> 口径不变：只加不改；selfcheck 仍 **141 条**（新断言并入 #98/#120/#127/#129，#141 与
> 体检 18 项、drift 0、ruff 全绿保持不变）。金帧基线**未变**（fixture 不含显现期帧，
> 属覆盖缺口，已在 #120 用逐帧断言补上）。

### P0 · 渲染 · 逐字显现：淡入字压前一个字 + 整行每字重排一次

- **字距漏算**：`_draw_statement` / `_draw_quote` 把正在淡入的字放在
  `x0 + _text_w(seg)`，而 `_draw_text` 开字距时每个字推进是 `字宽 + tracking`。
  `_text_w` 不含字距 —— 实测 tracking=7.0 px、8 字行**重叠 56 px**，肉眼就是
  "最后两个字重合一瞬，随后又变好"（并入整行绘制后回到正确位置）。
- **整行重排**：版式锚点按"已显字数"算宽度再居中，于是每多显一个字整行就重排一次。
  实测 8 字标题左缘 908 → 432，**每步约 59 px**，画面在抖。
- 修法：新增 `_text_advance()` 作为"文字推进量"的**单一真源**（逐字累加字宽+字距），
  两个拆分绘制点共用；显现锚点改为按**整行最终宽度**算，显现期间零重排。
- 实测：左缘位移 60 px → 0；G9 闪烁候选 20 → 1；VMAF 97.06 不变。

### P0 · 门禁 · G13 采样窗口落在显现结束之后（为什么三轮 QA 都没看见）

- `qatext._scene_frames` 只取 0.35/0.55/0.8，而语句/引文的显现期在
  `min(1.6, dur*0.45)` 秒内结束——5.5 s 的段在 29% 处就显完了，三个采样点
  **结构性地**落在显现之后。56 px 的重叠因此连过三轮全量 QA。
- 修法：前置 `REVEAL_FRACS = (0.05, 0.10, 0.18)`；负例回归并入 #98（旧渲染器必须判 fail）。

### P1 · 五处"机器一条不报、只能靠人眼"的盲区

- **同帧重复文字**（qatext）：中部标签缺省回退 `sub` 时，同一句在中部与底部各画一遍。
  旧判据只算几何相交，不报"信息说两遍"。新增归一化文本比对 → warning（不升级 error：
  老剧本没有 midcap 是既有行为）。
- **字幕复述同屏其它层**（precheck，0 帧）：本次会话 73 句里 15 处 sub 与大字/条目/
  步骤/标签复述，靠独立评审连开 7 轮人工扫。新增 `sub_repeats_other_layer`
  （归一化 + 包含关系 + difflib ≥ 0.7）。
- **标题数量词与实际条目数矛盾**（precheck，0 帧）：实测同一部片里"缓存三件套"列 4 项、
  "不做的 8 项"列 4 条、"两条修法"列 3 条。新增 `count_vs_payload`：只认标题**尾部**
  的数量词（"一条命令，只渲两段"这类不当计数），compare 按栏数算、chart 跳过
  （标题里的标量总和与 series 条数不是一回事）、"1 个"不当计数。
- **口播预算不看 `target_mode`**：`at_least`（"不少于 N 分钟"）是下限，超长不是缺陷，
  旧逻辑每次刷一条"超出 237%"的假告警。现在按 at_least / at_most / 其它三态分别判。
- **`seal --verify` 只验包内一致性**：重新出片后旧封存包仍打印 `SEAL OK`，包里其实是
  上一版成片（本次实测，靠人工比对 runId 才发现）。现在读 `work/gates.json` 对照
  runId / contentHash，过期打 `[WARN] 快照已过期`（判定仍 0：旧包本身没坏）。
  MANIFEST 新增 `sourceContentHash` 记录封存时的渲染内容指纹，**不**并入包指纹
  （避免改掉既有 schema=2 快照的复算口径）。

### P2 · 可读性与静态检查口径

- **G9 子项状态**：同步"没判"时 detail 由"同步未判"改为"同步 n/a（没写 visual_at）"，
  避免与 pass 并列时被读成"都查了"。
- **`filmcheck` / `precheck` 新增 `--scenes`**：项目自带渲染器时，容量/采集契约必须
  读**那一个文件**；旧实现固定读内置版，等于在验另一份渲染器。
- **seal 输出措辞**：`contentHash` → `包指纹 packageHash`，与 QC 报告里的"内容指纹"
  区分开（本次会话里这两个同名不同义的值让人误读了一轮）。

## 3.9.1 — 独立复审：16 处"看着过了、其实没查"的收口

> 五域并行复审（渲染 / 音频 / 素材线 / 门禁 / 编排与插件），只修会让用户拿到错结果、
> 或让门禁把"没查"写成"通过"的问题；selfcheck 仍 **141 条**（新断言并入既有用例，
> 不虚增条数）、体检 **18 项**、drift 0、ruff 全绿。

### P0 · 渲染 · 逐段指纹漏渲染字段，`--resume` 会复用画错的段

- `_scene_chunk_stamp` 的字段白名单只有 `type`，而 `scenes.py` 按 `scene_type` /
  `scene_variant` / `scene_decor` / `scene_layout` / `scene_phase` 派发绘制器与版式，
  还直接读 `theme` / `lead`；剧本级 `title` / `end_text` 同理。这些字段改了，指纹不变，
  `--resume` / `--segments` 原样复用上一版的段——成片"这一段画面和旁白对不上"却退 0。
  实测：只改 `scene_type`，stamp 完全一致。
- 更隐蔽的是 `grammar` 会按**前一段**的 chapter/类型降权决定本段构图：改前一段就能让
  后一段换构图，而那段自己的 id/text 没变，恰好绕过全部旧字段。
- 修法：白名单补齐（含 `title`/`end_text`），并加一条 **AST 漂移护栏**——`scenes.py` 里
  `scene.get(...)` 读到的键必须落在白名单或派生字段集合内，将来场景代码多读一个字段
  而指纹没跟上，自检直接红。

### P1 · 五条主路径 / 假绿

- **`intake --defaults` 气质默认与配色锚点互斥**：tone 默认"明亮活泼"（浅底），brief 里
  一句"深蓝"就把底色锁到暗侧，两条约束无解——文档主路径 `make.py auto --brief "…深蓝"`
  **必然失败**，报错还反过来劝用户"去掉配色要求"。现在按原话推气质：有气质词按词，
  否则跟着配色锚点的明暗走（暗侧→深色专注，暖纸→明亮温暖，其余浅色→明亮干净）。
  实测 4 组 brief（深蓝 / 暖纸 / 无 / 深色）全部 0 互斥。
- **`make.py` 并排图写死 `rev1`**：改过稿再提案是**追加** rev2（历史要留），提示却指向
  上一版旧截图；work 只剩 rev2 时指向空文件。新增 `_compare_hint()` 按实际 rev 走。
- **G5 响度判据比文档宽 4 LU**：判据是 −19~−12，标题与文档写 −16±1，于是 −18.6 / −12.4
  都记 pass（后者已比目标高 3.6 LU，人声发炸）。收到 −17~−15，±0.5 内不额外提示。
- **评审核心维度缺席仍算通过**：`story`/`visual`（各 2.0 权重）全写 null、其余六维 90 分
  也 `passed=True`——8 维里最贵的两个整块没评。新增 `REVIEW_CORE_DIMENSION_UNSCORED`，
  核心维度缺分即不成立（非核心维度仍不拉低分母）。
- **素材线 `--stage all` 首跑必失败**：`ORDER` 里 probe 在 fetch 之前，纯 `url` 素材还没
  落地时 probe 把所有源判成缺失直接中止，fetch 根本没机会跑；混合源时 probe 先写
  `sources.json`（远程源没 dur），fetch 后不刷新，F1 在 qa 里永远 skipped。fetch 提前
  （它不读 `sources.json`，无副作用），并同步文档与自检（自检改为读模块真实顺序）。

### P1 · 机读契约与只读承诺

- **`make.py auto --json` 的两条失败路径污染 stdout**：缺必答题、`--set` 写错题 id 都直接
  print 人读文本，编排方 `json.loads(stdout)` 必崩。`_fail` 与缺答案分支改为"stdout 一条
  JSON + 人读文本走 stderr"。
- **`make.py fix` 违背"绝不写盘"**：默认 `write_log=True` 于是在 cwd 建出
  `work/logs/explain.log`，且没传 `work=`，`--work mywork` 时日志落到 `./work/logs`。
  改为只读 + 跟 `--work` 走；失败提示里的日志路径也改成实际路径。

### P2 · 其余收口

- **`CMX3600` 空档写成 AX 事件**：文档与 docstring 都承诺空档补 `BL`，实际所有事件共用
  `reel="AX"`——导入 NLE 会去找不存在的 AX 素材而非黑场。空档改 `BL`、源时间码归零。
- **滤镜串里的单引号无解**：实测 ffmpeg 9.1 下反斜杠转义 / 闭合重开 / 双引号包裹 / 裸路径
  全部失败，带 `'` 的字幕路径必然烧不上。新增 `filmkit.filter_safe_path()`：含 `'` 时复制
  到安全名（`sub_burn.ass`）再引用，`compose.py` 与 `footageedit.ass_filter` 都接上。
- **`precheck` 口播时长粗筛是死分支**：target 只从 `script["_style"]` 取，而 `_style` 是
  渲染期才注入内存的键，磁盘 film.json 永远没有它 → `target` 恒为 None，
  `speech_budget_over/_under` 从未执行。改为同时读 `design.structure.target_sec`。
- **分发页英文简介停在 138 条**（真值 141），而两道计数门禁都漏检这种"数字在前、
  self-check 在后"的句式。修数字 + 补正则（`ci_check` 第 14 项与 `drift_check` 各一处），
  并验证旧句式 138 现在会被抓出来。

### P1 · 门禁自身三处假绿

- **R1 记 pass 但 detail 写"评审不通过"**：评审回执存在且复算 `passed=False` 时，R1 的状态
  仍是 pass——QC 报告结论行写"通过"，`exit_errors` 里没有它，`--strict-gates` 也不升级
  （它不是 skipped）。同一份交付凭据里"通过"与"不通过"并存，机器可读的门禁矩阵把
  评审否决当成通过。现在复算不通过即 `lg.fail`。
- **素材线 F2/F3 会让整条 qa 崩掉**：`probe_file` 对缺失文件 raise `SystemExit`，而
  `SystemExit` 不继承 `Exception`——`except Exception` 接不住，于是 F2/F3 遍历到契约里
  声明但已缺失的备选源时，进程直接退出，`work/footage-gates.json` 与 QC 报告一个字都
  写不出来。`--allow-missing-sources` 这条官方逃生口因此走到最后一步全盘作废。
  门禁分发处与可见区兜底都改成 `except (Exception, SystemExit)`。
- **QC 报告的耗时台账把历史运行全加起来**：`cost.jsonl` 是跨运行追加的，报告却读全量，
  于是同一 work 连跑三次得到"合计 47.4s"而本次实际约 24s。现在每行记 `runId`、报告只
  统计本轮的 `runId`；旧台账没有该字段时**不过滤**并在报告里注明"含历史运行"。

### 复审后仍为绿

- `python -m ruff check .` 全绿；`tools/ci_check.py -v` **18/18**；
- `scripts/selfcheck.py` **141/141**（新增断言并入 #118 / #132 / #133 / #137 等既有用例）；
- `tools/footage_selftest.py` **16/16**；`editlist --selftest` **57/57**；
  `filmkit --selftest` **20/20**；`qaasr --selftest` **19/19**；`qa_frames --selftest` **25/25**；
- 端到端实测：8 句脚本 → 44.7s / 1080p30 / h264+aac，门禁 pass 12 · fail 0。
## 3.9.0 — 开源对标后的八项增强（选择性重渲 / 逐镜头质量 / 缓存 / 导出）

> 依据对 20 个同类开源项目的调研，落地 8 项。**只加能力、不改既有判据**：所有新增门禁字段都是附加的，
> 默认行为与 3.8.0 逐字节一致；selfcheck **141 条**（138 → 141）、体检 **18 项**、drift 0、ruff 全绿。
>
> 新增模块自测共 150 条：footagekit 29 / filmkit 20 / editlist 57 / qaasr 19 / qa_frames 25。

### A · 改一个镜头不用重渲整片（`render.py`）

- **`--segments 3,7`（1-based）**：只重渲指定段。**其余段必须可复用**，不可复用直接报错，
  而不是悄悄重渲——"我只动了第 3 段"不该变成查不出来的意外。隐含 `--resume`。
- **`--only-stale`**：只重渲**能证明过时**的段（依赖 `_scene_stamps.json` 逐段指纹）；
  证明不出来就报错停下，不退化成全量重渲。与 `--segments` 同时给 = 取交集并说明。
- 与 `--reset-segments` 互斥、需要 `--jobs>1`、web 引擎暂不支持，三种不匹配都在动手前报出。
- 段号解析抽成 `_parse_segments()` 纯函数（去重保序、支持中文逗号）。

### B · 逐镜头 VMAF（`qavmaf.py` + G11）

- 全片均值会把"某一段糊了"平均掉（实测 12 段片单段最低 71、均值仍 94.6）。现在按 `timeline.scenes`
  把**已抽样比较过**的逐帧分数聚合成 `per_shot`，不额外渲染、不额外跑 ffmpeg。
- `qa.vmaf.per_shot` 三档：`warn`（默认，只报警）/ `fail`（任一段低于 pass 线即 G11 fail）/ `off`（只出数）。
- 保守口径：段内只抽样到 1 帧记 `skipped`，不拿 1 帧冒充"这一段画质"；无可信样本时 `worst` 为空。

### C · 素材缓存（`footagekit.py`）

- SHA-256 内容键 + TTL（默认 24h）+ **同目录临时文件 → fsync → os.replace 原子发布** + 同 key 锁分片合并。
- 失败绝不缓存半截文件；命中/未命中/写入各打一行可核对日志；`--force` 跳过读缓存。
- 关闭：`VIDEO_STUDIO_FOOTAGE_CACHE_OFF=1` / `use_cache=False`；目录与 TTL 均可覆盖。

### D · 时间戳可信度（`qaasr.py` G12）

- 新增 `coverage`（有可信实测时长的旁白行占比）与 `confidence`（段级可用率 × 词级覆盖率），
  **拿不到记 None 而不是 0**；原因写进 `timing` 与 gate detail。
- whisperX 的已知坑（词典外字符拿不到词级时间戳、backtrack 失败回退整段）改为**显式降级**：
  该行 ASR 时长不采信，不进置信度分子。召回判据一字未改。

### E · 漏帧硬契约（`qa_frames.py`）

- `check_frame_observations()`：输出元素数必须等于输入帧数，不等即 fail 并**列出缺的帧号**；
  `report()` 增加 `frame_alignment`，不 ok 时同时进 errors 且 CLI 退 1。
- 少算几帧还报 ok 是最危险的失败——漏掉的那几帧里可能正好是白闪。

### F · 编码参数预校验（`filmkit.py`）

- `validate_encode_params()` 在**拼 ffmpeg 命令之前**判死：pix_fmt×codec 合法组合、4:2:0 偶数宽高、
  crf 范围、preset 白名单、prores 传 crf / vp9 传 preset；未知编码器失败关闭。
- 错误一次报全（哪个参数 + 当前值 + 合法值 + 改法）——拼错 preset 被 ffmpeg 静默替换成默认值是最难发现的那类。

### G · OTIO / CMX3600 导出（`editlist.py`）

- `--format otio`：纯 dict 构造 OpenTimelineIO JSON（**不引入依赖**），`RationalTime{value:帧, rate:fps}`，
  镜头间空档用 `Gap`，旁白/字幕/音效进 `Clip.metadata`。
- `--format cmx3600`：标准 EDL（`EVENT` + `HH:MM:SS:FF`，空档补 `BL` 保总长，注释带旁白/字幕/cue），CRLF 落盘。
- 非整数帧率（29.97 等）明确拒绝并说明 drop-frame 风险，不写一份对不齐的 EDL；默认 json+md 一字未改。

### H · 门禁接线与对标文档

- 五个模块的 `--selftest` 各进一条 CI step（`ci.yml` skill job），并由 `selfcheck` 第 141 条统一拉起——
  `footagekit` 29 / `filmkit` 20 / `editlist` 57 / `qaasr` 19 / `qa_frames` 25 条用例。
- 新增 [docs/OPEN-SOURCE-BENCHMARK.md](docs/OPEN-SOURCE-BENCHMARK.md)：20 个同类项目的分档对比、
  8 项增强各自的来源与落点、以及**明确不做的 8 项及理由**（含 OpenMontage 的 AGPL 与 GPL 工具链的许可边界）。
- 端到端实测（本机真跑）：A2 选择性重渲 14/14、A1 逐镜头 VMAF（真实 libvmaf）11/11、
  A6+B1/B2 17/17、A3 本地真 HTTP 下载缓存 15/15。

## 3.8.0 — 全面复审：把"看起来过了、其实没查"逐处收口

> 八域并行复审（插件层 / 核心编排 / 渲染 / 音频 / 素材线 / 门禁 / 文档 / 工具链）。只修两类：
> 会让用户拿到错结果的、会让门禁把"没查"变成"通过"的。selfcheck 仍 **138 条**、体检仍 **18 项**、
> ruff 全绿——但其中几条断言本身是假绿的，这次连断言一起修了。

### P0 · 主路径会给出错结果

- **定稿后 `--set` 被静默忽略**（`make.py`）：`cmd_auto` 只在未定稿时才调 `_ensure_intake`，用户照 propose 的
  报错改答案完全无效，intake.json 仍是旧值，只报同一条错。
- **brief 里的时长被默认档位否掉**（`intake.py`/`make.py`）："30 秒科普"被补成"不少于 3 分钟"，成片 21 s 对下限
  180 s，G15 必挂。时长解析抽成单一真源 `duration_answer_text()`，两条路径都先按原话推。
- **`auto` 绕过问诊产线**（`make.py`）：产线只在问诊**之前**判一次，而 mode 正是这次 auto 才写进 intake.json。
  现在定稿后重判，footage/hybrid 转发到对应脚本。
- **锁没有心跳**（`render.py`/`lockfile.py`）：`acquire` 后从不 `touch()`，30 s 量级的 stale 判据对几分钟的渲染
  必然误判。现在每帧/分块轮询/阶段边界/webengine 写循环都续期；`is_stale` 改 pid 权威（活进程即不陈旧，
  Windows 按 GetLastError 区分"无此 pid"与"无权查询"）；`release` 空 token 拒绝、坏 JSON 不删锁。
- **`filmcheck` 的 `len` 规则从没实现**：`voice.rate_range=[10]` 在 `--strict` 下 rc=0，下游 `voicekit` 解包
  `rate_lim[1]` 当场 IndexError。现在真执行（int=精确长度，dict=min/max）。
- **`seal --force` 能删掉源材料**：只 `rmtree(dest)` 无守卫，`--dest` 指到 work 本身会删光被封源再写 MANIFEST。
  现在拒绝 dest 等于/罩住 work、out、cwd 与任一被封源，并改成"先建 dest.tmp 再原子替换"。
- **F2/F3 判可见区忽略按源 treatment**（`footageqa.py`）：cut 用 `treatment_for(foot, src)`，门禁只读全片
  `foot["treatment"]`。现在逐源解析 crop。
- **竖拍素材宽高颠倒**（`footagekit.py`）：probe 不读旋转元数据，crop 在显示空间执行直接 `rc=-22`，报错却写死
  "素材比镜头短"；不写 crop 则静默黑边。现在读 `stream_side_data=rotation`，新增 `display_size()/`
  `rotation_filter()`，滤镜链最前 transpose（与 ffmpeg auto-rotate 逐像素 maxdiff=0）。
- **URL 素材下载成功仍报"不存在"**：yt-dlp 落地名带扩展名而 `source_path` 推无扩展名路径，`fetch.json` 只写不读，
  同页不同 section 的源共用 dst。现在有落地台账、落地名带 source id、真实路径写回。
- **hybrid 形态 1 横向拉伸竖屏**：硬编码 `-r 30` + `scale=1920:1080`、不透传 `--layout`。现在读 footage.json 规格，
  `decrease` + 居中 `pad`，`--layout` 透传。
- **`reviewscore` 忽略清单自身的失败**：precheck 带 errors + 空答复 → PASS + 退出 0。现在纳入 `ok/errors` 并三档化
  （上游失败 FAIL、0 条 warning 记 SKIP），CLI 退出码 0/1/2 = PASS/FAIL/SKIP。
- **`beatgrid` 半速锁定**：120 BPM 强弱交替被数成 60 BPM 且 `confidence` 0.976，卡点整体错半拍。现在候选族同时评估
  hint/2、hint、hint×2，用"网格 vs 瞬态 F1 − 残差"选优，弱拍另开低阈值瞬态池（实测 60.011 → 120.021）。
- **`compose` 的 `audio_norm.wav` 存在即复用**：混音变了仍返回旧文件；音轨比画面短时 `-t ad` 直接裁掉视频尾部。
  现在比对 sidecar，输出取 `max(vd, ad)` 且音轨偏短时 WARN。
- **`qa_metrics` 把没数据写成 fail、1 帧抛 TypeError**：`ok=None` 被判成假失败，`jump_cut` 返回 None 时比较崩。
  现在 None 一律 skip。
- **`list()` 失败时返回裸数组**（`index.js`）：宿主对数组判 `complete:true` 并缓存，一次 IO 抖动让技能永久消失。
  现在成功/失败统一 `{candidates, complete}`。

### P1 · 判据失效 / 静默降级

- **G13 对 web 引擎恒 skipped**：`engine=web` 时没调 `webengine.qa_text`，两条渲染路线里有一条整条门禁失效。
  现在 web 分支真调页面层质检（overlaps/offscreen→fail，brief/never→warning，缺入口→skipped 并写明"没查"）。
- **G13 角色豁免越权**（`qatext.py`）：`hud/number/decor` 的 `continue` 在安全区判定之前，连越界都不查 → 豁免只作用于相交。
- **页面"一闪而过"判据偏松**（`qa_text.js`）：用 `(maxRun-1)*dt` 当可见时长下界，0.6 s 恰好可见被误报；另有算完不用的
  `var d` → 统一 `maxRun*dt`，0.6/0.4/0.8 s 单测。
- **G1/G3 派生行假判据、fail 被 skipped 吞**（`gates.py`）→ 抽 `merge_status()`（fail > skipped > pass），文案只留真来源。
- **`seal` 整包指纹不含清单元数据**：改 `runId/createdAt/fileCount/bytesTotal/dest` 后 `--verify` 仍 OK → 纳入
  contentHash（schema 2），旧快照走兼容口径并提示"元数据未纳入、重封后覆盖"。
- **`gates.py` 另三处**：runId 只到秒（同秒两次运行互相覆盖）→ 毫秒+去重序号；`_layout_token` catch-all 让横竖屏旧签核
  继续有效 → 只有 layoutkit 真不存在才空串；坏账条目不进 fail 计数却被当"未判定" → 拆 `bad_entries/bad_status`。
- **`render --stage stills` 部分 id 不存在仍 exit 0** → 比对请求数与实出数并列出缺失 id。
- **`layout_portrait()` 未知名字静默回落**（横屏是 `KeyError`）→ 统一 fail-closed 并列出可用名。
- **`webengine` 的 `stdin.write` 无超时**：ffmpeg 不消费 stdin 时整段卡死 → 写帧走线程池再套 `FRAME_TIMEOUT`，
  整段写循环外再包一层，超时 kill 并清 `.part`。
- **`filmkit.FrameSink` 的 `stderr=PIPE` 从不读**：`-v error` 刷满 64 KB 后互等 → 用 `TemporaryFile`，close 时读回。
- **G9"同步未判"默认记 pass** → 未判记 skipped，`QA_REQUIRE_SYNC=1` 才 fail。
- **R1 统计 warning 答复时读错字段**：裸数组当 dict 会 AttributeError、条数没去重 → 按 `verdict` 三档取值、条数取 payload
  counts，R1 记账跟随 verdict。
- **`designkit` 的"两两 ≥2 维"被重复轴虚增** → 8 个互不相交的轴 + `MIN_AXES_GAP`。
- **`propose` 固定 `--seed` 时重采空转** → 重采把轮次并入 seed。
- **`sfxkit.finalize` 文档承诺限幅、代码没调**：目标 -23 LUFS 实得 -36.93 且无 WARN → 真调 `limit(ceiling_db)`，
  偏差 >1.5 LU 打 WARN。
- **`musicgen` 无时长上限**：`render(1e5)` 直接 `MemoryError: 35.8 GiB` → `DUR_MAX=1800 s` 护栏。
- **`scorekit.load` 的 `sr` 是死参数**：44.1 kHz 按 48 kHz 返回不报错 → 读 `getframerate()`，不符抛 ValueError。
- **`voicekit` 把全静音测成校准成功**（-120 dBFS → +3 dB 补偿写进 `voice_calib.json`）→ `rms_db < -70` 即未测量。
- **`audio_offset` 两处**：解码无超时且整段进内存（10 min 48 kHz ≈115 MB）→ 60 s 分析窗与超时；偏移超 ±200 ms 仍报
  `ok=True` 给假值 → 峰值贴边即 `ok=False`。
- **`audio_similarity --strict` 短时长必红**（脚本自己说"不代表回归"却 exit 1）→ `--dur<12` 记 SKIP。
- **素材线五处**：`footageedit` 忽略 `lines[].sub`（字幕退化成朗读原文）→ 带 sub 且按 id 回查；F7 指纹漏
  `sources[].treatment/clean/voice_duck_db` → 全纳入；帧级深检只打 stderr 且 `--strict-qa` 不判 → 进 gates 并计入 strict；
  F9 对出处卡也卡 ≤2 行而 `write_ass` 按 3 行折行（≥164 字必挂）→ 按 Style 分上限；motion 分支提前 return 丢掉
  `treatment.scale`/letterbox → motion 后继续 scale+pad。
- **`--stage accept,cut,qa` 只跑 accept**（其余被静默吞掉且 exit 0）→ 混写报错（accept/explain 单独跑）。
- **`matchstyle` 只用全片 treatment**（混分辨率项目算的是没在用的滤镜）→ 逐源取样。
- **`editlist` 边界归属与注释相反**（末段末尾 cue 会丢）→ 左开右闭（首段左闭）。

### P1/P2 · 插件层与工具链

- **frontmatter 双引号后跟 YAML 注释被判非法**（`description: "a: b" # note` 让整个技能被跳过）→ 先剥引号外注释。
- **`get()` 对失效 frontmatter 直接 throw**（与"非法只告警"及官方契约相反）→ warn + 返回 undefined。
- **`costGate` 把 `true/null` 收成 1/0**（`Number(null)=0`、`Number(true)=1` 都能过，而 `llmroute.py` 报错）→ 两边只收
  number 或数字字符串。
- **`diagnose` 把 references 的 IO 错误吞成健康** → 只有 ENOENT 才视为空目录。
- **配置块断言可空转**（`plugin_entry_check.mjs`）：needle 在 SKILL.md 正文里本来就有 → 断言只出现在追加段，并补合法
  routing 用例（`buildRoutingBlock` 此前零覆盖）。
- **`ci_check` 三处空扫描即通过**（`t_cli_flags`/`t_doc_refs`/`t_surface_complete`）→ 补基数守卫（空树实测 FAIL）。
- **`selfcheck` 三处假绿**：第 55 例 `pairs=[]` 算 PASS、`motion_for(...)==motion_for(...)` 一行恒真、`run()` 不校验
  detail 非空 → 分别为 FAIL / 两次独立调用 / detail 空即 FAIL（暴露的历史用例补了证据文案）。
- **`refscan.probe` 无超时** → 180 s + 清晰报错；**`ci.yml`** 六 job 无 `timeout-minutes` → 按 job 设置，web job 改按
  `requirements.txt` 装，静态 ffmpeg 的"已安装"echo 移进 `&&` 链。
- **`compat_report.mjs` 生成时间两个时区标签**（`UTC（UTC+08:00）`）→ 只保留一个真实偏移。
- **`precheck.check_craft` 文档与实现漂移** → 如实描述，撞句判据指回 `filmcheck.dup_big_sub`。

### 文档更正与实测口径

- `holds` 拼错**只是 WARN**（交付档 `--strict` 才拦）；`references/` 25 → 26 篇；常驻上下文实测 `4149/4200`
  （余量约 1.2%）；`skipped` 写清"默认不计失败、`--strict-gates` 算失败"；`--stage` 合法值不再被读成执行顺序
  （多值按出片依赖序，`cues,score` 先跑 score）；`selfcheck` 统一为带路径直接调用。
- 本机实测：`ruff` 全绿 · `ci_check` **18/18** · `selfcheck` **138/138** · `drift_check` 0 漂移 ·
  `plugin_entry_check`/`diagnose_selftest` PASS（29 条）· `webengine --selftest` 36 项 ·
  `footage_selftest` 16 PASS · `matchstyle_selftest` 5/5 · `audio_similarity --strict` PASS ·
  `beatgrid/lockfile/jianying_check --selftest` 6-6 / 10-10 / 9-9。
- 边界：G11/VMAF 与 G12/ASR 仍可能 skipped（环境能力）；`--seed` 下片间去重是弱保证；`beatgrid` 只给一个主 BPM；
  素材旋转只覆盖 90/180/270 整数度。

## 3.7.0 — 跨项目移植：交付硬判据 / 字幕可读性 / 评审复算 / 并发守卫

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

## 更早版本

3.3.1 及更早的完整记录见 [docs/changelog-archive.md](docs/changelog-archive.md)（按版本边界归档；
本文件只保留最近四个版本，好让 `ci_check` 第 11 项的单文件体积门禁保持真跑而不是被放宽）。
