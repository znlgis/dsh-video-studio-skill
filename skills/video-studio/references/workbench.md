# 审片工作台（最小只读客户端）

审片工作台把视频工程已有的评审状态、阻断问题与证据图片放到 DSH Web GUI 的现有外壳中：侧栏出现 **审片工作台** 入口，主区域显示项目概览；不打开替代服务器，不改写项目文件，不调用任何外部模型 API。本文随 v3.11.0 工作分支交付，主线程计划随下一版本统一发布。

> 验证边界先写清楚：客户端 bundle 已在 Node VM 中通过模块加载契约、注册与状态流自检；Host 聚合与安全边界已在真实 `reviewloop.py` / `evidencepack.py` 的空工程和夹具上实测。**本轮没有把插件装进或重启正在运行的 DSH profile，因此真实 GUI 的显示、真实登录 Cookie 放行和真实 `workspaceRegistry` 注入尚未在本任务中实测。** 下文“已验证”与“待宿主验证”分开标注。

## 文件与职责

| 文件 | 职责 |
| --- | --- |
| `clients/workbench-core.js` | 纯函数：项目相对图片路径白名单、路径归一化与边界判断、图片魔数嗅探、证据/门禁/问题归一化与按 id 合并。 |
| `clients/workbench-host.js` | 只读 Host：项目发现、状态读取、三个 exact 资源路由、overview 聚合与注册/清理。复用 `providers/native-entry.js` 的 `resolveNativeOptions`、`getService`、`runManagedProcess`，不新增依赖。 |
| `clients/workbench-client.js` | 免构建浏览器 bundle：`window.__ModuleLoader__.load({ id: 包名, factory(require) })`，只 `require("react")`，注册 `sidebar.panellist` 的图标入口与 `main` 的 `video-review-workbench` 面板。 |
| `tools/workbench_host_selftest.mjs` | Host/核心自测：路径与 symlink 越界、项目 ID、聚合、路由鉴权元数据、真实 Python 空工程桥接。 |
| `tools/workbench_client_selftest.mjs` | 客户端 bundle 注册契约、槽位 id、样式 token、无 Harness Client 包导入、无文件系统访问。 |
| `tools/workbench_client_render_selftest.mjs` | **沙箱 fake React** 的组件状态流检查：项目加载、问题切换、图片 URL 切换、刷新、空态、401 与 500 错误。不是浏览器渲染证据。 |

## 界面与只读行为

- 侧栏入口：`sidebar.panellist`，`id: "video-review-workbench"`、`order: 35`、`label: "审片工作台"`，内联 SVG 图标（`currentColor`，随宿主主题）。
- 主面板：`main` 的 keyed 槽位，`key: "video-review-workbench"`；只替换中央列，切回对话可点「返回对话」（`ctx.get("layout").selectPanel(null)`，失败静默降级）。
- 工具栏：多工程时出现选择框、手动「刷新」（没有定时轮询）、「返回对话」。
- 概览卡：总体判定、评审回执（轮次 / 加权分）、阻断项数、机器门禁计数、证据快照（验收帧数 / 错误与警告）、人工签核进度。
- 问题清单 → 证据查看器：点击一条问题后显示它的文字证据，以及对应验收帧（`work/review/frames/...`）或联系表（`work/review/_sheet.png`）。问题没有文字引用时按场景 id / 证据项的 scene 关联；完全定位不到时明确标注「回退」到联系表；无图片时显示空态，不伪造路径。图片加载失败提示重新生成或刷新。
- 阶段记录：从 `work/manifest.json` 的 `stages` 展示已记录阶段、时间与产物名；**只陈述有记录，不自行断言新鲜度**。
- 机器门禁与人工签核：展示 `work/gates.json` 的条目/状态/明细，以及 `work/signoff.json` 按当前 `contentHash` 对照后的五道签核（`style/stills/facts/review/release`）。门禁账本与证据包 `contentHash` 不一致时显示警告。
- 证据信号：列出 `EVIDENCE.json` 的 error/warning/skipped 条目；诊断折叠区展示降级原因。
- 文案目前为静态中文，未接入 `ctx.locale` 字典；因此注册项不带 `locale` 选项。这是已知的最小版本限制。
- 样式只用 `--dsw-alias-*` 等宿主 token，类前缀 `vswb-`，组件内渲染 `<style>`；没有字面十六进制颜色、全局 DOM 写入或第二应用根。

## 数据来源与判定口径

| 数据 | 来源 | 说明 |
| --- | --- | --- |
| 评审回执结论 | `reviewloop.py status --work work --json`（Host 子进程） | 结论、轮次、加权分、绑定/stale 状态、台账汇总都来自该只读输出；只有 `state == "scored-pass"` 且 `review.passed == true` 才算「审片通过」。 |
| 证据快照 | `evidencepack.py query --work work --json`（Host 子进程） | 沿用证据自校验、指纹与过期判断；过期时返回旧快照供对照，UI 显示过期横幅。 |
| 问题 | `work/review/REVIEW.json` 的 `issues`、`work/issues.json` 的 `issues`、`SCORE.json` 的 `blocking_issue_ids` 与顶层 `codes`、`EVIDENCE.json` 的 error/warning | 回执与台账按 id 合并，台账的生命周期字段优先；Score 标阻断的补入；证据 error 作为阻断、warning 作为非阻断，各自带 `evidence:` id。最多 200 条。 |
| 阶段 | `work/manifest.json` | 读 `stages.<id>` 的 `at/atText/outputs`，按固定阶段顺序列出。 |
| 门禁 | `work/gates.json`（缺失时用 `EVIDENCE.json` 的 `gates` 对照） | 计数来自当前账本；`gates.match` 仅比较两处 `contentHash`。 |
| 人工签核 | `work/signoff.json` + `work/gates.json` 的 `contentHash` | 缺失或未绑当前指纹 → skipped；approved 且指纹一致 → pass；approved 但指纹过期 → stale；其他 verdict → fail。 |

判定顺序（`summary.verdict`）：
1. 评审状态 `stale` → `stale`（材料已变，结论过期）；
2. 评审 `scored-fail`、存在阻断问题或机器门禁失败 → `blocked`；
3. 评审 `scored-pass` 且没有上述阻断 → `passed`（界面显示「审片通过（不代表交付签核）」）；
4. 其他情况（尚无评审包/回执/评分）→ `pending`（待评审/尚无结论）。

缺文件是合法状态：例如没有 `work/review/EVIDENCE.json` 时，证据状态为 `missing`、不伪造错误项；评审桥不可用（Python 缺失、超时）会在诊断区与状态卡标明并保持页面可用。

## 只读与访问边界

### 宿主路由

Host 通过 `ctx.inject(["webServer"], ...)` 拿到 DSH 0.3.0-rc.4 的 `webServer.register`，只注册三条 **exact** 路由：

- `GET/HEAD /api/video-studio/workbench/projects`：列出有评审痕迹的视频工程（不透明 id、标题、标记摘要、诊断）；
- `GET/HEAD /api/video-studio/workbench/overview?id=<24 位十六进制>`：聚合后的只读概览；
- `GET/HEAD /api/video-studio/workbench/asset?id=<id>&path=<白名单相对路径>`：联系表或验收帧图片。

每条路由都是 `{ kind: "exact", path, auth: "required", resource }`。`resource` 只在 DSH WebServer 的鉴权通过后收到 GET/HEAD；鉴权、Cookie、Host/Origin 策略由宿主统一的 `webserver/authorize` 链负责，插件不自行放行。返回头包含 `Cache-Control: no-store`、`X-Content-Type-Options: nosniff`；图片另加 `Cross-Origin-Resource-Policy: same-origin` 与 `Content-Security-Policy: default-src 'none'; sandbox`。

### 工程发现

- 显式来源优先：插件配置 `native.projectRoot`（必须指向存在的目录，否则只报诊断）。
- 可选来源：宿主 `workspaceRegistry.list()` 中带该项目标记的条目——`film.json`、`work/gates.json`、`work/manifest.json`、`work/issues.json`、`work/review/{EVIDENCE.json,REVIEW.json,SCORE.json,PACKET.md,packet.json}` 任一存在。无标记的工作区不会出现在列表里。
- 项目 id 是规范化真实路径的 SHA-256 前 24 位十六进制；浏览器永远不传文件系统路径，每个请求都从当前候选列表重算并匹配 id，因此 id 不提供任意目录访问能力。API 返回与前端状态不包含工程绝对路径。
- `native.enabled` 只控制原生工具/命令；工作台路由沿用 `native.projectRoot` 与 `native.python`，不因原生工具关闭而消失。Python 未知项仍按 `resolveNativeOptions` 的规则处理。

### 文件与图片

- 状态 JSON 固定只在项目根内的 `work/...` 相对路径读取；先 `realpath` 再比较规范化边界，并限制单文件 ≤ 2 MiB、必须为普通文件。坏 JSON、超限、符号链接越界均返回非成功状态并进入诊断，不抛进程异常。
- 子进程命令固定为包内 `reviewloop.py status --work work --json` 与 `evidencepack.py query --work work --json`；`cwd` 为项目真实路径；`shell:false`，最小环境变量（不含 DSH 密钥类变量），超时 3–60 秒（沿用 native 超时，默认 20 秒），stdout 上限 4 MiB；stderr 最多回传 400 字符。
- 图片仅接受 `work/review/_sheet.png` 或 `work/review/frames/<单层文件名>.(png|jpg|jpeg|webp)`；拒绝绝对路径、反斜杠、`:`、控制字符、`.`/`..` 段与子目录。读取前验证 realpath 仍在 `work/review` 内、常规文件、0 < 大小 ≤ 16 MiB，并用文件魔数校验 PNG/JPEG/WebP 与扩展名一致。`work/qa/...` 或项目其他目录的图片不可通过该路由读取。
- 前端只请求同源 JSON 与白名单图片（`credentials: "same-origin"`）；没有任何写请求、上传、执行或外部网络请求。

## 接入清单（主线程统一修改，本任务不改这些文件）

### 1. `package.json` 精确新增字段

```json
{
  "exports": {
    "./client": "./clients/workbench-client.js"
  },
  "dsh": {
    "client": {
      "platform": "web"
    }
  },
  "files": [
    "clients"
  ],
  "scripts": {
    "workbench:selftest": "node --test tools/workbench_host_selftest.mjs tools/workbench_client_selftest.mjs tools/workbench_client_render_selftest.mjs"
  }
}
```

以上是增量片段：保留现有 `exports`、`dsh.bundle`、`files` 与 `scripts` 的其它条目。`dsh.client` 在已安装 `dsh-client-modules` 0.3.0-rc.4 的 `parseDshClient` 中只强制 `platform` 为字符串；本 bundle 不声明 `inject`/`external`/`immediately`，因为不依赖其它客户端包、React 属于宿主模块表，且槽位用声明感知的 `ctx.slots.inject` 等待。`files` 必须包含 `clients` 才可打包；`./client` 导出是 `dsh-client-modules` 扫描所必需。

### 2. `index.js` 的 `apply` 接入（由主线程完成）

在 `apply(ctx, config)` 内、`attachNative(...)` 附近增加动态加载并注册只读路由；永不把异常抛回宿主，并把清理挂到返回 handle 上：

```js
let workbenchHandle;
import("./clients/workbench-host.js").then((mod) => {
  workbenchHandle = mod.registerWorkbench(ctx, normalized);
  for (const line of workbenchHandle?.warnings || []) warn(ctx, line);
}).catch((error) => warn(ctx, "审片工作台不可用，已仅保留技能模式：" + errorText(error)));
```

- `registerWorkbench(ctx, normalized)` 接受归一化后的插件配置（读取其中的 `native`）；也兼容只传 native 配置对象。
- 建议挂在 `apply` 的可选生命周期清理中（与 native handle 一同 `await dispose()`），或让 Cordis 插件 fiber 卸载时调用；handle 提供 `getState()`（`registered/waiting/warnings/routes`）与 `dispose()`。
- `registerWorkbench` 通过 `ctx.inject(["webServer"], ...)` 注册；无 webServer 时只记录 warning，不影响技能与原生工具。
- 如果想要原生工具继续维持 `inject = ["skills"]` 的既有行为，不需要改动导出注入；工作台走独立的可选 `webServer` 注入。
- 可选：同时在 native 工具/命令中暴露一个只读状态或 overview 入口并不是本最小版本的一部分；当前 UI 只读显示，不新增写操作。

### 3. `tools/ci_check.py` 登记清单（由主线程完成）

- JS 语法（`t_js` 附近）：当前只检查 `ROOT/*.js`、`assets/web/*.js`、`tools/*.mjs`；把 `sorted((ROOT / "clients").glob("*.js"))` 加入语法检查列表（并断言非空），确保三个客户端/Host JS 被 `node --check`。
- 在 `t_js` 内运行三个自测（失败即 FAIL）：`node --test tools/workbench_host_selftest.mjs`（含真实 Python 子进程，超时约 180 秒）、`tools/workbench_client_selftest.mjs`、`tools/workbench_client_render_selftest.mjs`，并将结果计入返回摘要。也可以只登记 `npm run workbench:selftest`（需要 CI 镜像有 Python 3.9+ 与 Node 20+；无 Python 时不应记成通过）。
- 打包卫生/`files` 校验处若存在固定期望文件清单，加入 `clients` 目录与 `exports["./client"]`、`dsh.client.platform === "web"`；确认 `npm pack --dry-run` 包含三个 `clients/*.js`。
- 文档门禁：`tools/ci_check.py` 的「references 必须被 SKILL.md 正文点名」会检查 `skills/video-studio/references/workbench.md`；需在 `skills/video-studio/SKILL.md` 的参考索引中登记（提到 `references/workbench.md` 或 `workbench`）。本任务不改 SKILL.md。
- 若存在文档路径扫描，请对本文的 `reviewloop.py` / `evidencepack.py` 等名称按现存脚本核对；本文不添加相对 Markdown 图片链接。

## 已运行测试与实测结果

在仓库根运行：

```sh
node --test tools/workbench_host_selftest.mjs tools/workbench_client_selftest.mjs tools/workbench_client_render_selftest.mjs
node --check clients/workbench-core.js
node --check clients/workbench-host.js
node --check clients/workbench-client.js
```

本轮实测：三份自测共 **16 项全部通过**（Host/核心 8 项、bundle 契约 4 项、沙箱状态流 4 项）。覆盖要点：

- 真实 `reviewloop.py status` 在空 `work/` 上返回 `state=no-packet` JSON；真实 `evidencepack.py query` 缺失 `EVIDENCE.json` 时退出码 1 仍被解析为结构化 `missing`；空工程 verdict 为 `pending`，不误报通过。
- 夹具聚合：评审 `scored-fail`、台账+回执去重、Score 阻断码、证据 error → 阻断 / warning → 非阻断、问题文本中的帧文件名/场景 id 关联到安全图片 URL、无匹配回退联系表、阶段顺序、门禁指纹一致、签核通过/过期判定。
- 工程发现：配置根总是列出；无标记的 registry 工作区被忽略；有标记的被纳入；不存在的配置根进入诊断；列表和概览不含绝对路径；id 非法返回 400，未知 id 返回 404。
- 图片路由：合法 PNG 返回 200 并带正确 MIME/安全头；`work/qa` 路径、编码/未编码穿越、子目录、非位图后缀、盘符绝对路径、空路径 → 400；不存在 → 404；伪造 PNG → 415；超过 16 MiB → 413；指向 review 目录外的 symlink → 403（若运行环境无法建 symlink 则跳过该单项）。
- 注册：三条 exact 路由向 `webServer.register` 注册并逐一清理；缺少 webServer 时只告警。
- 客户端 bundle：Node VM 执行只发生一次 `window.__ModuleLoader__.load`，id 等于包名，无顶层 fetch；`apply` 只注入 `sidebar.panellist` 与 `main` 两个槽位，id/key 一致；样式只出现宿主 token，不导入任何 `@deepseek-ai/*` 客户端包；fake React 状态流验证加载、切换问题、换图、刷新、空态、401 与 500 错误。

安装 checkout `@deepseek-ai/dsh` 的版本经本机 ASAR 读取确认为 **0.3.0-rc.4**；已对照 `dsh-host-webserver` 的 `WebRoute`（`kind/path/resource/auth`）、`dsh-client-ui-sidebar` 的 `sidebar.panellist`、`dsh-client-ui-layout` 的 `main` keyed 槽、`dsh-client-modules` 的 `dsh.client` 解析规则，以及 `~/.dsh/profiles/desktop/node_modules/@dickpy/dsh-imagegen` 的公开插件实现核对注册方式。

## 未验证边界与后续建议

1. **真实 DSH GUI 未渲染验证**：按任务约束没有把插件装进/启用至运行中的 desktop profile，也没有重启 DSH 或启动替代服务器。因此 `审片工作台` 是否出现在侧栏、主面板布局在中/窄宽度与亮/暗主题的实际视觉、真实 React 对 bundle 的加载与错误边界均待主线程接入后在现有 GUI（http://127.0.0.1:62940）中确认。
2. **真实鉴权/Cookie 未联调**：路由明确声明 `auth: "required"`；DSH `WebServer` 的鉴权链未在本任务中通过真实浏览器验证。接入后应先确认已登录页面能读取 JSON/图片，未登录请求得到 401，而不是绕过宿主鉴权。
3. **真实 `workspaceRegistry` 注入未实测**：源码核对 `WorkspaceRegistry.list()` 返回带 `.path` 的 Workspace，本模块兼容对象/Proxy；但未对运行中服务进行 live probe。若没有 `native.projectRoot` 或 registry 不可用，列表为空并给出配置/工作区提示。
4. **真实 Python 环境差异**：本机 `python` 可执行且自测通过；若远端/受限环境或其它 OS 的 `native.python` 名不同，会显示 Python 不可用诊断。不要传入密钥类环境变量。
5. **风格与 UX 审查**：fake React 测试不包含浏览器排版、实际键盘焦点顺序、样式 token 的亮暗主题效果；接入后请按 `references` 的视觉验证流程在真实页面复核。
6. **i18n**：界面固定中文，未注册 `ctx.locale` 字典；对英文宿主仍显示中文。
