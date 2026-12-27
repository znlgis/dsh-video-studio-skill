# DSH 原生入口（Host tools / 斜杠命令）

> 可选能力。技能 provider 仍是主路径；宿主没有 `tools` / `commands` 服务或没接入本模块时，视频工作室照常按技能工作流运行。

## 什么时候用

- 在 DSH 对话里想快速确认视频工程状态：直接输入 `/video-status`（只读，结果不进入模型消息）。
- 想少猜下一步该跑什么：`/video-next`，或让模型调用 `video_next`（结果来自 `make.py next --json`）。
- 模型需要查审查证据/闭环状态：`video_evidence`；需要看一小张预览图：`video_preview`（必须显式确认）；想先试改一句标题/设计参数再看前后对照：`video_experiment`（沙盒，不改正式文件；写回另需确认）。
- 只有接入 `providers/native-entry.js` 且宿主提供对应服务时这些入口才会出现；未接入或服务缺失时静默跳过并打一条 `[video-studio:native]` 警告。

## 接入（由主线程在 `index.js` 完成）

模块不静态依赖任何 `@deepseek-ai/*` 包，可被 Node 直接加载。推荐在 `index.js` 的 `apply(ctx, config)` 注册完技能 provider 之后（`normalizeConfig` 之后）调用：

```js
// index.js —— 仅为接入建议，本模块不修改 index.js
const { applyNative } = await import("./providers/native-entry.js");
const native = applyNative(ctx, normalized?.native); // 也可先传 undefined
// 可选：if (native.warnings.length) warn(ctx, native.warnings.join("；"))
// native.dispose() 可显式释放；ctx 卸载时 Cordis 也会自动释放（applyNative 注册了 ctx.effect + 注入 fiber）
```

如果不想在 `apply` 里 `await import`，可静态 `import { applyNative } from "./providers/native-entry.js"`（模块自身零第三方依赖）。是否接受 `config.native` 这个键由 `index.js` 的 `normalizeConfig` 决定；本模块的配置对象只认下面这些字段：

| 字段 | 默认 | 说明 |
|---|---|---|
| `enabled` | `true` | `false` 时完全不注册，返回 `status: "disabled"` |
| `projectRoot` | 未设 | 固定默认项目目录（绝对路径最佳）；未设时用会话 workingDirectory，再退回 `process.cwd()` |
| `python` | 环境变量 `DSH_VIDEO_PYTHON`，否则 `python` | 启动技能脚本的 Python 命令：只接受单个可执行名/路径，不经 shell；多词命令（如 `py -3`）会告警并回退默认解释器，带空格的真实完整路径仍可用 |
| `timeoutMs` | `20000` | 只读查询（`make.py next` / `evidencepack` / `reviewloop`）子进程超时，夹在 1000–120000 |
| `previewTimeoutMs` | `180000` | 试渲子进程超时，夹在 5000–900000 |
| `previewMaxFrames` | `4` | 试渲单次静帧上限，夹在 1–8 |

未设置的字段走默认；非对象配置/非法值只告警并禁用或回退，不抛错、不影响技能 provider。

### 导出 API（`providers/native-entry.js`）

- `applyNative(ctx, config?, deps?)`：主入口。有 `ctx.inject`/`ctx.effect` 时分别注入 `tools` 与 `commands`，等各自服务可用后注册；无 `inject` 的桩/旧宿主只注册当下已有服务。同步返回 handle：`status`（`registered` / `waiting` / `unavailable` / `disabled` / `disposed`）、`tools`、`commands`、`warnings`、`getState()`、`dispose()`；永不抛错。`deps` 仅供自测注入（`runner` / `env`），生产省略。
- `registerVideoStudioHost(ctx, config?, deps?)`：立即注册到当前已存在的 `tools`/`commands` 服务（不等待），同样返回 handle。
- `createVideoStudioTools(config?, deps?)` / `createVideoStudioCommands(config?, deps?)`：纯工厂，返回手写 `ToolDefinition` / `CommandDefinition` 数组，不注册不写盘。`deps.ctx` 需由调用方给出（工厂默认无会话工作目录，只能回退 `projectRoot`/`process.cwd()`）。
- `resolveNativeOptions`、`resolveProjectRoot`、`boundJson`、`runManagedProcess`、`formatStatusText`、`formatNextText`、`getService`、`errorText` 以及常量 `NATIVE_TOOL_NAMES` / `NATIVE_COMMAND_NAMES` / `SKILL_SCRIPTS_DIR`。

## 工具（模型可调用；`ctx.tools.register`）

注册的是普通对象形式的 rc.4 `ToolDefinition`（`name/description/parameters/output.schema/output.render/execute`），不依赖 `defineTool` 包；输出都是严格 JSON（`toJsonSafe` 去 undefined）。成功/失败一律以 `ok` 布尔值 + `code`/`message` 明确表示，失败不会装成成功。

| 工具 | 写盘 | 作用与来源 |
|---|---|---|
| `video_status` | 否 | `make.py next --json` 得权威 `state{step,why,command,detail}`；附带只读静态事实（`film.json` 标题/段数、`work/design.json`、`out/film.mp4`、`out/QC-REPORT.md` 等存在性）。Python/make 失败时 `ok:false, degraded:true` 且仍给静态事实，`state:null`。 |
| `video_next` | 否 | 只返回权威下一步：`step/why/command/detail`（`<SKILL_DIR>` 原样保留并附说明）；拿不到就 `ok:false`，不猜。 |
| `video_evidence` | 否 | `view=evidence`（默认）调 `evidencepack.py query --work work --json`，可带 `scene`/`at`（秒，0–86400）；无匹配时顶层带 `error`（如 `QUERY_SCENE_NOT_FOUND`），stale/missing/empty/partial 时 `ok:false` 并保留 `state`/`message`/`hint`/`gateCounts`。`view=review` 调 `reviewloop.py status`（`ok` 只表示读取成功；通过看 `state`/`passed`，`state` 枚举 `no-packet`/`no-receipt`/`template`/`stale`/`scored-pass`/`scored-fail`；`template` 态的 `passed:false` 不是失败结论）；`view=history` 调 `reviewloop.py history`。传给结果前用 `boundJson` 有界化（深度/数组/字符串/16000 字符预算，`truncated` 标明截断）。脚本不存在时返回 `ok:false, code:"evidence_unavailable"` 或 `"review_loop_unavailable"`，每次调用都延迟探测（不缓存失败）。绝不调用写子命令（不 build/prepare/score）。 |
| `video_preview` | **是**（仅新建预览目录） | 受控局部试渲：要求 `confirm:true`；读取项目内相对路径的 `design`（默认 `work/design.json`）与 `script`（默认 `film.json`，均须在项目根内、≤2 MiB）；多候选时按 `candidate`（1 起始序号或设计 id，缺省第一个）只取 1 个，写入新建的 `work/native-preview/run-*/input-design.json`，再调 `previewkit.py --design … --script … --outdir <新目录> --n-frames 1..previewMaxFrames --json`，cwd 为项目根。返回相对路径的 `frames`、`sheet`、`outdir`、耗时、降级列表；核验文件真实存在且非空才 `ok:true`。有内部超时（`previewTimeoutMs`）与 `exec.signal` 取消（杀子进程树）；只写唯一新目录，不覆盖 `out/` 或既有 `work/` 产物；`work/native-preview` 若为符号链接则拒绝。 |

参数规则（手写校验，宿主负责把抛出的 `TypeError` 变成 `isError` 工具结果）：只接受声明的参数，未知参数/类型错误/越界直接报错；`project` 省略时用当前会话 workingDirectory（经 `ctx.get("workingDirectory").get(exec.agent.session)`，只读），其次 `config.projectRoot`，再退回 `process.cwd()`。若会话正在远端执行主机（`workingDirectory.host(session)` 返回非空），默认拒绝（`remote_host_unsupported`），显式传本机 `project` 可覆盖。

| `video_experiment` | **是**（仅 `work/experiments/<id>/`；`apply` 才写正式文件且先备份） | 受控修改实验：`action=create/patch/run/apply/discard/status`。仅支持 `film.json` 与 `work/design.json` 的 JSON Pointer 补丁（`ops_json`）；`run` 在沙盒比较 filmcheck/precheck 并渲染前后离线静帧与联系表；`apply` 必须用户同意并传 `confirm:true`，且只在候选 `tested`、目标文件未被外部改动时写回正式文件并备份。详见 [change-experiment.md](change-experiment.md)。 |

`video_preview` 出来的只是 previewkit 的离线合成时间轴静帧与联系表（不合成旁白/配乐），**不是正式成片，也不替代 QA 或人工评审**。错误/超时/取消时可能在新目录留下半成品，返回会带 `outdir` 说明。

`video_experiment` 不支持 `scenes.py` 代码修改或正式 QA；它只覆盖两个 JSON 文件与静态检查。预览为固定 1080p/内置场景的合成静帧，竖屏/自定义场景时与成片可能不同，不能把 `run` 的 `hardChecksOk` 当成整片通过。改正式文件后仍需按标准流程重跑质检、审片与签核。

## 斜杠命令（`ctx.commands.register`；直接面向用户 UI）

| 命令 | 说明 |
|---|---|
| `/video-status [项目目录]` | 只读状态摘要（同 `video_status` 的来源），成功 `{kind:"success",text}`，失败 `{kind:"error",text}`。 |
| `/video-next [项目目录]` | 只读下一步（步骤/原因/命令/说明）。 |

rc.4 真实 `CommandDefinition`：`{ name, description, input?: { hint, attachments? }, handler({agent,rawInput,signal,attachments,commandId}) }`，`handler` 返回 `{kind:"success"|"error", text}`（可 Promise），注册名为小写不含斜杠（`video-status`）。`rawInput` 是命令名后面的原样文本，本模块 trim 并支持成对引号包住的项目目录；超过 1024 字符/含换行或 NUL 返回 error 文本，不抛异常。按 `dsh-commands` 文档与实测，命令在 UI 命令平面执行，日志只追加 `command/run` 与 `command/done`，**不会成为模型消息**。命令不声明 `attachments:true`，带附件的调用会被执行器拒绝。

## present 交付物：rc.4 的实际情况

查了安装内 `@deepseek-ai/dsh-tool-present@0.3.0-rc.4` 的 `src/index.ts`：**不存在 `ctx.present(...)` 这种服务 API**。`present` 是 `dsh-tool-present` 插件用 `ctx.tools.register(defineTool({ name: "present", ... }))` 注册的一个**模型侧工具**，它：

- 依赖 `tools/fs/agents/workingDirectory`，且 `execute` 要求 `exec.agent` 与已打开的 turn（`ctx.agents.turnBoundaryOf(exec.agent.session)`），否则抛 `ToolContextUnavailableError`；
- 只接受 1..maxFiles（默认 8，推荐 1–2）个已存在普通文件，经 `ctx.fs` 解析、`stat` 后返回 `{turn, files}`；
- 用 `pending WeakMap` 在 `tools/result` 事件且 `!result.isError` 时向 Session 追加 `deliverables/presented`。

因此本模块**没有提供也不假装提供**程序化的 present：不创建 `ctx.present`，不伪造 `deliverables/presented`。需要交付时由模型正常调用内置 `present` 工具（rc.4 的 standard/ptc/cordis 预设已挂载），或由主线程后续在真实 Agent 上下文用 `ctx.tools.execute()` 触发已注册的 present 工具（需打开 turn 与 agent 上下文，本模块未做）。

## 只读、安全与有界

- 不直调任何 HTTP/模型 API，不读任何密钥、环境变量密钥或 profile 配置；不启动 GUI、不改 profile、不装插件。
- 子进程 `shell:false`、`windowsHide:true`，环境只用最小白名单（PATH/SYSTEMROOT/TEMP 等 + Python 运行时定位用的 PYTHONHOME/PYTHONPATH/VIRTUAL_ENV/CONDA_PREFIX + `PYTHONUTF8=1`、`PYTHONIOENCODING=utf-8`、`PYTHONDONTWRITEBYTECODE=1`），不透传 `process.env` 里的 token/key。
- `runManagedProcess` 限制 stdout 512 KiB / stderr 16 KiB，超 stdout 上限即杀并标记 `outputLimitExceeded`；超时与 `AbortSignal` 会 `kill` 并在 Windows 额外 `taskkill /T /F` 清后代；整体结果永不 reject。
- 工具返回受 `boundJson` 与 `summarize` 控制；命令文本上限 2400 字符并显式标注 `…（已截断）`。
- 不写工作树/用户目录；`video_preview` 只写 `<项目>/work/native-preview/run-*` 新目录（`mkdtemp`）。

## 真实宿主实测（2026-12-27，本机 DSH 0.4.0-rc.1；历史实测 2026-12-19，DSH 0.3.0-rc.4）

环境：`DSH_INSTALL_DIR=…\DeepSeek Harness\resources\app.asar\dsh\node_modules\@deepseek-ai\dsh`，`DSH_NODE_EXECUTABLE=…\DeepSeek Harness.exe`；安装内 `dsh-tools@0.4.0-rc.1`、`dsh-commands@0.4.0-rc.1`、`cordis@4.3.0`（`dsh-skill@0.4.0-rc.1` 的 `registerProvider(create)`、`BUNDLED_SKILL_RANK=600`、`invocation` 校验与 `0.3.0-rc.4` 一致）。

- `node tools/native_entry_selftest.mjs`：PASS（桩自检，无宿主也可跑；不替代宿主验证）。
- `node tools/native_entry_host_check.mjs`（普通 node 会自动用 Electron 重跑读 asar）：**PASS，99 项校验**（含经真工具流水线执行 create → patch → run → 未确认 apply 被拒 → 确认 apply 并核对备份）。实测：
  - 真 `Cordis Context` + 真 `ToolsService` + 真 `NativeToolRegistry` + 真 `CommandRuntime`；给 `systemPrompt` 提供最小桩（`tools/section/getSectionOrder`）即可挂载 `ToolsService`，无需完整 `dsh-system-prompt`。
  - `applyNative(ctx, {})` 之后（注入生效前 handle 为 `waiting`，生效后 `registered`）`ctx.tools.getAll()` 正好是 `video_status/video_next/video_evidence/video_preview/video_experiment`；`ctx.commands.list(undefined)` 返回 `video-next/video-status` 两个描述符。
  - 宿主 `ctx.tools.execute()` 成功执行四类工具（`isError:false`，规范 `value` 与文本投影合法 JSON）；`/video-status` 与 `/video-next` 经 `CommandRuntime.execute()` 得到 `result.kind:"success"`，fake agent session 只收到 `command/run` + `command/done`。
  - 临时夹具工程（复制自带 `assets/design_fixture.json` 与 `assets/film.json`）：`video_status` 调真 `make.py next --json` 返回 `state.step="intake"`、`film.present=true`；`video_preview({confirm:true,frames:1})` 真 `previewkit.py` 产出 1 帧（2,214,061 字节）与联系表（100,373 字节），耗时约 0.62 秒；`out/film.mp4` 哨兵未被改动。
  - `video_evidence`：空夹具工程下 `view=review` 返回 `ok:true,state:"no-packet",passed:false`（`ok` 只表示读取成功，不表示评审通过）；默认 `view=evidence` 返回 `ok:false,state:"missing"`；`view=history` 返回 `ok:true`；未调用任何写子命令。review-loop-dev 落盘后的只读 CLI 契约（含 `no-receipt` 状态、`QUERY_*` 查询错误码、`template` 态 `passed:false` 非失败结论）已按对方确认文档对齐；本模块的只读封装经桩与真宿主检查覆盖，未见异常。
  - `ctx.tools.assertSupportedJsonSchema` 接受全部参数的/output 的 schema；注意宿主子集**不支持 `minimum`/`maximum` 关键字**，范围校验在 `checkArgs` 里手写，schema 里只写描述。
  - 第二个 `applyNative` 实例与首实例同名注册冲突被真 CommandRuntime 拒绝并进入 `warnings`，首实例不受影响；`handle.dispose()` 后 `ctx.tools.getAll()` 不再含 `video_*`、`commands.find(undefined,"video-status")===undefined`，可再次 `applyNative` 注册。
  - 没有 `DSH_INSTALL_DIR` 时脚本输出 `SKIP 原生入口宿主验证：…（未执行，不等于通过）` 并退出 3；不设置 `DSH_INSTALL_DIR` 的普通 CI 不会把它误当通过。
- 未实测：真实 Web UI 中手动输入斜杠命令的端到端呈现（本次未启动 GUI、未改 profile）、完整模型轮次中由 LLM 自行选择调用工具的行为、多实例/重载下的完整 Cordis 组合、DSH 0.3 早期版本（0.2.x/0.1.x 无 `tools/commands` 服务时走跳过/降级路径，仅桩测）、远程执行主机实际联调（仅验证拒绝逻辑）。

## 自检与文件清单

- `providers/native-entry.js`：本模块（零第三方依赖，Node >=20）。
- `tools/native_entry_selftest.mjs`：Node 桩自检（`node tools/native_entry_selftest.mjs`，约 169 项校验；覆盖配置容错、服务缺失、注册/释放、真实子进程超时/取消/输出上限/环境隔离、全部约定工具与两命令、preview 确认门禁/不覆盖正式产物/输出核验）。
- `tools/native_entry_host_check.mjs`：真实宿主三态检查（0 PASS / 1 FAIL / 3 SKIP）。普通 node 遇到 `.asar` 会用 `DSH_NODE_EXECUTABLE` + `ELECTRON_RUN_AS_NODE=1` 重跑。只用系统临时目录做夹具并清理。
- 主线程登记清单（本模块未改）：`index.js` 接入调用与（可选）`config.native` 键；`package.json` 的 scripts（如 `native:selftest` / `native:host`，以及 compat evidence）；`README(.en).md` 的用户说明；`tools/ci_check.py` 的检查登记；`skills/video-studio/SKILL.md` 的 references 目录行（否则 `diagnose()` 报 `references/native-entry.md` 为孤儿引用——本文件由本任务新建，SKILL.md 归主线程维护）。
