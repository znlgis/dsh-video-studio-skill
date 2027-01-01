# @dsh-gis/dsh-video-studio-skill

![version](https://img.shields.io/badge/version-4.9.0-blue) ![license](https://img.shields.io/badge/license-MIT-green)

**[中文](README.md) | [English](README.en.md)**（英文版是入口摘要，细节以中文版为准）

**DeepSeek Harness 技能插件：两条生产线做中文视频——有素材就剪素材（footage 模式），没素材才用代码画。**

写剧本 → edge-tts 旁白 → **实测时长**排时间轴 → **提示点**驱动配乐与音效 → PIL 或浏览器逐帧渲染 →
ffmpeg 编码 → 采样级混音 → **四层质检**（容器 / 信号 / 时间 / 页面）+ **账本门禁**
（渲前资源预检 `G0` / 词级时间戳 `G10` / 全片 VMAF `G11` / ASR 回读 `G12` / 版式文字冲突 `G13` /
卡点网格 `G14` / 时长下限 `G15` / 平台交付规格 `G17` / 独立终检 `R1`）。
零素材、可复现、可断点续跑、可脚本化验收；装成插件后，整片生产流程随技能一起进入每个会话。

## 这个技能解决什么

| 你的痛点 | 它的做法 |
|---|---|
| 音画不同步 | 时间轴由 TTS **实测时长**反推，绝不按字数估算 |
| 文字发虚 | PIL 帧走 `rawvideo` 直通 libx264，不用 cv2 中间文件二次压缩 |
| 后半段静音 | numpy 采样级混音，不用一条 ffmpeg 命令喂上百个输入 |
| 该有的淡入/字幕静默消失 | 质检门禁查"必须有"和"不能有"两类断言 |
| 成片"像草稿" | -16 LUFS / 真峰 ≤ -1 dBTP / 编码锐度比 ≥ 0.85 |
| 做完了才发现画面类型选错（该用实拍却全画成图表，或反过来） | 问诊第 2 题先定**制作方式**：自己画 / 网上素材剪辑 / 两者结合；按题材给推荐（纪录片→素材剪辑、数据科普→自己画、两边都占→结合），理由列出命中的题材词，`--recommend` 可单独查 |
| 声音和画面对不上 | **提示点系统**：画面登记 cue → 音效按 cue 合成，改节奏不用重新对时间 |
| 声音单薄、只有"叮叮咚咚" | `sfxkit` 物理建模音效 + `musicgen` 按参数现场编排配乐（没有现成曲风可选） |
| 一帧白闪/两秒空窗没人发现 | `qa_frames` 帧级深检：单帧闪烁、画面空窗、音画同步、画面静止 |
| "我查过了"无法复现 | `out/QC-REPORT.md` + `work/gates.json`：三档 gate matrix，"没执行"独立成 `skipped` |
| "我签过了"变成空头支票 | 签核绑内容指纹：改剧本 / `scenes.py` / 引擎，旧签核自动失效 |
| 改一句台词不知道要重跑什么 | `work/manifest.json` 记每阶段输入/输出指纹，`--stage explain` 直接给最小重跑命令 |
| `holds` 写成拼写错误却静默失效 | `filmcheck.py` 执行 film.json 契约（接进 `ci_check` 第 12 项）：未知键默认只 **WARN** 提示、退出码仍 0，交付档加 `--strict` 才拦；`schemas/film.schema.json` 供人和编辑器读字段（不做校验，只有两个测试读它核对枚举） |
| 机器替你选风格、你从头到尾没参与 | **提案优先**：`propose.py` 先出 N 个候选（各带静帧联系表 + 设计距离），人 `--confirm` 后才冻结 `design.json` |
| 每个视频都差不多 | 设计 DSL 现场采样（每次新 nonce）+ 候选两两 ≥2 维不同 + 底色色相分叉 + **片间去重台账** |
| 外观只能从几套模板里挑 | 没有内置风格表：配色是连续色相空间、母题/转场/缓动/版式/字幕全字段开放，且候选要过 `theme_lint` 对比度体检（剪影可区分是仓库离线门禁 `S13`，CI 与 selfcheck 第 55 条守着判据） |
| 做多集合集时各集风格/声音漂移、没有整套验收凭据 | `series.py` 一次提案确认**系列风格锚点**（多集并排预览），每集派生设计/有效剧本，跑 **S1–S5 系列门禁**（风格身份/声音一致/节奏结构/交付规格/观看体验），产出系列评审包与发布物料；支持 strict/balanced/loose 三档与白名单 override（详见 [series.md](skills/video-studio/references/series.md)） |

## 效果：同一个 brief，两次就是两部不同的片（可复现）

向同一个 brief 连续提案两次，配色、转场、配乐、版式轮换、字幕样式都会不同（母题与声线默认锁定为素净 + 单声线，点名才会变）：

```bash
# 第一轮：看 3 个候选并排（每个候选 = 一份完整设计 + 静帧联系表 + 与其它候选的设计距离）
python <SKILL_DIR>/scripts/propose.py --brief "AI 大模型的三年，30 秒科普，深蓝" --script film.json --work work
#   候选 A  深色 h201·四角括线     3 帧  0.9s  -> work/proposals/rev1/A/_sheet.png
#   候选 B  深色 h220·细线页眉     3 帧  0.6s  -> work/proposals/rev1/B/_sheet.png
#   候选 C  深色 h213·极简留白     3 帧  0.6s  -> work/proposals/rev1/C/_sheet.png
#   联系表（并排对比）: work/proposals/rev1/_compare.png

# 换一个 work 目录再跑一次同一句 brief —— 会得到另一组设计（不传 --seed 就是每次新 nonce）
python <SKILL_DIR>/scripts/propose.py --brief "AI 大模型的三年，30 秒科普，深蓝" --script film.json --work work2
```

> 实测（作者机器）：同一 brief 连跑 3 次，9 个候选的 `design_fingerprint` **两两不同**；
> 每批 3 个候选的 `layout_cycle` 都是 2–3 种版式，`subtitle` 的字号/对齐/背板透明度/圆角/字族也各不相同。
> 带「深蓝」这类配色约束时，实测 **10/10 成功**。

**三个可复现的卖点**：

| 卖点 | 怎么自己验证 | 看什么 |
|---|---|---|
| 同一个 brief 两次结果不同 | 同一句 `--brief` 换 `--work` 目录跑两次 | 候选表的「立意」与配色色相都不一样；`design_fingerprint` 不同 |
| 三个候选并排对比 | `propose.py` 末尾会打印联系表路径 | `work/proposals/rev1/_compare.png`：一行一个候选，带中文立意标签 |
| 版式与字幕可变 | `render.py --stage layout` / `--stage style` | `storyboard.json` 每段的 `layout` 字段；`--stage style` 打印的「版式轮换」与「字幕」行 |

**画面长什么样，由设计决定而不是由"第几套模板"决定**：15 类构图（10 类基础：hero / statement / list / stat /
compare / process / quote / chapter / chart / outro；5 类富场景：showcase / gallery / ui_mock / node_graph / timeline）× 9 种装饰母题（默认素净、不带细线）× 6 种转场 × 连续色相配色 ×
字幕样式 × 按章节轮换的版式——而且每个候选都要过 `theme_lint` 对比度体检；剪影可区分是仓库离线门禁 `S13`（`tools/silhouette_qa.py`，selfcheck 第 55 条守着判据）。

**4.9.0 起默认富视觉（rich）**：`visual.scene_style` 默认 `rich`——低干扰环境柔光（`visual.ambient.enabled/strength/chapter_hue_shift`，默认 low）、5 类富场景（`showcase` 图文主视觉 / `gallery` 多图画廊 / `ui_mock` 界面演示 / `node_graph` 节点关系 / `timeline` 时间轴）与章节配色（`visual.chapter_accents`）；`stat` 有涨跌胶囊、`compare` 用双卡片、`list` 有行卡/图标/标签/注脚。默认母题仍是 `plain`（不画装饰细线）。素净 brief 或手写 `"scene_style": "calm"` 即回退旧渲染（逐像素兼容）。素材槽写 `media: [{"path": "img/shot.png", "caption": "说明"}]`；`ui`/`nodes`+`edges`/`timeline` 见 [film schema](schemas/film.schema.json) 与 [scene-grammar.md](skills/video-studio/references/scene-grammar.md)。

> 证据是**命令 + 你机器上的实测输出**，不是截图：这份仓库里没有"参考成片"，
> 因为每次采样的外观都不一样，任何一张图都只代表某一次跑的结果。

## 安装

桌面版：插件管理器 → 填 `@dsh-gis/dsh-video-studio-skill`（或你的本地 checkout 目录，如 `D:/path/to/dsh-video-studio-skill`）

命令行：

```bash
dsh plugin --profile desktop add "@dsh-gis/dsh-video-studio-skill"
# 本地调试（不发布也能装）：
dsh plugin --profile desktop add "D:/path/to/dsh-video-studio-skill"
```

安装后在「插件」页启用 `video-studio` 这一行，新开会话即可在技能目录看到 **video-studio**。

### 与手工技能目录的关系

技能按 rank 解析：`~/.dsh/skills`（rank 400）**优先于**插件提供的 bundled 技能根（rank 600）。
如果你之前手工装过 `~/.dsh/skills/video-studio`，它会把插件版本遮住。装好插件后**把旧目录移出 `~/.dsh/skills` 根目录**（只改名不够——扫描认的是 `<root>/<name>/SKILL.md`，`.bak` 后缀的目录照样会被扫到）：

```bash
mkdir -p ~/.dsh/backup
mv ~/.dsh/skills/video-studio ~/.dsh/backup/video-studio.bak-$(date +%Y%m%d)
```

需要回滚时把目录移回 `~/.dsh/skills/video-studio` 即可。

## 用法（零拷贝：不拷脚本、不拷模板）

触发词：做一个视频 / 生成宣传片 / 把报告变成视频 / 做动画 / 配音配字幕 / 出成片 /
修视频音画不同步 / 视频画质糊，或提到 ffmpeg、edge-tts、逐帧渲染、字幕、分镜、配乐、混音。

**最短路径**（推荐 `make.py`：把"下一步"交给确定性代码判断，每次只回几行，省掉大量往返）：

```bash
mkdir -p myfilm && cd myfilm
# 1) 只写一个 film.json —— 骨架可以直接生成，再只填 text/sub/kind
python <SKILL_DIR>/scripts/make.py new --title "AI 大模型的三年" --lines 6

# 2) 问诊→提案→（停）：缺答案会打印唯一该跑的命令
python <SKILL_DIR>/scripts/make.py auto --brief "AI 大模型的三年，30 秒科普，明亮活泼"

# 3) 亲眼看候选并排图，挑一个再继续（确认设计 + 出片 + 质检，只回 5~10 行）
python <SKILL_DIR>/scripts/make.py auto --candidate A
#    默认快速档（跳过 VMAF/ASR，实测 1080p/60s 片 30s；加 --full 则 77s）。交付前补全量：
#    python <SKILL_DIR>/scripts/make.py verify --strict --full-qa

# 4) 交付前：质检 + 独立终检评审包；交付摘要照抄 QC 报告
python <SKILL_DIR>/scripts/make.py verify --review
python <SKILL_DIR>/scripts/make.py report
```

卡住时先跑 `python <SKILL_DIR>/scripts/make.py next`（只读）：它按产物判断现在到哪一步、只该跑哪条命令。
`next` / `fix` / `report` 都不写盘；`auto` 失败只贴日志尾巴（全量在 `work/logs/`）。

**出片前先跑 Tier 0 静态预检**（0 帧、秒级，拦「statement 超容量被截 / 构图原料缺失 / 深色 wipe / 同 type 连坐」）：

```bash
python <SKILL_DIR>/scripts/precheck.py film.json --design work/design.json
# 平台规格：--platform 显式优先，其次 film.json 的 platform，再退到 work/intake.json 的推断值
python <SKILL_DIR>/scripts/precheck.py film.json --design work/design.json --platform douyin
```

**平台交付规格（G17，可选不编造官方数值）**——平台规格沿用 `scripts/platforms.py`（source 三档
`observed` / `inferred` / `official_verified`，本表当前没有官方逐条核对项；安全区是排版经验值）：

- `render.py --stage qa`（以及 `make.py verify` / `auto --platform ...`）用成片 probe 实测宽高与时长真正执行
  `platforms.check_delivery`，把结果写进 `work/gates.json` 的 `G17` / `platform`、`work/platform.json` 与
  `out/QC-REPORT.md` 的「平台交付规格（G17）」专节（目标平台 / 平台来源 / 规格来源与快照 / 缺口与建议）。
- 平台来源优先级：显式 `--platform` > `film.json` 的 `platform` 字段 > `work/intake.json` 的 `platform`
  （intake 关键词推断，带 `platform_inferred` 提醒，不当作显式确认）。都没有则 `status=n/a`、G17 记
  `skipped`（**不默认 generic、不冒充通过**）。
- 结论口径：`fail` = 尺寸 / 比例 / 时长超限或未知平台 id；`skipped` = 有未确认项（交付时长未知、
  平台时长上限未核对如视频号/小红书、尺寸未知）；`pass` = 真查过且通过，同时保留 `observed` 快照
  （非官方核对）、`inferred` 规格、intake 推断、布局安全区超过平台经验安全区的提醒。
- 单独检查 / 生成交付检查单（纯标准库、不联网、不上传发布）：

```bash
python <SKILL_DIR>/scripts/platformcheck.py --film film.json --work work --platform douyin \
    --width 1080 --height 1920 --duration 60 --out out/PLATFORM-CHECK.md
```

**要调 render.py 的参数时**（`--jobs` / `--render-arg`，参数先过白名单，拼错直接报错）：

```bash
python <SKILL_DIR>/scripts/make.py auto --candidate A --jobs 4 --render-arg=--resume
```

**交付前冻结评审材料**（评审期间 QC 报告被重写会让结论作废）：

```bash
python <SKILL_DIR>/scripts/seal.py --work work --out out --dest work/sealed
python <SKILL_DIR>/scripts/seal.py --work work --out out --dest work/sealed --verify
```

**做合集（系列）**（零素材自绘线；一次定锚点，多集派生、出片、验收、发布）：

```bash
python <SKILL_DIR>/scripts/series.py new --title "合集标题" --episodes 3 --brief "系列风格要求"
# 编辑 episodes/ep01/film.json …（只写 lines 台词与画面字段，不要写 voice/music/sfx/design 等锚点字段）
python <SKILL_DIR>/scripts/series.py propose --brief "系列风格要求"   # 看多集并排候选图 series/proposals/rev1/_compare.png
python <SKILL_DIR>/scripts/series.py confirm --candidate A            # 冻结合集风格锚点
python <SKILL_DIR>/scripts/series.py plan                             # 派生每集 design / 有效剧本 / proposal
python <SKILL_DIR>/scripts/series.py render --full                    # 逐集出片；默认快速档
python <SKILL_DIR>/scripts/series.py verify --strict --full-qa --review  # S1–S5 + 系列评审包
python <SKILL_DIR>/scripts/series.py receipt                          # 生成终检回执模板并显示回执绑定状态（不代替评审）
python <SKILL_DIR>/scripts/series.py publish                          # 系列封面/简介/分集索引/播放顺序
python <SKILL_DIR>/scripts/series.py next                             # 只读：现在到哪一步 + 唯一该跑的命令（回执未完成时停在 review）
```

合集当前只支持零素材自绘线（`design` + `scenes.py` + `film.json`）；素材线 / hybrid 集留待后续扩展。完整字段、三档白名单、S1–S5 判据与未验证边界见 [series.md](skills/video-studio/references/series.md)。

<details><summary>等价的分步命令（要细调某个阶段时用）</summary>

```bash
# 环境自检（可选，150 条断言，不联网）
python <SKILL_DIR>/scripts/selfcheck.py
  scripts/publishkit.py       B 站封面/简介本地物料生成（不上传）
# 问诊 8 题（一次问完）+ 出方案 + 确认
python <SKILL_DIR>/scripts/intake.py --work work --questions --json --topic "AI 大模型的三年"
python <SKILL_DIR>/scripts/intake.py --work work --set "topic:AI 大模型的三年" --set mode:auto --set duration:30s --set tone:bright-lively --set voice:female-bright --set music:upbeat
python <SKILL_DIR>/scripts/intake.py --work work --finalize
python <SKILL_DIR>/scripts/propose.py --script film.json --work work
python <SKILL_DIR>/scripts/propose.py --confirm --candidate A --work work
# 先看静帧，再出全片（--scenes 不写 = 剧本同目录 scenes.py -> 技能内置 assets/scenes.py）
python <SKILL_DIR>/scripts/render.py --script film.json --work work --stage stills --stills "l01:3,l02:5"
python <SKILL_DIR>/scripts/render.py --script film.json --work work --out out/film.mp4 --stage all
# 交付凭据 + 人工签核
cat out/QC-REPORT.md
python <SKILL_DIR>/scripts/render.py --script film.json --work work --stage accept --gate release
```

</details>

`<SKILL_DIR>` 是 `skill` 工具加载时回报的 resourceBase 目录（`.../skills/video-studio/`）；
`<REPO>` 是包根（仓库根，或装好后 profile 里的 `node_modules/@dsh-gis/dsh-video-studio-skill/`），
即 `<SKILL_DIR>` 往上两级——`tools/`、`schemas/` 在 `<REPO>` 下。

**分阶段**（`--stage` 每个只做自己的事，落盘后可单独重跑）：
`style | tts | layout | beats | score | cues | sfx | audio | frames | mux | qa | stills | review | editlist | jianying | accept | explain | all`（以上为合法值，非执行顺序；多值归一序见 SKILL.md）。

> `--stage all` 的顺序是 `style → tts → layout → score → beats → cues → sfx → audio → frames →
> mux → qa → editlist`；`review` / `jianying` 刻意不在 all 里（独立终检是交付前的独立动作，
> 剪映导出要 `--no-subs` 出来的干净画面）。

**你想控制什么，就改哪里**：

| 想控制 | 改哪里 | 怎么验证 |
|---|---|---|
| 画面配色/字体/装饰/转场/版式 | `work/design.json` 的 `visual.*`（或重新提案 `--revise`） | `render.py --stage style`；`designkit.py --lint work/design.json` |
| 字幕字号/位置/对齐/背板/圆角/字族/颜色/行数 | `visual.subtitle` | `--stage style` 打印的「字幕」行；改前后抽帧对比 |
| 片内版式轮换（防全片一张版式） | `visual.layout_cycle`，不写则自动派生 2–3 种 | `work/storyboard.json` 每段的 `layout` |
| 这段画面的构图类型 | `film.json` 的 `lines[].type`（15 类之一：10 基础 + 5 富场景），不写由 grammar 按字段自动选 | `--stage layout` 打印的分镜表 |
| 配乐调式/BPM/调性/情绪 | `work/design.json` 的 `audio.music.*`（`film.json` 的 `music.*` 可覆盖） | `--stage score` 的打印 + 听 |
| 旁白声线与语气 | `audio.voice.*`（裸 edge voice id + tone）；`voicekit.py --list` 查音色 | `--stage tts`；`work/voice_plan.json` |
| 音效密度与提示点 | `audio.sfx.*`；提示点写 `film.json` 的 `sfx.cues` 或 `scenes.py` 的 `cues()` | `--stage cues` / `--stage sfx` |
| 节奏（停顿/最小段长/条目步进） | `pacing.*`；单句停留写 `film.json` 的 `lines[].hold` | `--stage layout` 的总时长 |
| 目标时长（如「2 分钟」） | `--brief` 里写出来 → `design.structure.target_sec` | `propose` 打印目标时长；渲染时对账，差 >15% 告警。**成片长度仍由实测旁白决定，不会截断** |
| 画面本身（绘制代码） | 剧本同目录放自己的 `scenes.py`（实现 `draw_frame`，可选 `cues()`） | `--stage stills` 抽帧看 |

**常用开关**：

| 想要 | 怎么做 |
|---|---|
| 交付 720p / 换帧率 | `film.json` 写 `"video": {"width":1280,"height":720,"fps":24}`（横屏 16:9 / 竖屏 9:16 都支持：竖屏写 1080x1920 并加 `--layout portrait`；只能同比例下采样） |
| 批量出片 | `python <SKILL_DIR>/scripts/render.py --batch films.json`（≤100 条、开跑前全量预检、单条失败不阻断） |
| 只渲前 N 秒给人看 | `--preview 15`（出 `out/preview/*.mp4` + `.gif`，不写交付账本） |
| 让 QA 快一点 | `--vmaf sample`（每 5 帧取 1）或 `--vmaf off`（G11 记 skipped） |
| 交付前把「没执行」也算失败 | `--strict-gates` |
| 改完东西不知道要重跑什么 | `--stage explain`（机器判断过时阶段 + 给最小重跑命令） |
| 只重渲某几个镜头（别整片重来） | `--stage frames --jobs 4 --segments 3,7`（段号 1-based；其余段必须可复用，不可用会报错）；`--only-stale` 只渲能证明过时的段 |
| 要求「每个镜头都不糊」而不只是全片达标 | `film.json` 写 `"qa": {"vmaf": {"per_shot": "fail"}}`（默认 `warn`：只报警不阻断） |
| 要交给人在 PR/Resolve/FCP 里接着剪 | `python <SKILL_DIR>/scripts/editlist.py --work work --format otio`（或 `--format cmx3600` 出 EDL）；默认仍是 json+md |
| 换一个候选/方向重出方案 | `propose.py --revise "再冷一点，少装饰，换女声"`；旧 rev 留着眼 diff |
| 复现某一次提案 | 首次提案加 `--seed 42`（不传 seed = 每次新 nonce） |
| 忽略/查看片间去重台账 | `--no-ledger` / `--show-ledger`；路径可用 `VIDEO_STUDIO_LEDGER` 覆盖 |
| 浏览器渲染要跨会话字节级可复现 | `--deterministic`（或 `WEBENGINE_DETERMINISTIC=1`），代价约 +22%/帧 |

长片：`--stage frames --jobs 4`（按绝对帧号分块并行）+ `--resume`（中断只补缺块）。

## 文件结构

```
index.js                     插件入口：把 skills/ 挂成 bundled 技能根
providers/flash.js           能力档位（fast/balanced/quality）→ 实现的解析层（无模型名/无凭证）
providers/native-entry.js    可选 Host 原生入口（video_status/next/evidence/preview/experiment 五个工具；无斜杠命令）
cordis.patch.yml             组合包 patch（insert: video-studio）
icon.svg / locale/*.json     插件页展示元数据
skills/video-studio/
  SKILL.md                   主线：零拷贝上手 / 提案 / 设计 DSL / 八阶段 / 引擎 / 画质 / 声音 / 提示点 / 质检 / 升级
  references/                （35 篇，按需加载）proposal · scene-grammar · pipeline · scene-authoring · appearance
                             footage · hybrid-overlay · audio · audio-variation · sfx-design
                             web-engine · frame-qa · quality-gates · delivery-gates · word-timeline · narration-anchors · change-impact
                             portrait-and-motion · machine-facts · pitfalls · script-index
                             precheck（Tier 0 静态预检：出片前拦截断/重复/暗底 wipe）
                             aesthetic-rules（判例式审美准则）· final-review（独立终检回执）
                             beat-sync（节拍网格 / beat 锚点 / 动效预设 / 参考片逆向）
                             shot-cards（10 张镜头配方卡）· export-handoff（剪辑清单 / 剪映草稿 / 素材授权）
                             native-entry（DSH Host 工具 / 启用与边界）· review-loop（证据包、REVIEW.json 与服务端复算）
                             change-experiment（受控 JSON 修改 / 沙盒前后对照 / 显式确认写回）
                             series（视频合集/系列：锚点、每集派生、S1–S5 门禁、评审包、发布物料）
                             reference-remake（参考片逆向分层拆片包 REFERENCE.md / timeline.json）
                             sourcelint（源级确定性扫描 / 字体回退与许可体检）
                             script-judge（生成前剧本四维评审，只出建议不改稿）· evals（行为评测入口）
  scripts/intake.py          出片前问诊（固定 8 题 -> work/intake.json -> brief；含制作方式推荐与产线路由）
  scripts/propose.py         提案器（--brief/--revise/--confirm/--diff + 片间去重台账）
  scripts/designkit.py       设计 DSL（采样/校验/转计划/设计距离/字幕参数）
  scripts/previewkit.py      离线预览（合成时间轴 + 联系表，不联网）
  scripts/grammar.py         场景语法（15 类构图 -> storyboard.json；含富场景字段驱动选型与降级 items 转换）
  scripts/voicekit.py        声线/语气计划（裸 edge voice id + 响度补偿）
  scripts/filmkit.py         生产内核（字体/排版/字幕/音频总线/CueBus/TTS/时间轴/编码/质检）
  scripts/gates.py           门禁账本 / QC 报告渲染 / 人工签核（绑内容指纹；G18–G22 新 advisory + 降级事件小节）
  scripts/stagewatch.py      阶段新鲜度（work/manifest.json + --stage explain）
  scripts/filmcheck.py       film.json 契约校验（未知键/枚举/跨字段；style 键为 inert 警告）
  scripts/render.py          编排器（17 个 stage、pil|web 双引擎、分块并行、断点续跑、母版预览、门禁账本；G18–G22 接线；
                             --scenes 缺省回落到技能内置 scenes.py）
  scripts/preflight.py       渲染前资源预检（字形 / TTS 音频 / 字体 / web 入口页，门禁 G0）
  scripts/qavmaf.py          全片 VMAF/SSIM（参考帧由场景函数实时重渲，门禁 G11）
  scripts/qaasr.py           ASR 回读（成片音轨转文字对账，门禁 G12）
  scripts/make.py            一条命令推进整条产线（next/new/auto/verify[--delivery]/fix/cover/publish-kit/diff/report；低 token 编排器，转发给 intake/propose/render）
  scripts/series.py          视频合集（系列）层（new/add/remove/reorder/propose/confirm/plan/render/verify/receipt/next/status/report/publish；锚点派生 + S1–S5 系列门禁 + 评审包/回执绑定 + 发布物料）
  scripts/stdio_setup.py     stdout/stderr 编码统一实现（非 tty 切 UTF-8；以前 21 个脚本各抄一份、口径还不一致）
  scripts/_bootstrap.py      入口前置：early_layout（--layout 必须在 import 前落到环境变量）+ stdio 唯一入口
  scripts/selfcheck.py       回归自检（150 条针对真实缺陷的断言）
  scripts/precheck.py        Tier 0 静态预检（0 帧）：复用 filmcheck 契约 + 转场/版式/大字风险项（深色 wipe、同 type 连坐）+ 平台交付规格（G17 静态侧：尺寸取 film.video，时长只取 timeline，无则 skipped）
  scripts/seal.py            交付前冻结评审材料（film/QC/review/剧本/设计/gates -> MANIFEST.json，--verify 复验）
  scripts/reviewkit.py       验收帧（每段 enter/settle 写进 timeline）+ 音轨偏移补偿（纯函数，可单测）
  scripts/reviewpacket.py    独立终检评审包拼装（检查清单七组 / packet.json / PACKET.md，不抽帧不写盘）
scripts/reviewbrief.py     评审任务单（REVIEWER-BRIEF.md：范围 5 问 / 输出格式 / 15 分钟时限）
  scripts/beatgrid.py        节拍网格（三频段 STFT + 等距最小二乘定 BPM/相位，纯 numpy；产出 beat_data.json）
  scripts/shotcards.py       镜头配方卡（10 张：构图/时长/字幕位/动效/音效；查卡、按意图找卡、只填空值套用）
  scripts/editlist.py        剪辑交接清单（逐镜 in/out + 帧号 + 旁白 + 音效提示 -> editlist.json / EDITLIST.md）
  scripts/jianying.py        剪映草稿导出（µs 整数 + 字号按画布高百分比；缺 pyJianYingDraft 降级为 draft_plan.json）
  scripts/critic.py          审美质检（离线启发式 0-100 分 + 可选 VLM 复评；只用于排序候选，不阻断交付）
  scripts/matchstyle.py      hybrid 风格对齐（素材画像 -> 图文段配色/画幅；--apply 前过 theme_lint，失败零写入）
  scripts/layoutkit.py       画布/安全区单一真源（横竖屏 profile；scenes/filmkit/designkit 共用）
  scripts/llmroute.py        能力档位路由 / 稳定前缀 / LLM 成本账本 / G16 成本门禁（纯标准库、不联网）
  scripts/platformcheck.py   平台交付规格接入（G17）：解析 --platform / film.platform / intake 推断 -> platforms.check_delivery -> 平台块 / 缺口建议 / 交付检查单（纯标准库、不联网）
  scripts/sfxkit.py          物理建模音效库（24 配方，scipy 可选）
  scripts/scorekit.py        配乐合成原语（和声 / 律动 / 混音 / 响度 / 24-bit 落盘）
  scripts/musicgen.py        参数化配乐编排器（没有风格表：和弦进行 / 动机 / 鼓型 / 音色全可传参）
  scripts/webengine.py       浏览器逐帧渲染（CDP 截图、分块并行、崩溃重开、cue 导出、文字质检）
  scripts/qa_frames.py       帧级深检（单帧闪烁 / 画面空窗 / 画面静止 / 音画同步 / 亮度响度曲线）
  scripts/stylekit.py        视觉/音频原语库（颜色数学、版式几何、主题体检；纯数据 + 纯函数，不含任何外观成品）
  scripts/compose.py         hybrid 形态 3 合成入口（素材打底 + 小面积叠加；overlay.json 契约）
  scripts/hybrid.py          hybrid 形态 1 一键编排（素材段 + 图文段 + 可选片尾卡 → 统一规格 → 拼接）
  scripts/qatext.py          版式文字冲突门禁 G13（文本框相交 / 越出安全区 / 压字幕带；PIL 路线的采集与判定）
  scripts/footage.py         素材剪辑一条龙（13 个 stage，含 accept/explain 与 roughcut；契约是 footage.json）
  scripts/footagekit.py      素材线取材层（load_footage / probe / fetch / transcribe / locate / 画面治理滤镜）
  scripts/footageedit.py     素材线剪辑层（build_edl / check_edl / cut_shots / mix_tracks / write_ass / assemble）
  scripts/footageqa.py       素材线专属门禁 F1–F11（越界 / 烧录字幕残留 / 水印残留 / 音画等长 / 署名 / 旁白主导 / F10 台账不变量 / F11 接缝静音 advisory…）
  scripts/platforms.py       平台交付规格矩阵（抖音/视频号/小红书/B站/快手：画幅·时长上限·安全区；声明与实测分离；check_delivery 单一真源）
  scripts/sublint.py         字幕可读性 lint（行宽 / 字每秒 / 时长 / 重叠）+ 拆句不丢字 + 按字数分配时长
  scripts/reviewscore.py     独立评审复算（八维固定权重 / 阻断问题 / 自证一致性 / warning 答复完整性）
  scripts/issueledger.py     问题级生命周期台账（上轮未闭环的问题本轮不许消失；修复需真实改版）
  scripts/changekit.py       受控修改实验（work/experiments/<id>/ 沙盒 patch、前后预览与检查、确认后备份写回）
  scripts/platformcheck.py   平台交付规格检查（G17 / 预检与交付报告的平台块；规格来自 platforms.py）
  scripts/evidencepack.py    只读审片证据包（EVIDENCE.json/.md：按场景/时间码索引帧、门禁与质量信号）
  scripts/reviewloop.py      审片回执闭环（prepare/score/status/history；REVIEW.json → SCORE.json + 问题台账）
  scripts/factcheck.py       上屏事实主张草表与 facts 闸（draft 抽取/找命中行；独立核查员回执 finalize 后 agent 签核）
  scripts/fsguard.py         输出/删除守卫（输出不许覆盖源；删除必须三条件都满足，走回收目录）
  scripts/lockfile.py        跨进程文件锁 + 心跳（多窗口同跑一个 work 时防互相踩）
  scripts/jianying_check.py  剪映草稿结构校验（duration 整数微秒 / material_id 必须存在 / 三份 body 一致）
  scripts/qa_metrics.py      成片阈值扩容（黑/白帧占比 / 闪烁交替 / 冻结 / 跳变 / ASL / 锐度；三档 ok=True/False/None）
  scripts/progress.py        渲染进度与取消（原子写 work/progress.json + CancelToken + 信号注册）
  scripts/lookrange.py       定向抽帧规划（按 timeline 把 [a,b] 秒换算成段内采样点，越界报错）
  scripts/exec_locate.py     可执行文件定位（FILMKIT_FFMPEG/FILMKIT_FFPROBE 覆盖 -> PATH -> 额外目录（含 Windows WinGet Links）-> 登录 shell 兜底，带缓存与版本回显）
  scripts/neglib.py          跨片近似重复检测（设计骨架 2-gram + Jaccard）+ 26 条负例库 -> R1 检查项
  scripts/refindex.py        references 索引自检（缺标题/坏链/重号/孤儿/死数字；check + inventory）
  scripts/ctxbudget.py       上下文预算分批（超限**不截断**，返回可恢复的范围指引）
  scripts/capmatrix.py       能力矩阵（声明 vs 观测分离；inferred 声明必须标 UNVERIFIED_DECLARATION）
  scripts/refbreak.py        参考片逆向（REFPACK：REFERENCE.md 分层拆片包 + timeline.json + 每镜帧/指标/复刻路线）
  scripts/callledger.py      外部调用账本（规范请求指纹 + 写前 claim + unknown 阻塞不自动重放 + 回执/授权三态）
  scripts/tts_local.py       可选本地 TTS 后端（piper/kokoro/自定义命令模板；默认关，edge 仍是默认）+ 配音时长适配公式
  scripts/sourcelint.py      源级确定性扫描（Date.now/Math.random/rAF/CSS 动画/网络/缺本地资源；advisory+白名单）
  scripts/changecheck.py     P0-5 声明式变更校验（expect-changed/audio-changed/removed；分块 SSIM/PSNR + 0.1s 音频窗）
  scripts/overrides.py       人工覆盖层 work/overrides.json（重生成 design 不覆盖人工改动；空覆盖清理；进签核指纹）
  scripts/checkcache.py      昂贵检查结果缓存（只缓存 pass；指纹+工具身份键；失败永不缓存）与分段重渲合并
  scripts/degradations.py    降级/回退事件账本（TTS 重试、字体回退、素材替代等；不改门禁三态）
  scripts/scriptjudge.py     生成前剧本四维评审（节奏/口语/新鲜度/结构；只出建议，不自动改稿）
  tools/drift_check.py       文档-代码漂移守卫（selfcheck 条数口径 + 文档引用的文件必须真实存在）
  tools/clean_work.py        清理守卫 CLI（只删 work 下白名单子目录；默认 dry-run，--trash 走回收目录）
  requirements.txt           Python 依赖（必需 / 强烈建议 / 可选三档，带注释）
  assets/film.json           测试夹具（含 bpm / music / sfx.cues / 逐句 hold；不是给用户抄的模板）
  assets/scenes.py           技能内置渲染器（15 类构图 + rich 环境柔光/章节配色 + draw_frame + cues() 钩子；--scenes 的默认回退）
  assets/design_fixture.json 金帧基准设计（像素回归绑它，不绑任何内置风格）
  assets/voice_loudness.json 音色响度补偿实测表
  assets/golden_frames.json  金帧基线（3 帧 sha256 + 字体/环境指纹，改绘制代码后重录）
  assets/golden_frames_portrait.json  竖屏金帧基线（--layout portrait --write 重录；横屏基线不受影响）
  assets/golden_frames_compose.json   构图层基线（10 类构图各一帧；--compose --write 重录）
  assets/golden_frames_compose_portrait.json  竖屏构图层基线（同上，--layout portrait --compose）
  assets/scenes_hybrid_template.py    在内置渲染器上做最小改动的正确写法（形态 1 图文段包装）
  assets/footage/footage.template.json 素材线契约模板（先把 sources 落地，再给每句旁白指定 shot.at）
  assets/footage/regression/ 素材线回归样例（footage.json + 联系表；tools/footage_selftest.py 用它）
  assets/web/                浏览器页面示例（--engine web 需要你自己的页面；不是出片模板）
schemas/design.schema.json   设计 DSL 契约（含 visual.subtitle / layout_cycle）
schemas/proposal.schema.json 提案契约
schemas/film.schema.json     film.json 字段说明（给人/IDE 补全；执行者是 scripts/filmcheck.py）
schemas/footage.schema.json  素材线契约（footage.json；执行者是 scripts/footagekit.py）
schemas/review.schema.json  独立审片回执 REVIEW.json 契约（由 reviewloop/reviewscore 校验与复算）
schemas/series.schema.json  合集清单 series.json 契约（字段/枚举，执行校验以 series.py 为准）
schemas/series-style.schema.json 系列风格锚点 series/style.json 契约（冻结设计 + anchorHash）
tools/audio_offset.py        音轨偏移实测（成片音轨 vs 混音母带做互相关，输出 mux.audio_offset_ms 建议值）
tools/refscan.py             参考片逆向（scene 切点 + 逐镜时长/动幅/亮度 + 三列拆解模板 REVERSE.md）
tools/asset_license.py       外部音频素材授权台账（来源/授权/商用/署名；缺项不可交付，可生成 CREDITS 与台账）
tools/ci_check.py            仓库级体检（18 项；语法/JSON/依赖白名单/打包卫生/文档引用/film+footage 契约/断言条数/素材预算与形态路由/G13 注册/包面清单，不需 ffmpeg）
tools/ci_dirty_stat.py       抓「同长度改动被 git stat 缓存漏提交」（本地推送前跑，防本地绿/远程红）
tools/estimate.py            开渲前成本预演（帧数/耗时/磁盘/分块建议，--json 可机读；含 preflight/vmaf/asr）
tools/golden_frames.py       金帧像素回归（--write 重录 / --check 校验；同环境像素变了 = fail）
tools/silhouette_qa.py       剪影可区分门禁 S13（离线检查，不进账本；换设计不能只是换色）
tools/audio_similarity.py    音频差异/相似度验收（--strict 阈值判定，改音频代码后必跑）
tools/selftest_noscipy.py    无 scipy 兜底路径自检（CI 用；屏蔽 scipy 后跑 sfxkit/musicgen 自检）
tools/falsify.py             门禁证伪矩阵（给每条检查注入 mutant，要求对应用例当场变红；--run / --self-test / --strict）
tools/mutants/               mutant 契约与数据（README.md 是契约；targets.json 由 --enumerate 生成；benched.json 单列证明不了的项；scope.json 显式责任矩阵；gamma-g17.json 是 G17 script 探针 mutant）
tools/footage_selftest.py    素材线自检（自己造带烧录字幕/水印的素材，跑 probe→qa 全链 + F1–F11）
tools/footage_roughcut_selftest.py 粗剪决策层自检（静音/口癖/重拍候选、删除上限、timemap、确认后才消费）
tools/footageqa_invariants_selftest.py F10 台账/词级 EDL 不变量 + F11 接缝静音 advisory 自检
tools/qa_gates_selftest.py   零素材新判据跨模块自检（运动/首帧/文字体检/声明式变更/VMAF/逐词高亮）
tools/callledger_selftest.py 外部调用账本自检（claim/unknown 阻塞/resolve/回执/授权三态/TTS 接线）
tools/refbreak_selftest.py   参考片逆向自检（分层包完整性/重复运行逐字节一致/缺工具降级/intake 分支）
tools/sourcelint_selftest.py 源级体检与字体预检自检（非确定性扫描/web 字体就绪/字体元数据）
tools/tts_local_selftest.py  可选本地 TTS 自检（命令模板/piper,kokoro 探测/时长适配/voicekit 放行）
tools/wg_review_selftest.py  审片真实性/定位反馈/人工覆盖层/失鲜缓存/评分台账自检（19 tests）
tools/publish_matrix_selftest.py 多平台发布矩阵自检（竖屏/各平台封面与文案/manifest/缺输入 fail-closed）
tools/series_footage_selftest.py 系列素材线/hybrid 自检（混合合集、F1–F9 复用、--from-episode、多平台发布）
tools/script_judge_selftest.py 生成前剧本四维评审自检（四维规则/候选只建议不改稿/CLI 契约）
tools/fault_inject.py       门禁故障注入自测（G7/G8/G9/G11/G13/G14/G15；断言注入后门禁必须 fail）
tools/factcheck_selftest.py  事实核查 draft/finalize/facts 签核回归（3 项）
tools/signoff_policy_selftest.py 签核主体/自动验收/封存摘要回归（7 项）
tools/matchstyle_selftest.py hybrid 风格对齐自检（素材画像 -> 图文段配色，含左右黑带回归）
tools/scenes_hybrid_selftest.py 包装内置渲染器的真回归（留原件 / 返回副本 / 缓存键三坑）
tools/plugin_entry_check.mjs 插件入口冒烟（apply() 必须真的注册 provider / 配置面真的注入 / 非法配置真的报错，防 DSH 换接口后静默降级）
tools/host_contract_check.mjs 真实宿主契约（用正在运行的 DSH 自己的兼容性判定 + 真 SkillRegistry 验 list/get；没装 DSH 记未执行，不算通过）
tools/diagnose.mjs           一行诊断入口（npm run diagnose：技能数 / 可见数 / 降级原因 / 悬空引用 / 目录 token 估算，healthy=false 退 1）
tools/diagnose_selftest.mjs  诊断入口的坏包回归（好包全绿 / 删除 references 报 danglingRefs / frontmatter 非法与 name 不一致报 degraded / 缺失与 IO 降级）
tools/compat_report.mjs      兼容性报告生成器（npm run compat:report -> docs/compatibility.md；真跑入口冒烟 + 真实宿主契约 + 仓库体检，跑不了写 not-run）
tools/native_entry_selftest.mjs 原生入口 Node 桩自检（注册/释放、参数校验、环境隔离、preview 确认门禁）
tools/native_entry_host_check.mjs 原生入口真实 DSH 宿主检查（真 tools 流水线；缺宿主退出 3，不算通过）
tools/reviewloop_selftest.py 审片证据包/回执/复算/台账闭环自测（标准库；jsonschema 可选）
tools/review_integration_selftest.py 审片闭环与 make/render 接线回归（next 阻断优先、只读、幂等重放）
tools/changekit_selftest.py 受控修改沙盒回归（补丁白名单、前后预览、确认/过期/备份与写回）
tools/series_selftest.py    合集层自检（series.py 契约/派生/override/门禁/渲染复用/发布离线用例）
tools/platform_delivery_selftest.py 平台交付规格接入自测（解析优先级 / pass / skipped / fail / n/a / precheck / G17 报告，纯标准库）
tools/render_core_selftest.py 渲染与编排核心回归（竖屏混合逐类停留、带读音词典 TTS 缓存命中、hybrid 可执行定位、--no-subs 分段指纹、batch 参数透传、外挂字幕 max_hold）
tools/platform_gate_selftest.py G17 平台交付门禁自测（真实调用 render._qa_platform_gate：超规 fail / 合规 pass / 未确认 skipped 与 platform.json 落盘；不联网）
tools/asset_license_selftest.py 素材授权 CLI 回归（--check 只读检查模式与坏授权退出码、布尔 commercial 严格校验）
tools/design_contract_selftest.py 设计契约一致性回归（design.schema.json 与 designkit.validate_design 的合法/非法夹具对照）
docs/compatibility.md        兼容性证据报告（生成物：DSH 版本 + 证据脚本 + 本轮真实执行结果）
docs/OPEN-SOURCE-BENCHMARK.md 开源对标：20 个同类项目的优劣分析、8 项已落地增强的出处与未做清单（v3.9.0 的依据）
docs/EVAL.md                行为评测答案键（门禁语义/阈值/评审回路/交付规格/事实核查；critical failures；勿暴露给被评 agent）
.github/workflows/ci.yml     CI：repo 体检（ubuntu+windows）+ 技能自检（ubuntu，含 VMAF/素材线/hybrid/web）+ py39 + Windows advisory
```

## 成本与路由（v3.5.0+）

**阶段只声明能力档，不写模型名。** 三档：`fast`（分类/断言/归因，输入重输出轻）、
`balanced`（剧本润色/分镜/评审/可读报告）、`quality`（审美终裁，默认不自动调用）。
档位 → 实现的映射在 `skills/video-studio/assets/llm-routing.example.json`（或插件 `config.routing`），
由 `providers/flash.js` 解析——代码里没有任何模型名、endpoint 或凭证，出现即报错：

```bash
python <SKILL_DIR>/scripts/llmroute.py --print-routing      # 阶段 → 档位 → 实现 → 契约 token
python <SKILL_DIR>/scripts/llmroute.py --budget             # 常驻/前缀/契约各占多少 token（省钱的账）
python <SKILL_DIR>/scripts/llmroute.py --projection         # 改造前后输入 token 对照
```

**配置边界（v3.11 起明确写出）**：`config.routing`、`mode`、`optionalModules`、`strictGates` 注入技能正文属于**提示词层建议**，插件不会据此强制改脚本行为或切换 DSH 当前会话模型。执行侧读取的路由来源是 `--routing` / `--llm-routing` 路径 > `LLM_ROUTING_JSON` 环境变量 > 包内示例 JSON；需要一致时请显式传同一份 JSON 或设置环境变量。模型通道、凭证与实际所选模型仍由 DSH 配置决定，本插件不新增直调 API 适配器。

示例模型 ID 按官方当前目录列出，可替换为 DSH 已配置的任意模型。`tiers.*.impls[].capabilities` 与 `stages.review.final` 的视觉要求只作**声明匹配**：`vision` 为真/假/未声明会给出不同提示，不代表已探测账号可用性。`review.final` 声明需要视觉，缺少视觉能力的模型应切换模型、文本降级或人工看图；`skipped` / 未声明不能当已审图。

**常驻成本有门禁**：`SKILL.md`（正文 + frontmatter）是每轮都在付的固定成本，`ci_check` 第 11 项
把它压在预算内（实测约 4.1k token / 预算 4200，余量约 1.2%；每轮都在付，所以改动前后都要看）。涨超了优先把细节下沉到 `references/`，
或改成脚本默认值（`make.py next` 直接告诉你下一步）——而不是继续往常驻文本里加东西；加常驻内容前先跑 `ci_check` 第 11 项看余额。

**缓存感知**：`assets/llm-prefix.md` 是逐字节一致的稳定前缀（约 990 token）；每阶段只追加
自己的紧凑契约（`assets/llm-stage-contracts.json`，各 70–120 token），**上一阶段的原文不进下一阶段**。
每阶段记一行 `work/llm-cost.jsonl`（`llmroute.py --record`），**G16** 据此判定：
可缓存前缀占比、加权命中率、本可规则却调模型、输出预算、旧内容记录
（本版无记录而只有旧记录才判 fail；本版齐全时旧记录只记 warning）。G16 是 **advisory**——
不阻断成片，但 `out/QC-REPORT.md` 会给出可执行修复建议。

改造前后量化：七个模型阶段输入 token **127,941 → 7,602（−94.1%）**，质量指标零退化
（VMAF 97.08 / 响度 −16.0 LUFS / 锐度 1.430，改造前后静帧逐字节相同）。详见
[docs/COST-AFTER-FLASH.md](docs/COST-AFTER-FLASH.md)。

## 环境前提

**插件运行**：Node.js ≥ 20（`package.json` 的 `engines`；这是 DSH 加载插件用的运行时，不必另装）。
**必需**：ffmpeg + Python 的 numpy / Pillow / edge-tts。
**可选**：cv2（编码锐度比）、scipy（音效滤波加速，缺了走 FFT 卷积）、
playwright + Chromium/Edge（只在 `--engine web` 时需要）、
faster-whisper（ASR 回读门禁 G12；没装会降级到 ffmpeg whisper 滤镜，仍不可用则记 skipped）。
G11（全片 VMAF）不需要新依赖，但要求 ffmpeg 构建**带 libvmaf**（9.0.2 full_build 有）。
不需要 moviepy / pydub / soundfile / librosa / manim——本技能一行都不 import 它们。

依赖清单有机器可读的一份，别再手抄：

```bash
pip install -r skills/video-studio/requirements.txt   # 必需 + 强烈建议；可选项目已注释，按需打开
```

参考机器（Windows 11 + Ryzen AI 9 HX 370）的实测基准在 [`references/machine-facts.md`](skills/video-studio/references/machine-facts.md)（正文瘦身后不再常驻），**换机请先重测**：
`ffmpeg -version`、`python -c "import numpy,PIL,cv2"`、中文字体文件、`edge-tts --list-voices`。
ffmpeg 路径可用环境变量 `FILMKIT_FFMPEG` 覆盖（`ffprobe` 用 `FILMKIT_FFPROBE`；显式指定且文件存在时最优先），字体候选在 `filmkit.FONT_CANDIDATES`。
未显式指定时依次按 PATH、额外目录、登录 shell 定位；Windows 下自动把 `%LOCALAPPDATA%\Microsoft\WinGet\Links` 纳入额外目录（winget 刚装完、旧终端 PATH 未刷新也能找到 ffmpeg/ffprobe）。`make.py` 的 preflight/selfcheck 会一开始就检查两者。
`make.py` / `series.py` 的评审抽帧与 `render.py` 共用同一套定位（`exec_locate.py`）。

**B 站发布物料（本地，不上传，默认生成）**：`render.py --stage all`（含 `make.py auto`）在成片与 QA 之后默认生成 `out/publish/`：1920×1080 与 1146×717 的 PNG/JPG 封面 + 标题/要点/章节简介（`bilibili-publish.json/.md`）。加 `--no-publish` 可关闭；也可单独跑 `make.py cover` / `make.py publish-kit`。封面优先使用工程随附的 Noto Serif/Sans SC 字体（缺字体回退默认字体链），标题按词边界折行。缺少发布物料时 `make.py next` 报 `publish` 步骤，不进入 `done`。`make.py verify --delivery` 会生成评审包并列签核清单；`make.py diff old.json new.json` 查看两版剧本改动。

## 更新日志

见 [CHANGELOG.md](CHANGELOG.md)。

## 审片证据包与结构化回执（v4.0.0）

审片证据包由 `render.py --stage review` 自动刷新为 `work/review/EVIDENCE.json` / `EVIDENCE.md`，也可单独运行 `evidencepack.py build --work work --json`；查询用 `evidencepack.py query --work work [--scene ID | --at 秒] --json`（只读、有界）。缺图或源产物已变化时明确标 `skipped`/`stale`，不把缺失当通过。

结构化回执闭环（均默认使用 `work/review` 与 `work/issues.json`）：

```bash
python <SKILL_DIR>/scripts/reviewloop.py prepare --work work --json   # 刷新证据包 + 发放绑定当前材料的 REVIEW.json 模板
# 独立评审者按模板填写 dimensions / issues / claimed（保留 loop 绑定块）
python <SKILL_DIR>/scripts/reviewloop.py score   --work work --json   # 复算 → SCORE.json + 归档；合规才更新问题台账
python <SKILL_DIR>/scripts/reviewloop.py status  --work work --json   # 只读状态与下一步
python <SKILL_DIR>/scripts/reviewloop.py history --work work --json   # 只读评分历史
```

闭环额外检查回执绑定、视觉证据与跨轮问题台账；**没有视觉证据时给 visual 打分不会被放行**。`REVIEW.json` 的字段契约见 `schemas/review.schema.json`，完整规则与状态机见 [review-loop.md](skills/video-studio/references/review-loop.md)。这是显式启用路径：旧工程没有 `REVIEW.json`/`SCORE.json`/`LOOP.json` 时，原 `reviewscore` 复算与签核流程不变。评审仍需独立评审者（人或另一 agent）完成，模型只看用户可提供的材料；本插件不直调模型 API。

## DSH 原生入口（可选，v4.0.0）

`index.js` 在可用时自动加载 `providers/native-entry.js`，注册 Host 工具 `video_status`、`video_next`、`video_evidence`、`video_preview`、`video_experiment`（**不再提供斜杠命令**：原 `/video-status`、`/video-next` 已移除；查状态/下一步用 `video_status` / `video_next` 工具，或在终端跑 `make.py next` / `series.py next`）。`video_experiment` 仅在 `work/experiments/<id>/` 沙盒里补丁、试渲前后静帧并对比 filmcheck/precheck；写回正式文件需用户确认且显式 `confirm:true`，可用范围限 `film.json` / `work/design.json`，详见 [change-experiment.md](skills/video-studio/references/change-experiment.md)。当前会话由 DSH 的模型通道执行；插件不直调任何模型 API。

可选配置 `apply(ctx, { native: { enabled, projectRoot, python, timeoutMs, previewTimeoutMs, previewMaxFrames } })`：默认 `enabled: true`，没有 `tools` 服务或加载失败时只告警并保留技能模式。`video_preview` 是受控局部预览（必须 `confirm:true`），只写新建的 `work/native-preview/run-*`，用 `previewkit.py` 生成少量静帧和联系表，不覆盖 `out/`，不是正式成片；有超时与取消。DSH rc.4 中 `present` 是模型侧工具，本插件不伪造 `ctx.present` 或交付事件。详细用法、真实宿主验证与未验证边界见 [native-entry.md](skills/video-studio/references/native-entry.md)。

验证命令：`npm run native:selftest`（Node 桩）、`npm run review:selftest`（Python 标准库）、`npm run native:host`（需 `DSH_INSTALL_DIR`；无宿主时退出码 3，不冒充通过）。

## 兼容性

**判据是 `package.json` 的 `engines.dsh`：`>=0.1.0-rc.6 <0.5.0-0`（含预发布版）。**
DSH 的加载器读 `engines.dsh` 判插件能否跑；写这个字段时**只按它判**、忽略 `peerDependencies`，
所以 0.4.0-rc.1 这类预发布版也在范围内（DSH 内部用 `semver.satisfies(..., {includePrerelease:true})`）。

**已实测**：

- DSH Desktop **0.4.0-rc.1**（2026-12-27 实测；2026-12-28 移除斜杠命令后复验）—— `node tools/host_contract_check.mjs` 用真实 `dsh-app-boot` / `SkillRegistry` 验证：兼容判据通过、默认 `list()`/`get()` 通过，且**带 config 的真实宿主路径**注入配置并列出能力降级提示；`node tools/native_entry_host_check.mjs` 在真 Cordis / ToolRuntime / NativeToolRegistry 上注册 5 工具（无斜杠命令）并走通宿主流水线（87 项校验全部通过）。
- DSH Desktop **0.3.0-rc.4**（2026-12-19）—— `node tools/host_contract_check.mjs` 用真实 `dsh-app-boot` / `SkillRegistry` 验证：兼容判据通过、默认 `list()`/`get()` 通过，且**带 config 的真实宿主路径**注入配置并列出能力降级提示。
- DSH Desktop **0.3.0-rc.1** —— `node tools/host_contract_check.mjs` 跑在**宿主自己的判据**上：
  `dsh-app-boot` 的 `evaluatePluginCompatibility()` 判本包兼容；再把本插件挂到**真的** `ctx.skills`
  注册表上（真 `cordis.Context` + 真 `SkillRegistry`），`list()` 列出 `video-studio`
  （`provider=video-studio / source=bundled / resourceBase=技能目录`），`get()` 读出的正文与磁盘
  `SKILL.md` 逐字节一致。宿主版本由 `getDshRuntimeVersion()` 取，与 `@deepseek-ai/dsh` 的
  `package.json` 对不上时当场报错（不猜"哪份在跑"）。
- DSH Desktop **0.2.2-rc.5** —— `node tools/plugin_entry_check.mjs`（最小 ctx 桩）断言 `apply()`
  注册 1 个 provider、`list()`/`get()` 形状与配置面注入都正确。

**上界为什么是 0.5.0**：0.4.0-rc.1 没有改本插件用到的契约——`SkillRegistry.registerProvider(create)` 的形参、
候选与 `get()` 的返回、`BUNDLED_SKILL_RANK=600`、`invocation` 校验，以及 `dsh-tools` 的
`register` 与执行流水线都保持兼容（本插件不再使用 `dsh-commands`）；0.4 的升级指南条目（`ctx.on` 布尔第三参、关联服务键冒号化、
`ctx.agentLoop.create`、`timer` → `std:timer` 等）均不涉及本插件的调用面，主路径也不 import 任何 `@deepseek-ai/*` 包。
上面两条实测就是按它验的；0.5 若再改，`engines.dsh` 上界必须重新验一遍——升级 DSH 大版本前先跑
`host_contract_check.mjs` 与 `native_entry_host_check.mjs`（装了 DSH）以及 `plugin_entry_check.mjs`（没装也能跑），
绿了再改上界。

**机器可读的证据侧**在 `package.json` 的 `dsh.compatibility`：`verified[]` 里的每个版本都指向一个
**真实存在的校验脚本**（`evidence`），`assumed[]` 写明未逐一实测的范围与原因。它与 `engines.dsh` 分工不同、
不合并：`engines.dsh` 是 npm 装包时的判据，`dsh.compatibility` 是"我们实测过什么"的证据。
重新生成证据报告：

```bash
npm run compat:report     # -> docs/compatibility.md（真跑 plugin_entry_check + host_contract_check + ci_check，跑不了写 not-run）
```

**装好之后技能为什么没出现？** 跑一行诊断，不用翻日志：

```bash
npm run diagnose                    # JSON 到 stdout；healthy=false 时退出码 1
npm run diagnose -- --human         # 人读版
```

它只读、不联网、不写盘：返回 `skills` / `visible` / `missing` / `degraded`（frontmatter 非法、name 与目录名不一致）/
`danglingRefs`（正文与 references 里指向不存在的文件）/ `catalogTokens` / `hostVersionHint` / `healthy`。

> frontmatter 解析器只认**顶层 `key: 标量`**（不引 YAML 库，避免插件在无 node_modules 的机器上
> 多一种装不上的可能）。因此 `description: |` 这类**块标量**、`allowed-tools:` 这类列表、`whenToUse`
> 都会让该技能被判"frontmatter 非法"并跳过（`diagnose` 的 `degraded` 里能看到）。本技能的
> SKILL.md 只用 name/description 两个标量，所以不受影响；若你要改写 frontmatter，别用块标量。

技能注册接口在 0.2.x 换过：

| DSH | 技能注册接口 | 本插件怎么走 |
|---|---|---|
| 0.2.x / 0.3.x / 0.4.x | `ctx.skills.registerProvider(create)` | **主路径**：插件自带 provider（只读 SKILL.md 的 frontmatter，`rank=600`，`resourceBase`=技能目录），**不 import 任何 `@deepseek-ai/*` 包**，所以装到哪种 DSH 里都能自己跑起来 |
| 0.1.x | `@deepseek-ai/dsh-skill-filesystem` 的 `apply(ctx, config)` | 回退路径：仅当 `ctx.skills.registerProvider` 不存在时才用；此时那个包仍是可选 peer（`optional`），缺了只打日志降级 |

> 为什么不再只用 peer：v2.1.1 及更早只走 0.1.x 那条路，在 DSH **0.2.2-rc.5** 上实测——插件目录解析不到
> 运行时自带的 `dsh-skill-filesystem`（它在 `app.asar` 里），`import` 抛 `ERR_MODULE_NOT_FOUND`，
> 于是 `apply` 只打一条「缺少可选依赖」的日志就返回：**技能一个都没挂上，而插件行、语法检查、自检全绿**。
> 这类静默降级现在由 `tools/plugin_entry_check.mjs` 在 `ci_check` 第 2 项里真跑一遍入口来守。

## 仓库自检（给贡献者与 CI 用，不是给用户用的）

```bash
python tools/ci_check.py -v     # 18 项：py 语法（含 tools/，SyntaxWarning 记失败）/
                                #         node --check（.js + .mjs）+ 插件入口冒烟 + 诊断坏包自检 /
                                #         JSON + 版本号一致性（package.json vs README 徽章 vs CHANGELOG
                                #         vs 生成物 docs/compatibility.md 的生成器版本）/
                                #         技能清单 / 依赖白名单 / npm pack 打包卫生（含**双向不变量**：
                                #         磁盘受管文件全部进包 + 包内文件全部被 git 跟踪）/
                                #         文档路径 + 正文相对链接 / Python 3.9 语法 /
                                #         Markdown 围栏（状态机）/ CI workflow /
                                #         单文件体积 + 常驻上下文 token 预算 / film.json 契约（调 filmcheck.py，规则只留一份）/
                                #         footage.json 契约（调 footagekit.load_footage；缺 numpy/Pillow 记 SKIP）/
                                #         断言条数一致（会先剥掉 ** 强调符再匹配：加粗数字曾经逃过检查）/
                                #         素材预算与 hybrid 形态路由（source_budget 常量、F8 注册、--hybrid-form）/
                                #         版式文字冲突门禁（G13/F9 注册 + 采集钩子）/
                                #         包面清单完整（README 文件结构不漏文件）/
                                #         文档命令行开关一致（--flag 真存在）
```

它**不需要 ffmpeg、字体或网络**，任何机器都能跑；它检查的是"这个仓库作为可分发包是否完整"。
**它不能替代** `skills/video-studio/scripts/selfcheck.py`——那个要 ffmpeg + 中文字体，真的调编码器，
查的是"技能本身还能不能出片"（**150 条**断言）。

产线级自检（多数要 ffmpeg，在 `ci.yml` 的 skill job 里跑；`series_selftest.py` 与 `native_entry_selftest.mjs` 在 repo job 里跑（Linux job 装 fonts-noto-cjk 让预览/封面子项真跑），其余 Node 工具中 `diagnose.mjs` 与 `compat:report` 供本地/发布前手工执行）：

```bash
python tools/footage_selftest.py      # 素材线：自己造带烧录字幕/水印的片子，跑 F1–F11 全链路
python tools/series_selftest.py       # 合集：series.py 契约/派生/override/系列门禁/渲染复用/发布离线用例
python tools/matchstyle_selftest.py   # hybrid：素材画像 -> 图文段配色，含"左右黑带"回归
node tools/plugin_entry_check.mjs   # 插件入口：apply 必须真的注册 provider（0.2.x 契约）
node tools/host_contract_check.mjs # 真实宿主：宿主自己的兼容性判据 + 真 SkillRegistry 上的 list/get（没装 DSH 退 3，未执行）
node tools/diagnose_selftest.mjs    # 诊断入口：好包全绿 + 五类坏包必须报出来（不写工作树）
node tools/diagnose.mjs             # 一行诊断：真包必须 healthy=true
python tools/ci_dirty_stat.py       # 推送前必跑：抓同长度改动被 stat 缓存漏提交（本地绿/远程红的元凶）
npm run compat:report               # 兼容性报告：真跑入口冒烟 + 真实宿主契约 + 仓库体检，生成 docs/compatibility.md
```

`plugin_entry_check.mjs` 与 `host_contract_check.mjs` 是**DSH 兼容性的两半哨兵**：
前者用最小 ctx 桩证明入口跑得通（任何装了 node 的机器可跑），后者用**正在运行的 DSH 自己的**
兼容性判据与 `SkillRegistry` 证明宿主的校验器接受这些返回值（没装 DSH 时记"未执行"，不算通过）。
DSH 换技能注册接口或改候选/定义契约时，插件会静默降级成"一行空插件"，语法检查、selfcheck 全绿，
只有这两条真的跑一遍才发现技能没挂上。

**3.9.0 新增能力的模块自测**（都不联网，`ci.yml` 的 skill job 各有一条独立 step）：

```bash
cd skills/video-studio/scripts
python footagekit.py --selftest   # 素材缓存：SHA-256 键/TTL/原子发布/并发合并/关闭开关
python filmkit.py --selftest      # 编码参数预校验：错配必须在调 ffmpeg 之前被拦
python editlist.py --selftest     # OTIO / CMX3600 导出：时码往返、空档补齐、坏清单报错
python qaasr.py --selftest        # 时间戳可信度：coverage/confidence 与词典外字符降级
python qa_frames.py --selftest    # 观测数必须等于帧数（漏帧要点名）
```

这五个模块的自测同时由 `selfcheck` 第 141 条统一拉起——**自测不接进主套件等于没有门禁**，
这是本仓库反复踩过的坑（脚本里有 assert，CI 里没人调它）。

G11 的逐镜头分数与 `--segments` 的选择性重渲需要真 ffmpeg 渲帧，属于端到端验证，
不在主套件里（主套件要能在没有 ffmpeg 的机器上跑完）；对标依据与未做清单见
[docs/OPEN-SOURCE-BENCHMARK.md](docs/OPEN-SOURCE-BENCHMARK.md)。

`tools/refscan.py` / `tools/asset_license.py` / `tools/audio_offset.py` 是**只读诊断工具**，
没有独立的 `--selftest`：它们的接口与口径由 `selfcheck` 第 107/108 条做 import 级回归，
真实数值由素材线 F1–F11 与 `audio_similarity --strict` 间接覆盖。要在 CI 里单独跑它们，
先给工具补一个 `--selftest`（登进 `ci.yml` 的 skill job），不要只加一条注释说"已验证"。

## License

MIT。新增的四个模块（sfxkit / scorekit / webengine / qa_frames）的**算法思想**改编自
[ai-history-film](https://github.com/Re-Summer75/ai-history-film)（MIT），未复制其文件、未引入其三方依赖；
详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
