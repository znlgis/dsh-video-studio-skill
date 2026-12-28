# 开源对标 2026-12（v4.7.0 落地记录）

> 本文是 4.7.0 的依据与落地对照：2026-12-28 对 2026 H2 GitHub 同类开源项目的调研（22 个代表项目，四份原始报告见 `work/benchmark-2026-12/`，本地调研产物不入库），经用户确认后**P0-7 项 + P1-10 项全部落地**。
> 基线见 [OPEN-SOURCE-BENCHMARK.md](OPEN-SOURCE-BENCHMARK.md)（v3.9.0，20 个项目、8 项增强）。本次不重复基线，只记录新结论与落地。

## 1. 结论

- 2026 H2 同类项目的共同方向：**参考视频逆向/复刻、可编辑时间线与共享工程、确定性细粒度质检、审片真实性纪律、外部调用与依赖治理**；引擎层面继续向浏览器/Rust/GPU 演进，本项目坚持 PIL 默认、零 Node 硬依赖、文件系统即状态，只吸收检查层/缓存层/证据层。
- 本项目的相对优势保持不变：确定性门禁账本 + 三态语义（skipped ≠ 通过）+ 提案先行无模板 + 中文实测时长排轴 + 系列一致性 + 可复现自检。
- 全部新能力按“只借机制、净室重写、不新增依赖、新门禁先 advisory”落地；未引入任何外部代码或模板库。

## 2. 落地对照（P0/P1 → 代码/测试/来源）

| 编号 | 落地项 | 落点 | 自测/接入 | 来源与许可（仅借思想/规则，均独立重写） |
|---|---|---|---|---|
| P0-1 | 参考片逆向 REFERENCE.md 分层包 | `scripts/refbreak.py`、`intake.py --ref`、`references/reference-remake.md` | `tools/refbreak_selftest.py`（9）；skill CI | rea-video（Apache-2.0）格式与方法论 |
| P0-2 | 素材粗剪决策层 | `footage.py` roughcut、`footagekit.py`、`footageedit.py`、`references/footage.md` | `tools/footage_roughcut_selftest.py`（15）；skill CI | ffmpeg-skill（MIT）、ghost-editor（MIT）、herk-edit-kit（MIT） |
| P0-3 | 首帧/钩子/运动健康/冻结×有声 | `qa_frames.py`、`render.py` G19/G20、`references/frame-qa.md` | `qa_frames --selftest`（28）、`tools/qa_gates_selftest.py`（5）、`selfcheck` 145/146 | huashu-motion（MIT）、cinecode（MIT）、ffmpeg-skill（MIT）、open-edit（Apache-2.0）；video-talkcraft（PolyForm-NC，仅母版前探针思路） |
| P0-4 | 屏幕文字真实性与可读性 G21 | `qatext.py audit_scan`、`render.py`、`references/delivery-gates.md` | `qatext --selftest`、`qa_gates_selftest.py`、`selfcheck` 146 | open-edit（Apache-2.0）、hyperframes（Apache-2.0） |
| P0-5 | 声明式变更校验 G18 | `scripts/changecheck.py`、`render.py --expect-*`、`filmcheck.py`、`schemas/film.schema.json` | `changecheck --selftest`（8）、`selfcheck` 145/146 | ffmpeg-skill（MIT `changecheck.rs` 判据） |
| P0-6 | 审片证据包与评审真实性 | `reviewkit.py`、`evidencepack.py`、`reviewpacket.py`、`reviewbrief.py`、`reviewloop.py`、`critic.py`、`render.py st_review`、`references/review-loop.md` | `tools/wg_review_selftest.py`（19）、`reviewloop_selftest.py`（37）、`review_integration_selftest.py`（15）、`selfcheck` 149 | hyperframes（Apache-2.0）、OpenChatCut（AGPL，仅预算/验收循环思想）、popost（附加条款，仅真实性纪律）、SeeCut（PolyForm-NC，仅换位/看帧/核验思想）、huashu-motion（MIT）、WeftCut/scarlet（MIT） |
| P0-7 | 外部调用账本 | `scripts/callledger.py`、`filmkit.py` TTS、`llmroute.py`、`references/audio.md` | `tools/callledger_selftest.py`（8）；repo CI | Orkas（MIT，README 机制）、VideoLingo（Apache-2.0 原子发布）、baocut（source-available，仅思想） |
| P1-1 | 定位式反馈 + 人工覆盖层 | `scripts/overrides.py`、`issueledger.py`、`evidencepack.py`、`changekit.py`、`make.py changes/revert-change`、`gates.content_hash` | `wg_review_selftest.py`、`changekit_selftest.py`（6）、`selfcheck` 149 | huashu-motion（MIT data-om-id/inbox 思想）、openfilm（MIT overrides）、WeftCut/scarlet（MIT） |
| P1-2 | 失鲜原因/降级账本/检查缓存 | `stagewatch.py`、`scripts/degradations.py`、`scripts/checkcache.py`、`gates.py` 报告 | `wg_review_selftest.py`、`selfcheck` 149 | ai-shortVideo-pipeline（MIT）、hyperframes（Apache-2.0 checkCache 思路）、baocut（仅思想） |
| P1-3 | 镜头索引/EDL 不变量/接缝质量 | `footagekit.detect_scenes`、`footageedit.py`、`footageqa.py` F10/F11、`qaasr.cut_word_loss*` | `footageqa_invariants_selftest.py`（7）、`footage_selftest.py`（25） | VideoAgent（MIT）、herk-edit-kit（MIT）、reels-edit（MIT）、ghost-editor（MIT） |
| P1-4 | 字幕负载分级 + 逐词高亮 | `sublint.py`、`filmkit.draw_subtitle`、`designkit.py`、`schemas/design.schema.json`、`qaasr.py` | `sublint --selftest`（18）、`qa_gates_selftest.py`、`selfcheck` 147 | SmartSub（MIT 阈值思路）、MoneyPrinterTurbo（MIT 逐词字幕思路） |
| P1-5 | 可选本地 TTS + 时长适配 | `scripts/tts_local.py`、`voicekit.py`、`filmkit.py`、`references/audio.md` | `tools/tts_local_selftest.py`（6）；repo CI | huashu-motion（MIT kokoro.py 思路）、YouDub/VideoLingo（Apache-2.0 对齐线索） |
| P1-6 | 剧本前置评审 + EVAL + 故障注入 | `scripts/scriptjudge.py`、`propose.py --script-judge`、`docs/EVAL.md`、`tools/fault_inject.py`、`references/script-judge.md` | `script_judge_selftest.py`（5）、`fault_inject --run`（26）；CI | clipforge（AGPL，四维评审思想净室重写）、generative-media-skills（MIT EVAL 结构）、AV-Fail（MIT 故障注入） |
| P1-7 | 源级确定性扫描 + 字体体检 | `scripts/sourcelint.py`、`precheck.py`、`preflight.py`、`webengine.py`、`references/sourcelint.md` | `sourcelint_selftest.py`（7）、`sourcelint --selftest`（10）；repo CI | hyperframes（Apache-2.0）、code-video-showcase（MIT）、huashu-art-motion（MIT） |
| P1-8 | 多平台发布矩阵 | `publishkit.py matrix/verify/all`、`make.py publish-matrix`、`platforms.py` 别名 | `publish_matrix_selftest.py`（10）；repo CI | MoneyPrinterTurbo（MIT）、code-video-showcase（MIT 规格表） |
| P1-9 | 系列素材/hybrid 线 + 反提 | `series.py`、`schemas/series.schema.json`、`references/series.md` | `series_footage_selftest.py`（39）、`series_selftest.py`（53） | FireRed-OpenStoryline（Apache-2.0）、本项目既有 series 设计 |
| P1-10 | 评分/台账/编码质量 | `reviewscore.py`、`issueledger.py`、`qavmaf.py`（v1/CAMBI/dist-delay/最差帧） | `reviewscore --selftest`（20）、`qavmaf --selftest`（14） | FrontierCutBench（Apache-2.0）、agentic-vbench（Apache-2.0）、Netflix/vmaf（BSD+Patent）、ffmpeg-quality-metrics（MIT） |

## 3. 本轮不做（保持边界）

- 不替换默认 PIL 引擎为 HyperFrames/Remotion/fframes/Rust GPU；不引入模板/风格/镜头库进 `stylekit` 默认表。
- 不用 VLM/奖励模型替代确定性门禁；不引 MFA/Demucs/Florence+LaMA 等重型 ML 依赖。
- 不复制 GPL/AGPL/PolyForm-NC/FSL/source-available 项目代码或文案；仅方法/规则重写。
- 默认不自动上传社媒、不做 C2PA 真实签名、不做长视频高光切片与 inpainting 去水印/硬字幕（现有 crop 规避与诚实边界保留）。
- 检查缓存模块已实现但未默认接入 G11；`--script-judge`/`publish-matrix`/`roughcut` 保持显式启用，不改变既有主路径默认行为。

## 4. 复现验证

```bash
python tools/ci_check.py -v
python skills/video-studio/scripts/selfcheck.py
python tools/callledger_selftest.py && python tools/tts_local_selftest.py
python tools/refbreak_selftest.py && python tools/sourcelint_selftest.py
python tools/footage_roughcut_selftest.py && python tools/footageqa_invariants_selftest.py
python tools/qa_gates_selftest.py && python tools/wg_review_selftest.py
python tools/publish_matrix_selftest.py && python tools/series_footage_selftest.py
python tools/script_judge_selftest.py && python tools/fault_inject.py --run
```

本机实测（2026-12-28，Windows + Python 3.12 + ffmpeg 9.1-full）：`ci_check` 18/18；`selfcheck` 见 CHANGELOG 4.7.0「验证结果」；各模块自测见上表。
