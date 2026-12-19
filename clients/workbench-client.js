/**
 * Minimal DSH Web Client bundle for the read-only video review workbench.
 *
 * Registration format follows the installed 0.3.0-rc.4 decoration template:
 * window.__ModuleLoader__.load({ id: packageName, factory(require) { ... } }).
 * React is taken from the host module table; no Harness client package is
 * imported. The bundle registers a lazy factory with no top-level side
 * effects; apply(ctx) owns both slot registrations via ctx.slots.inject.
 */
window.__ModuleLoader__.load({
  id: "@dsh-gis/dsh-video-studio-skill",
  factory(require) {
    const React = require("react");
    const h = React.createElement;
    const PANEL_ID = "video-review-workbench";
    const API = {
      projects: "/api/video-studio/workbench/projects",
      overview: "/api/video-studio/workbench/overview",
      asset: "/api/video-studio/workbench/asset",
    };

    function errorMessage(error) {
      if (error && error.name === "AbortError") return "";
      return error && error.message ? String(error.message) : "审片工作台请求失败";
    }

    async function getJson(url, signal) {
      const response = await fetch(url, { signal, credentials: "same-origin", headers: { accept: "application/json" } });
      let data = null;
      try { data = await response.json(); } catch { /* fall through to HTTP status */ }
      if (response.status === 401) throw new Error("登录已失效，请重新登录 DSH 后重试。");
      if (!response.ok || !data || data.ok === false) throw new Error((data && data.message) || ("请求失败（HTTP " + String(response.status) + "）"));
      return data;
    }

    const STATE_TONE = { passed: "pass", blocked: "fail", stale: "warn", pending: "warn" };
    const SEVERITY_LABEL = { CRITICAL: "严重", MAJOR: "主要", MINOR: "次要" };
    const ORIGIN_LABEL = { ledger: "问题台账", receipt: "评审回执", score: "复算阻断", evidence: "证据信号" };
    const LEVEL_LABEL = { error: "错误", warning: "警告", skipped: "跳过" };
    const GATE_TONE = { pass: "pass", fail: "fail", skipped: "warn" };
    const SIGNOFF_LABEL = { pass: "已签", skipped: "未签", stale: "失效", fail: "否决" };

    function Badge(props) {
      return h("span", { className: "vswb-badge " + (props.tone ? "vswb-" + props.tone : "vswb-muted"), title: props.title || undefined }, props.children);
    }

    function Card(props) {
      return h("div", { className: "vswb-card" },
        h("div", { className: "vswb-card-label" }, props.label),
        h("div", { className: "vswb-card-value" }, props.value),
        props.hint ? h("div", { className: "vswb-card-hint" }, props.hint) : null);
    }

    function Panel(props) {
      return h("section", { className: "vswb-panel" + (props.className ? " " + props.className : ""), "aria-label": props.title || undefined },
        props.title ? h("div", { className: "vswb-panel-head" }, h("h2", { className: "vswb-h2" }, props.title), props.aside || null) : null,
        props.children);
    }

    function ImageViewer(props) {
      const issue = props.issue;
      const images = issue && Array.isArray(issue.evidenceImages) ? issue.evidenceImages : [];
      const active = images[props.imageIndex] || images[0] || null;
      if (!issue) {
        return h("div", { className: "vswb-pad" }, h("div", { className: "vswb-empty" }, "在左侧选择一条问题，即可查看对应证据帧或联系表。"));
      }
      const tabs = images.length > 0
        ? h("div", { className: "vswb-image-tabs", role: "tablist", "aria-label": "问题关联图片" },
            images.map((img, index) => h("button", {
              key: img.path, type: "button", role: "tab", "aria-selected": index === props.imageIndex,
              className: "vswb-tab" + (index === props.imageIndex ? " vswb-tab-active" : ""),
              title: img.path, onClick: () => props.onPickImage(index),
            }, img.label + (img.fallback ? " · 回退" : ""))))
        : null;
      const image = active
        ? props.imageError
          ? h("div", { className: "vswb-empty" }, "证据图片无法加载或已被移除，请刷新或重新生成评审包。")
          : h("img", { className: "vswb-image", src: active.url, alt: "问题 " + issue.id + " 的证据图片：" + active.label, loading: "lazy", onError: () => props.onImageError() })
        : h("div", { className: "vswb-empty" }, "该问题未关联到图片证据；请查看下方证据信号，或重新生成评审包。");
      const meta = active
        ? h("div", { className: "vswb-image-meta" },
            h("span", null, active.label, " · ", h("code", null, active.path)),
            h("a", { href: active.url, target: "_blank", rel: "noopener noreferrer", className: "vswb-link" }, "新窗口查看原图"))
        : null;
      return h("div", { className: "vswb-pad" },
        h("div", { className: "vswb-issue-head" },
          h("div", { className: "vswb-issue-id" }, issue.id),
          issue.blocking ? h(Badge, { tone: "fail" }, "阻断") : null,
          h(Badge, { tone: issue.severity === "CRITICAL" || issue.severity === "MAJOR" ? "warn" : "muted" }, (SEVERITY_LABEL[issue.severity] || issue.severity || "未分级") + (issue.status ? " · " + issue.status : "")),
          issue.origin ? h("span", { className: "vswb-muted vswb-small" }, "来源：" + (ORIGIN_LABEL[issue.origin] || issue.origin)) : null,
          issue.ownerStage ? h("span", { className: "vswb-muted vswb-small" }, "责任阶段：" + issue.ownerStage) : null),
        issue.evidence ? h("p", { className: "vswb-text" }, issue.evidence) : h("p", { className: "vswb-muted" }, "该问题未附文字证据说明。"),
        tabs,
        h("div", { className: "vswb-image-box" }, image),
        meta);
    }

    function IssueList(props) {
      return h("div", { className: "vswb-issues", role: "group", "aria-label": "审片问题清单" },
        props.issues.map((issue) => h("button", {
          key: issue.id, type: "button", "aria-pressed": props.selectedId === issue.id,
          className: "vswb-issue" + (props.selectedId === issue.id ? " vswb-issue-active" : ""),
          onClick: () => props.onSelect(issue.id),
        },
          h("div", { className: "vswb-issue-line" },
            h("span", { className: "vswb-issue-id" }, issue.id),
            issue.blocking ? h(Badge, { tone: "fail" }, "阻断") : null,
            h(Badge, { tone: issue.severity === "CRITICAL" || issue.severity === "MAJOR" ? "warn" : "muted" }, (SEVERITY_LABEL[issue.severity] || issue.severity || "未分级"))),
          h("div", { className: "vswb-issue-msg" }, issue.evidence || "（无文字说明）"),
          h("div", { className: "vswb-issue-meta" }, (issue.status || "OPEN") + " · " + (ORIGIN_LABEL[issue.origin] || issue.origin || "未注明") + (issue.evidenceImages && issue.evidenceImages.length > 0 ? " · 图片 " + issue.evidenceImages.length : "")))));
    }

    function StagesBlock(props) {
      const stages = Array.isArray(props.stages) ? props.stages : [];
      return h("div", { className: "vswb-pad" },
        stages.length === 0
          ? h("div", { className: "vswb-muted" }, "尚无阶段记录（work/manifest.json 缺失或为空）。")
          : h("div", { className: "vswb-chips" }, stages.map((stage) => h("span", { key: stage.id, className: "vswb-chip", title: stage.outputs && stage.outputs.length ? "产物：" + stage.outputs.join("、") : undefined }, h("strong", null, stage.id), stage.atText ? " · " + stage.atText : ""))),
        h("p", { className: "vswb-footnote" }, "这里只展示已记录的阶段，不另行断言其新鲜度。"));
    }

    function GatesBlock(props) {
      const overview = props.overview;
      const gates = overview.gates || {};
      const items = Array.isArray(gates.items) ? gates.items : [];
      const signoff = Array.isArray(overview.signoff) ? overview.signoff : [];
      return h("div", { className: "vswb-pad" },
        gates.match === false ? h("div", { className: "vswb-alert vswb-alert-warn" }, "门禁账本与证据快照的内容指纹不一致，材料可能来自不同版本。") : null,
        h("div", { className: "vswb-chips" },
          signoff.map((item) => h("span", { key: item.id, className: "vswb-chip", title: item.detail }, item.id + "：" + (SIGNOFF_LABEL[item.status] || item.status)))),
        h("div", { className: "vswb-list" },
          items.slice(0, 30).map((gate) => h("div", { key: gate.id, className: "vswb-row" },
            h(Badge, { tone: GATE_TONE[gate.status] || "muted" }, gate.status),
            h("span", { className: "vswb-row-title" }, gate.id + " · " + (gate.title || "")),
            gate.detail ? h("span", { className: "vswb-row-detail" }, gate.detail) : null))),
        items.length === 0 ? h("div", { className: "vswb-muted vswb-small" }, "没有可显示的门禁项。") : null);
    }

    function EvidenceSignals(props) {
      const rows = props.evidence && Array.isArray(props.evidence.evidence) ? props.evidence.evidence : [];
      if (rows.length === 0) {
        return h("div", { className: "vswb-muted vswb-pad-plain" }, "证据包没有错误或警告条目，或尚未生成 EVIDENCE.json。");
      }
      return h("div", { className: "vswb-list" },
        rows.slice(0, 80).map((row) => h("div", { key: row.id, className: "vswb-evidence-row" },
          h(Badge, { tone: row.level === "error" ? "fail" : row.level === "warning" ? "warn" : "muted" }, LEVEL_LABEL[row.level] || row.level),
          h("span", { className: "vswb-evidence-code" }, row.code || row.source),
          h("span", { className: "vswb-evidence-msg" }, row.message),
          h("span", { className: "vswb-muted vswb-small" }, row.scene ? "场景 " + row.scene : "全局", row.timecode ? " · " + row.timecode : ""))));
    }

    function SummaryCards(props) {
      const overview = props.overview;
      const summary = props.summary;
      return h("div", { className: "vswb-cards" },
        h(Card, { label: "总体判定", value: h(Badge, { tone: STATE_TONE[summary.verdict] || "muted" }, summary.verdictLabel), hint: "审片通过不等于交付签核" }),
        h(Card, { label: "评审回执", value: summary.reviewStateLabel, hint: (summary.reviewRound != null ? "第 " + summary.reviewRound + " 轮 · " : "") + (summary.reviewWeightedScore != null ? "加权 " + summary.reviewWeightedScore : "尚无加权分") }),
        h(Card, { label: "阻断项", value: String(summary.openBlocking), hint: "共 " + summary.issueCount + " 条问题 / 证据信号" }),
        h(Card, { label: "机器门禁", value: summary.gateCounts.fail > 0 ? (summary.gateCounts.fail + " 项失败") : (summary.gateCounts.pass + " 项通过"), hint: "跳过 " + summary.gateCounts.skipped + " · 来源 " + ((overview.gates && overview.gates.source) || "none") }),
        h(Card, { label: "证据快照", value: summary.evidenceState + (summary.evidenceStale ? "（已过期）" : ""), hint: "验收帧 " + ((overview.evidence && overview.evidence.visual && overview.evidence.visual.foundFrames) ?? 0) + "/" + ((overview.evidence && overview.evidence.visual && overview.evidence.visual.expectedFrames) ?? 0) + " · 错误 " + summary.evidenceErrors + " / 警告 " + summary.evidenceWarnings }),
        h(Card, { label: "人工签核", value: summary.signoffPassed + " / " + summary.signoffTotal, hint: "阶段记录 " + summary.stageRecorded + " / " + summary.stageTotal }));
    }

    function ReviewWorkbench(props) {
      const projectsState = React.useState([]); const projects = projectsState[0]; const setProjects = projectsState[1];
      const selectedState = React.useState(""); const selectedId = selectedState[0]; const setSelectedId = selectedState[1];
      const [projectsLoading, setProjectsLoading] = React.useState(true);
      const [projectsError, setProjectsError] = React.useState("");
      const [diagnostics, setDiagnostics] = React.useState([]);
      const [overview, setOverview] = React.useState(null);
      const [overviewLoading, setOverviewLoading] = React.useState(false);
      const [overviewError, setOverviewError] = React.useState("");
      const [selectedIssueId, setSelectedIssueId] = React.useState("");
      const [imageIndex, setImageIndex] = React.useState(0);
      const [imageError, setImageError] = React.useState(false);
      const [refreshKey, setRefreshKey] = React.useState(0);

      React.useEffect(() => {
        const controller = new AbortController();
        let active = true;
        setProjectsLoading(true);
        getJson(API.projects, controller.signal).then((data) => {
          if (!active) return;
          const list = Array.isArray(data.projects) ? data.projects : [];
          setProjects(list);
          setDiagnostics(Array.isArray(data.diagnostics) ? data.diagnostics : []);
          setProjectsError("");
          setProjectsLoading(false);
          setSelectedId((prev) => (prev && list.some((p) => p.id === prev)) ? prev : (data.defaultId || (list[0] && list[0].id) || ""));
        }).catch((error) => {
          if (!active) return;
          setProjectsError(errorMessage(error) || "工程列表加载失败");
          setProjectsLoading(false);
        });
        return () => { active = false; controller.abort(); };
      }, [refreshKey]);

      React.useEffect(() => {
        if (!selectedId) { setOverview(null); setOverviewLoading(false); setOverviewError(""); setSelectedIssueId(""); return undefined; }
        const controller = new AbortController();
        let active = true;
        setOverviewLoading(true); setOverviewError(""); setSelectedIssueId(""); setImageIndex(0); setImageError(false);
        getJson(API.overview + "?id=" + encodeURIComponent(selectedId), controller.signal).then((data) => {
          if (!active) return;
          setOverview(data);
          const rows = Array.isArray(data.issues) ? data.issues : [];
          const first = rows.find((row) => row.blocking) || rows[0] || null;
          setSelectedIssueId(first ? first.id : "");
          setOverviewLoading(false);
        }).catch((error) => {
          if (!active) return;
          setOverview(null);
          setOverviewError(errorMessage(error) || "审片概览加载失败");
          setOverviewLoading(false);
        });
        return () => { active = false; controller.abort(); };
      }, [selectedId, refreshKey]);

      React.useEffect(() => { setImageError(false); }, [selectedIssueId, imageIndex]);

      const issues = overview && Array.isArray(overview.issues) ? overview.issues : [];
      const selectedIssue = issues.find((row) => row.id === selectedIssueId) || issues[0] || null;
      const summary = overview && overview.summary ? overview.summary : null;
      const busy = projectsLoading || overviewLoading;
      const refresh = () => setRefreshKey((n) => n + 1);

      const header = h("header", { className: "vswb-head" },
        h("div", null,
          h("div", { className: "vswb-eyebrow" }, "VIDEO STUDIO · REVIEW"),
          h("h1", { className: "vswb-h1" }, "审片工作台"),
          h("p", { className: "vswb-sub" }, "只读查看当前视频工程的评审状态、阻断问题和证据帧。")),
        h("div", { className: "vswb-toolbar" },
          projects.length > 1 ? h("label", { className: "vswb-select-wrap" },
            h("span", { className: "vswb-sr" }, "选择视频工程"),
            h("select", { className: "vswb-control", value: selectedId, "aria-label": "选择视频工程", onChange: (event) => setSelectedId(event.target.value), disabled: busy },
              projects.map((project) => h("option", { key: project.id, value: project.id }, project.title + (project.configured ? " · 已配置工程" : ""))))) : null,
          h("button", { type: "button", className: "vswb-control vswb-primary", onClick: refresh, disabled: busy, "aria-busy": busy ? "true" : "false" }, busy ? "读取中…" : "刷新"),
          props.onReturnConversation ? h("button", { type: "button", className: "vswb-control", onClick: props.onReturnConversation }, "返回对话") : null));

      let body;
      if (projectsError) {
        body = h("div", { className: "vswb-alert vswb-alert-fail", role: "alert" }, "工程列表读取失败：" + projectsError);
      } else if (!projectsLoading && projects.length === 0) {
        body = h("div", { className: "vswb-empty vswb-empty-page" },
          h("strong", null, "还没有发现可查看的视频工程"),
          h("p", null, "在插件配置 native.projectRoot 指向视频工程目录，或在 DSH 工作区中打开包含 film.json / work/review/EVIDENCE.json 等评审产物的工程后刷新。"),
          h("p", { className: "vswb-muted" }, "也可先按审片闭环生成 work/review 下的评审包与证据包；工作台不创建、不修改任何项目文件。"));
      } else if (overviewError) {
        body = h("div", { className: "vswb-alert vswb-alert-fail", role: "alert" }, "审片概览读取失败：" + overviewError + " ", h("button", { type: "button", className: "vswb-link-button", onClick: refresh }, "重试"));
      } else if (busy) {
        body = h("div", { className: "vswb-empty vswb-empty-page", "aria-live": "polite" }, "正在读取审片状态与证据…");
      } else if (!overview || !summary) {
        body = h("div", { className: "vswb-empty vswb-empty-page" }, "请选择一个视频工程。");
      } else {
        const diag = diagnostics.concat(Array.isArray(overview.diagnostics) ? overview.diagnostics : []);
        const diagBox = diag.length > 0
          ? h("details", { className: "vswb-diag" },
              h("summary", null, "诊断与降级信息（" + diag.length + "）"),
              h("ul", null, diag.map((d, i) => h("li", { key: i }, h("code", null, d.code || "info"), " ", d.message || ""))))
          : null;
        const reviewNote = overview.review && overview.review.message ? h("div", { className: "vswb-note", role: "status" }, overview.review.message) : null;
        const staleNote = overview.evidence && overview.evidence.stale ? h("div", { className: "vswb-alert vswb-alert-warn" }, "证据快照已过期，以下仅供对照旧快照：" + (overview.evidence.message || "源文件或验收帧已变化")) : null;
        const issuesPanel = h(Panel, { title: "问题清单（" + issues.length + "）", className: "vswb-issues-panel" },
          issues.length === 0
            ? h("div", { className: "vswb-pad vswb-muted" }, "当前没有登记的问题或证据信号。")
            : h(IssueList, { issues, selectedId: selectedIssue ? selectedIssue.id : "", onSelect: (id) => { setSelectedIssueId(id); setImageIndex(0); } }));
        const viewerPanel = h(Panel, { title: "证据查看器" },
          h(ImageViewer, { issue: selectedIssue, imageIndex, imageError, onPickImage: (index) => setImageIndex(index), onImageError: () => setImageError(true) }));
        const middle = h("div", { className: "vswb-grid" }, issuesPanel, viewerPanel);
        const bottom = h("div", { className: "vswb-grid vswb-grid-bottom" },
          h(Panel, { title: "阶段记录" }, h(StagesBlock, { stages: overview.stages })),
          h(Panel, { title: "机器门禁与人工签核" }, h(GatesBlock, { overview })));
        const evidenceBlock = h("section", { className: "vswb-section", "aria-label": "证据信号" },
          h("h2", { className: "vswb-h2" }, "证据信号（EVIDENCE.json）"),
          h(EvidenceSignals, { evidence: overview.evidence }));
        const footer = h("footer", { className: "vswb-footer" }, "只读视图 · 不修改工程、不调用外部模型 API · 数据来自 reviewloop.py status、evidencepack.py query 与 work 状态文件。");
        body = h(React.Fragment, null,
          h(SummaryCards, { overview, summary }), reviewNote, staleNote, diagBox, middle, bottom, evidenceBlock, footer);
      }

      return h(React.Fragment, null, h("style", { dangerouslySetInnerHTML: { __html: CSS } }), h("div", { className: "vswb-page" }, h("div", { className: "vswb-inner" }, header, body)));
    }

    function WorkbenchIcon(props) {
      const size = props && typeof props.size === "number" ? props.size : 18;
      return h("svg", { width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": "true" },
        h("rect", { x: 3, y: 5, width: 18, height: 15, rx: 2.5 }),
        h("path", { d: "M3 9.5h18" }),
        h("path", { d: "m10 12.5 4.5 2.5-4.5 2.6z", fill: "currentColor", stroke: "none" }));
    }
        const CSS = `
.vswb-page{height:100%;overflow:auto;background:var(--dsw-alias-bg-base);color:var(--dsw-alias-label-primary);font-family:var(--dsh-font-family-text-default),var(--dsw-font-family,sans-serif);font-size:14px;line-height:1.5;box-sizing:border-box}
.vswb-page *{box-sizing:border-box}
.vswb-inner{max-width:1280px;margin:0 auto;padding:24px 28px 44px}
.vswb-head{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap;margin-bottom:18px}
.vswb-eyebrow{font-size:11px;letter-spacing:.09em;color:var(--dsw-alias-label-tertiary);font-weight:600;margin-bottom:4px}
.vswb-h1{font-size:22px;line-height:1.3;margin:0 0 4px;font-weight:650}
.vswb-sub{margin:0;color:var(--dsw-alias-label-secondary);font-size:13px}
.vswb-toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.vswb-control{appearance:auto;border:1px solid var(--dsw-alias-border-l2);background:var(--dsw-alias-bg-layer-2);color:var(--dsw-alias-label-primary);border-radius:8px;padding:6px 12px;font:inherit;font-size:13px;line-height:1.4;cursor:pointer;min-height:32px}
.vswb-control:hover:not(:disabled){background:var(--dsw-alias-interactive-bg-hover)}
.vswb-control:disabled{opacity:.55;cursor:default}
.vswb-primary{background:var(--dsw-alias-brand-primary);border-color:var(--dsw-alias-brand-primary);color:var(--dsw-alias-label-primary-foreground);font-weight:600}
.vswb-primary:hover:not(:disabled){background:var(--dsw-alias-brand-primary);opacity:.9}
.vswb-control:focus-visible,.vswb-issue:focus-visible,.vswb-tab:focus-visible,.vswb-link:focus-visible,.vswb-link-button:focus-visible{outline:2px solid var(--dsw-alias-brand-primary);outline-offset:2px}
.vswb-link{color:var(--dsw-alias-brand-primary);text-decoration:none;font-size:12px;white-space:nowrap}
.vswb-link:hover{text-decoration:underline}
.vswb-link-button{appearance:none;border:0;background:transparent;color:var(--dsw-alias-brand-primary);padding:0;font:inherit;cursor:pointer;text-decoration:underline}
.vswb-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin-bottom:14px}
.vswb-card{background:var(--dsw-alias-bg-layer-1);border:1px solid var(--dsw-alias-border-l1);border-radius:12px;padding:13px 15px;min-width:0}
.vswb-card-label{font-size:12px;color:var(--dsw-alias-label-secondary);margin-bottom:4px}
.vswb-card-value{font-size:17px;font-weight:650;line-height:1.5;min-height:26px;overflow-wrap:anywhere}
.vswb-card-hint{font-size:12px;color:var(--dsw-alias-label-tertiary);margin-top:2px;overflow-wrap:anywhere}
.vswb-badge{display:inline-flex;align-items:center;border-radius:999px;padding:1px 8px;font-size:12px;line-height:1.6;font-weight:600;border:1px solid currentColor;white-space:nowrap}
.vswb-pass{color:var(--dsw-alias-state-success-primary)}
.vswb-fail{color:var(--dsw-alias-state-error-primary)}
.vswb-warn{color:var(--dsw-alias-state-warn-label,var(--dsw-alias-state-warn-primary))}
.vswb-muted{color:var(--dsw-alias-label-secondary)}
.vswb-small{font-size:12px}
.vswb-note{background:var(--dsw-alias-bg-layer-2);border:1px solid var(--dsw-alias-border-l1);border-radius:10px;padding:9px 12px;margin-bottom:10px;font-size:13px;color:var(--dsw-alias-label-secondary)}
.vswb-alert{border-radius:10px;padding:9px 12px;margin-bottom:10px;font-size:13px}
.vswb-alert-fail{background:var(--dsw-alias-bg-layer-2);border:1px solid var(--dsw-alias-state-error-primary);color:var(--dsw-alias-state-error-primary)}
.vswb-alert-warn{background:var(--dsw-alias-bg-layer-2);border:1px solid var(--dsw-alias-state-warn-primary);color:var(--dsw-alias-state-warn-label,var(--dsw-alias-state-warn-primary))}
.vswb-diag{margin-bottom:12px;color:var(--dsw-alias-label-secondary);font-size:12px}
.vswb-diag summary{cursor:pointer}
.vswb-diag ul{margin:6px 0 0;padding-left:20px}
.vswb-grid{display:grid;grid-template-columns:minmax(280px,370px) minmax(0,1fr);gap:16px;align-items:start;margin-bottom:16px}
.vswb-grid-bottom{grid-template-columns:repeat(2,minmax(0,1fr))}
.vswb-panel{background:var(--dsw-alias-bg-layer-1);border:1px solid var(--dsw-alias-border-l1);border-radius:12px;overflow:hidden;min-width:0}
.vswb-panel-head{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:11px 15px;border-bottom:1px solid var(--dsw-alias-border-l1);background:var(--dsw-alias-bg-layer-2)}
.vswb-h2{font-size:14px;font-weight:650;margin:0;line-height:1.4}
.vswb-pad{padding:14px 15px}
.vswb-pad-plain{padding:12px 15px}
.vswb-issues{max-height:520px;overflow:auto;display:flex;flex-direction:column;gap:2px;padding:8px}
.vswb-issue{appearance:none;display:block;width:100%;text-align:left;border:1px solid transparent;border-radius:8px;background:transparent;color:var(--dsw-alias-label-primary);font:inherit;padding:8px 10px;cursor:pointer}
.vswb-issue:hover{background:var(--dsw-alias-interactive-bg-hover)}
.vswb-issue-active{background:var(--dsw-alias-interactive-bg-hover);border-color:var(--dsw-alias-brand-primary)}
.vswb-issue-line{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:3px}
.vswb-issue-id{font-weight:650;font-size:13px}
.vswb-issue-msg{font-size:13px;line-height:1.45;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;color:var(--dsw-alias-label-secondary)}
.vswb-issue-meta{font-size:11px;color:var(--dsw-alias-label-tertiary);margin-top:3px}
.vswb-issue-head{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px}
.vswb-text{margin:0 0 10px;white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px;color:var(--dsw-alias-label-primary)}
.vswb-image-tabs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px}
.vswb-tab{appearance:none;border:1px solid var(--dsw-alias-border-l2);background:var(--dsw-alias-bg-layer-2);color:var(--dsw-alias-label-secondary);border-radius:6px;padding:3px 9px;font:inherit;font-size:12px;cursor:pointer;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.vswb-tab:hover{background:var(--dsw-alias-interactive-bg-hover)}
.vswb-tab-active{border-color:var(--dsw-alias-brand-primary);color:var(--dsw-alias-label-primary);background:var(--dsw-alias-interactive-bg-hover)}
.vswb-image-box{display:flex;align-items:center;justify-content:center;min-height:160px;max-height:470px;overflow:hidden;padding:8px;background:var(--dsw-alias-bg-layer-2);border:1px solid var(--dsw-alias-border-l1);border-radius:8px}
.vswb-image{display:block;max-width:100%;max-height:452px;object-fit:contain;border-radius:4px}
.vswb-image-meta{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-top:8px;color:var(--dsw-alias-label-secondary);font-size:12px;overflow-wrap:anywhere}
.vswb-image-meta code{font-family:var(--ds-font-family-code,monospace);font-size:11px;color:var(--dsw-alias-label-tertiary)}
.vswb-empty{border:1px dashed var(--dsw-alias-border-l2);border-radius:8px;padding:18px 14px;text-align:center;color:var(--dsw-alias-label-secondary);font-size:13px}
.vswb-empty-page{margin-top:24px;padding:32px 20px}
.vswb-empty-page p{max-width:650px;margin:8px auto 0}
.vswb-chips{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:9px}
.vswb-chip{border:1px solid var(--dsw-alias-border-l1);background:var(--dsw-alias-bg-layer-2);color:var(--dsw-alias-label-secondary);font-size:12px;border-radius:6px;padding:2px 7px;line-height:1.6}
.vswb-chip strong{color:var(--dsw-alias-label-primary);font-weight:600}
.vswb-list{display:flex;flex-direction:column;gap:4px}
.vswb-row{display:flex;gap:7px;align-items:baseline;flex-wrap:wrap;font-size:12px;padding:3px 0;border-bottom:1px solid var(--dsw-alias-border-l1)}
.vswb-row:last-child{border-bottom:0}
.vswb-row-title{font-weight:550;overflow-wrap:anywhere}
.vswb-row-detail{color:var(--dsw-alias-label-secondary);overflow-wrap:anywhere;flex-basis:100%}
.vswb-section{margin-bottom:14px}
.vswb-section .vswb-h2{margin-bottom:8px}
.vswb-evidence-row{display:flex;gap:8px;align-items:baseline;flex-wrap:wrap;background:var(--dsw-alias-bg-layer-1);border:1px solid var(--dsw-alias-border-l1);border-radius:8px;padding:6px 9px;font-size:12px}
.vswb-evidence-code{font-family:var(--ds-font-family-code,monospace);font-weight:600;color:var(--dsw-alias-label-secondary);overflow-wrap:anywhere}
.vswb-evidence-msg{overflow-wrap:anywhere;flex:1 1 260px;min-width:0}
.vswb-footer{border-top:1px solid var(--dsw-alias-border-l1);padding-top:12px;color:var(--dsw-alias-label-tertiary);font-size:12px}
.vswb-footnote{margin:10px 0 0;color:var(--dsw-alias-label-tertiary);font-size:12px}
.vswb-sr{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}
@media (max-width:880px){.vswb-inner{padding:18px 16px 32px}.vswb-grid,.vswb-grid-bottom{grid-template-columns:minmax(0,1fr)}.vswb-issues{max-height:300px}}
@media (prefers-reduced-motion:reduce){.vswb-page *{scroll-behavior:auto}}
`;

    return {
      inject: ["slots"],
      apply(ctx) {
        const layout = ctx && typeof ctx.get === "function" ? ctx.get("layout") : undefined;
        function WorkbenchPanel() {
          return h(ReviewWorkbench, {
            onReturnConversation: layout && typeof layout.selectPanel === "function"
              ? () => { try { layout.selectPanel(null); } catch (error) { if (typeof console !== "undefined") console.warn("[video-studio workbench] 返回对话失败", error); } }
              : null,
          });
        }
        ctx.slots.inject("sidebar.panellist", () => ctx.slots.register({ name: "sidebar.panellist", id: PANEL_ID, order: 35, label: "审片工作台" }, WorkbenchIcon));
        ctx.slots.inject("main", () => ctx.slots.register({ name: "main", key: PANEL_ID }, WorkbenchPanel));
      },
    };
  },
});
