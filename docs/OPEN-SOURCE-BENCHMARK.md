# 开源对标：20 个同类项目、8 项已落地增强、未做清单（v3.9.0）

> 2026-12 更新：见 [OPEN-SOURCE-BENCHMARK-2026-12.md](OPEN-SOURCE-BENCHMARK-2026-12.md)（v4.7.0，P0/P1 全量落地记录）；本文保留为 v3.9.0 历史依据。

> 本文是 3.9.0 的依据：**先看别人怎么做，再决定自己加什么**。
> 每一条结论都标注了来源（仓库 + 文件/章节）与"在本项目落到哪"——
> 没有落点的条目一律放在「未做」里，不假装已经做过。
>
> 调研方式：GitHub API 读 README 与关键源码/契约文件（`/readme`、`/contents`、`/git/trees`），
> 逐一对照本仓库现有实现；三条并行调研分别覆盖"端到端短视频流水线 / 程序化渲染与编码 / 时间轴与可复现基础设施"。

## 0. 一句话结论

本项目的**独特性**不在"能生成视频"（同类很多），而在三件事的组合：
**产物化契约 + 门禁账本（三态、skipped 不算通过）+ 提案冻结与指纹失效**。
同类项目普遍在这三点上缺席——它们跑通得快，但"跑通了"与"对不对"之间没有机器可判的凭据。

因此这次只借鉴**工程机制**，不借鉴它们的整体架构，尤其不引入"让 Agent 自己保证质量"的做法。

## 1. 对比对象分四类

### A. 端到端短视频 / 二创流水线（同思路）

| 项目 | 规模 | 与本项目的关系 | 关键机制 |
|---|---|---|---|
| [MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo) | 148k★ MIT | 最接近的"主题→成片"流水线 | 素材缓存三件套、任务目录互斥、字幕弹簧入场、多 TTS provider |
| [VideoLingo](https://github.com/Huanshere/VideoLingo) | 19.5k★ Apache-2.0 | 字幕/配音搬运线 | 词级转写 + 强制对齐、LLM 断句打标记再回算、人工复核检查点 |
| [VideoCaptioner](https://github.com/WEIFENG2333/VideoCaptioner) | 16.7k★ GPL-3.0 | 字幕工具链 | CLI 分 stage、配置优先级链、断句阈值常量表 |
| [NarratoAI](https://github.com/linyqh/NarratoAI) | 12k★ MIT | 解说类自动剪辑 | 抽帧缓存与视觉并发、**观测数必须等于帧数**的硬契约 |
| [ShortGPT](https://github.com/RayVentura/ShortGPT) | 8.2k★ MIT | 已停更（2025-02） | 剪辑步骤 Enum + JSON 步骤文件（只借思路） |

### B. Agent 化视频生产平台（同交付形态）

| 项目 | 规模 | 关键机制 |
|---|---|---|
| [OpenMontage](https://github.com/OpenMontageInc/OpenMontage) | 86k★ AGPL-3.0 | 13 个 pipeline YAML + 22 个产物 schema + checkpoint 四态 + 逐镜 contact sheet 审批 |
| [film-studio-skills](https://github.com/machina-exm/film-studio-skills) | 194★ | 7 个串行 skill，两道 gate 卡一致性 |
| [remotion-superpowers](https://github.com/DojoCodingLabs/remotion-superpowers) | 198★ MIT | 官方 skills + MCP + 渲染后 AI review 回路 |
| [generative-media-skills](https://github.com/calesthio/generative-media-skills) | 270★ MIT | 每个 skill 带 EVAL.md，确定性检查下沉为脚本 |

> **架构上是反面参照**：OpenMontage 自述"No Python orchestrator"——质量靠 Agent 自觉。
> 本项目的价值恰恰在相反方向（确定性脚本兜底 + 门禁判据），所以**只借协议，不借架构**。

### C. 程序化渲染 / 编码工程（同技术）

| 项目 | 规模 | 关键机制 |
|---|---|---|
| [Remotion](https://github.com/remotion-dev/remotion) | 78k★ | 帧号驱动、多段 `frameRange`、编码参数预校验矩阵 |
| [Motion Canvas](https://github.com/motion-canvas/motion-canvas) | 20.8k★ MIT | 渲染=逐帧 seek、PNG 流灌 ffmpeg 带背压 |
| [Revideo](https://github.com/midrender/revideo) | 4.3k★ MIT | 并行渲染 + 分片拼接、WebCodecs |
| [Av1an](https://github.com/rust-av/Av1an) | 2k★ GPL-3.0 | **逐场景 TargetQuality**（探针选 CRF、分位数卡阈值）、provenance 指纹、两阶段取消 |
| [auto-editor](https://github.com/WyattBlue/auto-editor) | 6.3k★ | `--edit` S-表达式、CMX3600/EDL 等导出生态 |

### D. 时间轴 / 可复现 / 音频算法（同技术）

| 项目 | 规模 | 关键机制 |
|---|---|---|
| [OpenTimelineIO](https://github.com/AcademySoftwareFoundation/OpenTimelineIO) | 2.1k★ Apache-2.0 | RationalTime（防帧率漂移）、Gap 显式留白、adapter 插件 |
| [DVC](https://github.com/treeverse/dvc) | 16k★ Apache-2.0 | 阶段依赖图 + 内容 hash 判脏 + run-cache（命中直接恢复产物） |
| [whisperX](https://github.com/m-bain/whisperX) | 26.5k★ BSD-2 | 强制对齐；**词典外字符拿不到时间戳**是已知局限 |
| [datasketch](https://github.com/ekzhu/datasketch) | 3k★ MIT | MinHash/LSH；`_optimal_param` 用误判率反推参数 |
| [RouteLLM](https://github.com/lm-sys/RouteLLM) | 5.7k★ Apache-2.0 | 成本-质量曲线校准路由阈值 |
| [ai-history-film](https://github.com/Re-Summer75/ai-history-film) | 38★ | 本项目 4 个模块的算法思想来源（见 THIRD_PARTY_NOTICES） |

## 2. 已落地：8 项（v3.9.0）

| # | 借鉴 | 来源 | 落在哪 | 为什么值得做 |
|---|---|---|---|---|
| A1 | 逐场景质量目标（分位数卡每一段，而非整片一个阈值） | Av1an TargetQuality | `qavmaf.py` 的 `per_shot` + G11 | 实测 12 段片单段 VMAF 最低 71、全片均值仍 94.6：均值会把糊镜头平均掉 |
| A2 | 多段 frameRange（只重渲指定区间） | Remotion `frameRange` | `render.py` `--segments` / `--only-stale` | 改一个镜头不该重渲整片；且"其余段不可复用"必须报错，不能悄悄渲 |
| A3 | 素材缓存三件套（hash 键 / TTL / 原子发布 + 锁分片） | MoneyPrinterTurbo `material_cache` | `footagekit.py` | 同素材反复检索与并行任务重复下载是纯浪费；半截缓存比不缓存更危险 |
| A4 | 时间戳可信度与词典外字符显式降级 | whisperX Limitations + VideoLingo 对齐覆盖 | `qaasr.py` `coverage`/`confidence` | 召回只证明"词对得上"，不证明"时间戳可信"；后者才是字幕/cue 的前提 |
| A5 | 观测数必须等于输入帧数 | NarratoAI `frame_observations` | `qa_frames.py` `frame_alignment` | 少算几帧还报 ok 是最危险的失败——漏掉的帧里可能正是白闪 |
| A6 | 编码参数组合预校验矩阵 | Remotion `validateSelectedPixelFormatAndCodecCombination` 等 | `filmkit.py` `validate_encode_params` | 拼错 preset 会被 ffmpeg 静默替换成默认值：参数没生效却毫无提示 |
| B1 | OTIO 出口（RationalTime / Gap / metadata） | OpenTimelineIO | `editlist.py --format otio` | 有理数时间防帧率漂移；给 PR/Resolve/FCP 一条标准入口 |
| B2 | CMX3600 EDL 出口 | auto-editor 导出生态 | `editlist.py --format cmx3600` | 老牌 NLE 与"不装新工具"的交付场景仍需要 EDL |

### 落地时的共同原则

1. **只加不改**：所有新增门禁字段都是附加的，默认行为与 3.8.0 一致（默认 `warn`，不阻断交付）。
2. **拿不到就记 None，不写 0**：置信度、覆盖率、逐镜头分数都遵守这条——0 会被读成"查了且很糟"。
3. **不引新依赖**：OTIO 用手写 dict、CMX3600 用标准时码；缓存只用标准库。
4. **新能力必须有自测，且自测要进主套件**：五个模块的 `--selftest` 由 selfcheck 第 141 条与 CI 的独立 step 双向兜住。

## 3. 未做：想清楚了但这次不做

| 项 | 来源 | 为什么不做 |
|---|---|---|
| 按镜头探针选 CRF（真正的 per-shot TargetQuality 闭环） | Av1an | 需要每段多轮编码探针，成本是当前的数倍；当前先把"看得见哪段差"做出来，闭环留到有真实返工需求时 |
| run-cache（命中直接恢复产物，不执行命令） | DVC | 现有 `stagewatch` 只判脏 + 给最小重跑命令；加 run-cache 要处理产物寻址与大文件存储，收益主要在长片反复迭代，先观察 |
| 用 LSH/HNSW 重构跨片去重 | datasketch | 台账上限 500 条，O(n²) Jaccard 完全够用；LSH 在此规模是纯加复杂度 |
| 移植 OpenMontage 的 Agent 编排 | OpenMontage | 与本项目"确定性脚本兜底"方向相反；且 AGPL-3.0 与 MIT 不兼容 |
| VideoCaptioner / Av1an 代码级借鉴 | 二者 | 均为 GPL-3.0，会污染 MIT 许可；只借思路 |
| 跟随 ShortGPT 实现 | ShortGPT | 2025-02 起事实停更，依赖的旧 API 不可靠 |
| 用 Remotion/Revideo 替换 PIL 引擎 | 两者 | 会丢掉"零素材、零 Node 依赖"这条卖点 |
| G16 阈值按成本曲线自动校准 | RouteLLM | 需要足够的 `llm-cost.jsonl` 历史样本；当前阈值是标定值，先积累数据 |

## 4. 怎么复现本文的验证

```bash
# 主套件（含这次新增的 3 条回归）
python skills/video-studio/scripts/selfcheck.py

# 新能力的模块自测（也可单独跑）
cd skills/video-studio/scripts
python footagekit.py --selftest    # 素材缓存：原子性/TTL/并发合并/开关
python filmkit.py --selftest       # 编码参数预校验
python editlist.py --selftest      # OTIO / CMX3600 导出
python qaasr.py --selftest         # 时间戳可信度与降级
python qa_frames.py --selftest     # 观测数 == 帧数

# 仓库级体检与漂移守卫
python tools/ci_check.py -v
python tools/drift_check.py
```

> 说明：G11 的逐镜头分数与 A2 的选择性重渲都需要真 ffmpeg 渲帧，属于端到端验证（见 CHANGELOG 3.9.0 记录的实测数字），
> 不在主套件里——主套件要能在没有 ffmpeg 的机器上跑完。
