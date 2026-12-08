# mutant 契约（门禁证伪）

每个 \`*.json\` 是一个分组，形状：

\`\`\`json
{
  "group": "audio",
  "mutants": [
    {
      "id": "m-g5-tp-headroom",
      "group": "audio",
      "targets": ["sc:3", "ledger:G3"],
      "file": "skills/video-studio/scripts/filmkit.py",
      "find": "必须与文件里恰好一处完全相同（含缩进）",
      "replace": "改坏后的文本",
      "why": "一句话：这个改动会让哪条判据失去意义",
      "equivalent": false,
      "probe": {"kind": "case", "value": "3"}
    }
  ]
}
\`\`\`

硬规则（\`tools/falsify.py\` 会强制）：

1. \`find\` 在目标文件里必须**恰好出现 1 次**，否则记 ERROR。
2. \`file\` 不许是 \`selfcheck.py\` / \`ci_check.py\`（改测试 = 自证通过，直接 DIRTY）。
3. 补丁后文件必须能编译；语法错记 DIRTY，不算 killed。
4. 目标用例必须自己报 FAIL（不是"随便什么原因让进程退出非 0"）；同时哨兵用例 \`--case 1\`
   必须仍然 PASS，否则记 DIRTY（说明你把 import 环境弄炸了）。
5. 每条检查至少要有一个 mutant。做不到写 \`benched.json\`：

\`\`\`json
{"benched": [{"target": "sc:140", "reason": "为什么不能离线注入", "evidence": "文件:行号"}]}
\`\`\`

6. \`equivalent: true\` 必须写 \`equivalent_reason\`，且总量不得超过 mutant 总数 10%。
7. \`targets\` 用 \`tools/mutants/targets.json\` 里的 id（\`sc:3\` / \`ci:5\` / \`ledger:G5\`）。
   ledger 目标必须显式写 \`probe\`（用哪条 selfcheck 用例去观察它）。
8. 不许放宽判据、删检查、把 fail 改成 skipped 来"杀掉" mutant —— 那是作弊，评审会看 diff。

跑法：

\`\`\`bash
python tools/falsify.py --enumerate
python tools/falsify.py --run --group audio --jobs 4
python tools/falsify.py --run --only m-g5-tp-headroom
python tools/falsify.py --self-test
\`\`\`
