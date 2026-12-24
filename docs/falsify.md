# 门禁证伪矩阵（tools/falsify.py）

一句话：**全绿只能证明判据没报错，证伪矩阵证明判据会报错。** 做法是只改生产代码注入一个
mutant，要求对应用例当场变红；跑不红的目标 = "看着在查、其实查不出"的可疑门禁。

## 1. verdict 语义

| verdict | 含义 | 怎么产生 |
|---|---|---|
| KILLED | 目标用例自己报了 FAIL，哨兵仍 PASS | 唯一"通过"的结论 |
| SURVIVED | 注入后目标用例仍 PASS（未红） | 判据没守住 → 假门禁，或 mutant 写错 |
| DIRTY | 变异本身不合法：补丁后语法错、改了 selfcheck.py / ci_check.py、哨兵被弄红、主组偷写 expect | 不算 killed，不算通过 |
| ERROR | mutant 结构/环境问题：缺字段、find 命中数 != 1、找不到文件、无法推断 probe、超时/并发异常 | 矩阵未完成，必须修 |
| EQUIVALENT | 作者声明"语义等价"并写 reason | **仍照常注入、编译并跑哨兵与目标探针**，坏补丁记 DIRTY；全绿才记 EQUIVALENT，不证明判据会红 |
| MISMATCH | 对抗组用 expect 声明了预期，实际 verdict 与预期不符 | 记录真实结果；--strict 视为失败 |

判定"目标是否真红"当前要求：进程退出码非 0 + 输出里**行首** `FAIL <用例编号>` + 汇总行
`FAIL >= 1`。只抓子串或只看 exit code 会把"import 崩了 / 用例 SKIP"错记成 killed。
`probe.kind="script"` 用于 CI 之外必须真实接线的门禁（如 G17 平台门禁）：`argv[0]` 写 `@python` 时解析为当前解释器，`tools/`、`skills/` 开头的相对路径锚定变异副本根；注入前先对原文件跑基线必须 rc=0（否则 DIRTY），注入后要求 rc!=0 且输出含 `fail_must` 子串才算 KILLED（探针自身崩溃不算）。

## 2. 跑法

```bash
python tools/falsify.py --enumerate                # 从代码枚举目标，写 targets.json
python tools/falsify.py --run                      # 跑全部 mutant（默认 4 并发）
python tools/falsify.py --run --group alpha --jobs 4
python tools/falsify.py --run --only m-g5-tp-headroom   # 逗号分隔 id / target
python tools/falsify.py --run --group review --jobs 2   # 对抗组（见 §5）
python tools/falsify.py --run --group lead,gamma --jobs 4 --env-skip --scope repo --strict  # CI repo job
python tools/falsify.py --run --group alpha,beta,gamma,delta --jobs 4 --env-skip --scope skill --strict  # CI skill job
python tools/falsify.py --self-test                # 工具自身的 24 条自证（必须全绿）
```

注意：文件头 docstring 里写的 `--report` 并未实现（argparse 无此参数，跑了会报
unrecognized arguments）；结果只能读 `work/falsify-report.json`。每次 --run 会先
`enumerate_targets()` 重写 `tools/mutants/targets.json`（即使没给 --enumerate）。

## 3. 统计口径（别把 UNCOVERED 当"漏网"）

- targets：从代码枚举的目标数（当前 178 = selfcheck 144 + ci 18 + ledger 16）；新增 selfcheck 用例必须同时补 mutant（或 benched）并登记进责任矩阵，否则完整矩阵会报 UNCOVERED
- `--scope <job>`：责任范围来自 `tools/mutants/scope.json` 的显式矩阵（repo 47 / skill 131，不重不漏覆盖 178），不再由本次选中的 mutant 反推；运行前校验并集=全集、无未知目标/组，配置损坏直接 exit 2。`--scope` 不带值或 `all` 是全部 job 的并集；不带 `--scope` 是本地全量严格结算。
- `--only`：不带 `--scope` 时是局部探测（范围=所选 mutant 声明的 targets，报告 `partial=true`、`scope="only"`，打印“不等于全矩阵通过”）；与显式 `--scope JOB` 同用时按完整责任范围结算，未选目标如实记 UNCOVERED 并 exit 1。
- 三分：injected（至少被一个 mutant 声明覆盖）/ survived（注入过但 SURVIVED/DIRTY/ERROR）/
  uncovered（从没注入 → 矩阵未完成）
- killed_targets：被 KILLED mutant 声明覆盖的目标数（控制台的"已证伪"）
- benched：显式承认证不了的目标（单列，不算通过）
- 注意控制台"幸存目标（= 假门禁）"列表当前 = 未被 KILLED/EQUIVALENT/benched 的全部目标，
  把 UNCOVERED 也列进去了；请以 survived_targets / uncovered_targets 两个字段为准。
- targets_covered 公式 = scope 内 targets - len(survivors) - scope 内 benched；benched 只统计 `scope.json` 责任范围内的目标（scope 外不扣），报告另带 `targets_universe` / `targets_out_of_scope` / `benched_total`。

## 4. benched != pass

- `tools/mutants/benched.json` 里的目标 = 作者声明"无法离线证伪"，必须写 reason + 证据行号。
- 报告单列、不计入 `survivors`（所以不触发 `--strict` 失败）；它不表示通过，也不表示该判据正确，只表示"本矩阵到此为止"。

## 5. 对抗组与 expect

- `expect` 只对 group=review / selftest 开放；主组写 expect 直接 DIRTY（防止给假门禁开逃生门）。
- 取值 KILLED / SURVIVED / DIRTY / ERROR；实际不符 → MISMATCH，--strict 失败。
- 现有三例：伪造输出（想骗成 killed）、只改注释（语义等价，应 SURVIVED）、改判据本体
  （file 指向 selfcheck.py，必须 DIRTY）。伪造输出那条例外：它会在 import 期先打印一行
  伪造汇总行再走目标用例**正常的 SKIP 分支**，实测仍被判 KILLED —— 这条 MISMATCH 正是
  矩阵该暴露的自身漏洞，不是 mutant 写错。

## 6. 已知局限（吃过的亏，按风险排）

> 复核（2026-12-08）之后，下列 1~6 已修、7~12 仍存。修复都落在 `tools/falsify.py`。

1. ~~**stdout 文本判据可伪造**~~ **已修**：`_summary_counts` 改取**最后一条**汇总行
   （真汇总永远在进程末尾），缺汇总行一律按未杀死（回退 `(0,0)`）。证据：rv-a 现在按
   `expect: SURVIVED` 结算，不再被"先伪造一行再正常跑完"骗成 KILLED。
2. ~~**plural targets 覆盖虚高**~~ **已修**：KILLED 只把被 probe 的那个 sc 目标计入；
   `ledger:` / `ci:` 目标本来就只能间接观测，按 mutant 声明的 targets 计（否则 13 个 ledger
   目标永远是"幸存"，那是统计 bug 不是假门禁）。
3. ~~**equivalent 未校验**~~ **已修**：equivalent 现在也要过 file/find 完整性 +
   `equivalent_reason` 必填，否则记 DIRTY。
4. ~~**PROTECTED 是死代码**~~ **已修**：改按仓库相对路径判（`PROTECTED_REL`），
   `file` 指向 `selfcheck.py`/`ci_check.py` 直接 DIRTY；另有补丁前后 sha256 兜底。
5. ~~**MISMATCH 控制台不可见**~~ **已修**：counts 与"未杀死"列表都含 MISMATCH。
6. ~~**报告会互相覆盖 / 非原子写**~~ **已修**：报告原子写（tmp+rename），单组运行额外落
   `work/falsify-report-<group>.json`。
7. **只能证"判据会不会失败"**：不证明阈值/公式对不对，也证明不了判据覆盖了全部缺陷。判据本身
   写错（阈值放宽、断言写反）时，mutant 杀不掉或杀错了都看不出来。
8. **ledger 只能间接观测**：`ledger:G*` 不是可执行用例，必须显式写 probe 指向一条能走到该账本
   行的 selfcheck 用例；账本行本身有没有被断言、断言够不够，矩阵管不到。
9. **等价 mutant 上限 10% 是评审约定**：README 有规定，工具只校验"必须写理由"，不强制比例。
10. **环境性 SKIP → ENV_SKIP**：ffmpeg/node/Pillow 缺失、或跨机字体指纹不同让金帧基线不可比时，
    目标用例整体 SKIP。矩阵把这类记 **ENV_SKIP**（基线就 SKIP，或**注入后仍 SKIP**）：
    单列，不算 KILLED，也不算 SURVIVED —— SKIP != 通过，更不该被当成"判据不可证伪"。
    CI 用 `--env-skip` 放行（各 job 装的依赖不同，这是事实而非偷懒）；本地不带该开关时
    仍算缺口，防止拿环境当挡箭牌。这条是 3.9.3 首次推送实测出来的：Linux 字体指纹不同，
    `sc:51`/`sc:76` 的金帧比对整体走 SKIP，旧判定误报 SURVIVED。
11. **副本按线程复用**：同一线程跑多条 mutant 共用一份 .tmpcheck 副本，只有被 mutate 的文件会
    还原；新增文件不会自动清理。
12. **`probe.kind=script` 只看退出码**：主流程已不用这种 probe，但代码保留着，误用会虚报。

## 7. 下一步（按收益）

1. **结构化判据**替代 stdout 文本：selfcheck 增加 `--json-out <path>`（每条用例 status/name/detail），
   falsify 只读 JSON 判 FAIL。这是把"输出文本可伪造"从根上堵死，比现在的"取最后一条汇总行"稳。
2. **benched 六项需要判据侧修**（不是矩阵能修的）：
   - `sc:9` / `sc:47` / `sc:86`：用例纯内联复刻，不经过生产代码 —— 改成"调用生产函数 + 断言"才有可证伪性；
   - `ledger:G4` / `ledger:G6`：判据写成条件表达式，falsify 的正则抓不到；改成正则能识别的
     `lg.ok("G4", …)` 形式，或补一条直接断言该 verdict 的用例；
   - `ci:17`：实测删掉结构块里唯一一行后 `t_surface_complete` 仍 PASS —— 判据自身缺口，先修检查。
3. `probe.kind=script` 删除或限定到 review/selftest；主组/ledger 只允许 case/ci。
4. 等价 mutant 的比例上限进 `--strict`（当前只校验理由必填）。
5. 每个 mutant 重建副本（或跑完清理新增文件），避免线程内副作用串味。

（证据汇总见 work/falsify-report.json；本页解释矩阵语义，不替代矩阵结果本身。）
