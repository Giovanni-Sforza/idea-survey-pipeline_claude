#!/usr/bin/env bash
# Local regression test for tools/cc_migration_monitor.py.
# Does not call Claude Code and does not require network access.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP_ROOT="${TMPDIR:-/tmp}/claude_migration_monitor_selftest_$$"
trap 'rm -rf "$TMP_ROOT"' EXIT

cd "$REPO_ROOT"

echo "[selftest] fixture validation"
python3 tools/cc_migration_monitor.py fixture \
  --fixture tools/fixtures/kimi-idea-survey-sample >/dev/null

echo "[selftest] wait helper"
mkdir -p "$TMP_ROOT/wait"
printf '{"ok": true}\n' > "$TMP_ROOT/wait/ready.json"
python3 tools/wait_for_outputs.py \
  --label selftest \
  --timeout 1 \
  --interval 0.1 \
  --json "$TMP_ROOT/wait/ready.json" \
  "$TMP_ROOT/wait/ready.json" >/dev/null
python3 tools/wait_for_outputs.py \
  --label selftest-once \
  --once \
  --json "$TMP_ROOT/wait/ready.json" \
  "$TMP_ROOT/wait/ready.json" >/dev/null
if python3 tools/wait_for_outputs.py \
  --label selftest-once-timeout \
  --once \
  --timeout 1 \
  "$TMP_ROOT/wait/ready.json" >/dev/null 2>&1; then
  echo "FAIL: wait helper accepted --once combined with --timeout" >&2
  exit 1
fi
set +e
python3 tools/wait_for_outputs.py \
  --label selftest-timeout \
  --timeout 0.2 \
  --interval 0.1 \
  "$TMP_ROOT/wait/missing.txt" >/dev/null 2>&1
WAIT_TIMEOUT_EXIT=$?
set -e
if [[ "$WAIT_TIMEOUT_EXIT" -eq 0 ]]; then
  echo "FAIL: wait helper accepted a missing file" >&2
  exit 1
fi

echo "[selftest] static validation on synthetic migrated project"
mkdir -p "$TMP_ROOT/project/.claude/agents"
mkdir -p "$TMP_ROOT/project/.claude/skills/shared-references"
git -C "$TMP_ROOT/project" init -q
for skill in idea-landscape idea-novelty idea-feasibility research-proposal; do
  mkdir -p "$TMP_ROOT/project/.claude/skills/$skill"
  cat > "$TMP_ROOT/project/.claude/skills/$skill/SKILL.md" <<EOF
---
name: $skill
description: Synthetic test skill
argument-hint: [topic]
allowed-tools: Agent, Bash(*), Read(*), Write(*), Glob(*), Grep(*)
---

# $skill

Use survey-fanout-protocol.md and paper-card-contract.md.
EOF
done

for agent in paper-analyzer paper-editor; do
  cat > "$TMP_ROOT/project/.claude/agents/$agent.md" <<EOF
---
name: $agent
description: Synthetic test agent
tools: Read, Write, Glob, Grep, Bash
model: inherit
background: true
maxTurns: 80
---

# $agent
EOF
done

for ref in output-language.md citation-discipline.md writing-principles.md survey-fanout-protocol.md paper-card-contract.md; do
  echo "# $ref" > "$TMP_ROOT/project/.claude/skills/shared-references/$ref"
done
cat > "$TMP_ROOT/project/CLAUDE.md" <<'EOF'
# Claude Project Contract

The main agent must orchestrate only. It must not read deep_analysis.md.
It may use paper_card.json for progressive disclosure.
EOF
cat > "$TMP_ROOT/project/README.md" <<'EOF'
# Synthetic Claude Port

Core skills live in `.claude/skills/`.

Run:

```text
/idea-landscape "topic"
/idea-novelty "direction"
/idea-feasibility "direction"
/research-proposal "title"
```
EOF
mkdir -p "$TMP_ROOT/project/tools"
cat > "$TMP_ROOT/project/tools/wait_for_outputs.py" <<'EOF'
#!/usr/bin/env python3
print("synthetic wait helper")
EOF
cat > "$TMP_ROOT/project/tools/run_claude_migration_smoke.sh" <<'EOF'
#!/usr/bin/env bash
if [[ "${1:-}" == "--dry-run" ]]; then
  echo "not calling Claude Code"
  exit 0
fi
CLAUDE_MAX_BUDGET_USD="${CLAUDE_MAX_BUDGET_USD:-3}"
claude -p --max-budget-usd "$CLAUDE_MAX_BUDGET_USD" --disallowedTools="Bash(rm *),Bash(echo *),Bash(printf *),Bash(date *),Bash(python3 tools/wait_for_outputs.py *--once*)" '/idea-landscape "topic"'
EOF
cat > "$TMP_ROOT/project/tools/run_claude_migration_interactive_smoke.sh" <<'EOF'
#!/usr/bin/env bash
# This does not use `claude -p`; it runs normal interactive Claude Code.
STAGE="${1:---stage landscape}"
# Supports --stage landscape, --stage novelty, --stage feasibility, and --stage proposal.
claude --debug-file tmp/debug.jsonl --disallowedTools="ToolSearch,TaskGet,TaskOutput,TaskList,TaskStop,TaskUpdate,TaskCreate,Bash(rm *),Bash(echo *),Bash(printf *),Bash(date *),Bash(python3 tools/wait_for_outputs.py *--once*)" '/idea-landscape "topic"'
EOF
cat > "$TMP_ROOT/project/CLAUDE_CODE_MIGRATION_PLAN.md" <<'EOF'
# Synthetic Migration Plan
EOF

python3 tools/cc_migration_monitor.py static --root "$TMP_ROOT/project" >/dev/null

echo "[selftest] static negative case"
cp -R "$TMP_ROOT/project" "$TMP_ROOT/bad-project"
cat >> "$TMP_ROOT/bad-project/.claude/skills/idea-landscape/SKILL.md" <<'EOF'

Legacy invocation that must fail: /skill:idea-landscape "topic"
EOF
if python3 tools/cc_migration_monitor.py static --root "$TMP_ROOT/bad-project" >/dev/null 2>&1; then
  echo "FAIL: static monitor accepted a migrated skill with legacy /skill: syntax" >&2
  exit 1
fi

echo "[selftest] postrun validation on synthetic output"
mkdir -p "$TMP_ROOT/project/idea-survey/literature-deep/paper_arxiv_1603_03236"
cp tools/fixtures/kimi-idea-survey-sample/paper_cards/paper_arxiv_1603_03236.json \
  "$TMP_ROOT/project/idea-survey/literature-deep/paper_arxiv_1603_03236/paper_card.json"
printf "# Deep analysis\n" > "$TMP_ROOT/project/idea-survey/literature-deep/paper_arxiv_1603_03236/deep_analysis.md"
printf "# Landscape report\n" > "$TMP_ROOT/project/idea-survey/landscape-report.md"
cat > "$TMP_ROOT/project/stream.jsonl" <<'EOF'
{"type":"assistant","message":{"content":[{"type":"tool_use","id":"tool_1","name":"Agent","input":{"subagent_type":"paper-analyzer","description":"Analyze one paper","prompt":"write expected output"}}]}}
{"type":"assistant","message":{"content":[{"type":"text","text":"completed"}]},"subagent_type":"paper-analyzer"}
EOF

python3 tools/cc_migration_monitor.py postrun \
  --survey-dir "$TMP_ROOT/project/idea-survey" \
  --stream-log "$TMP_ROOT/project/stream.jsonl" \
  --expect-paper-analyzer >/dev/null

cat > "$TMP_ROOT/project/heartbeat-transcript.txt" <<'EOF'
{"type":"assistant","message":{"content":[{"type":"tool_use","id":"tool_1","name":"Agent","input":{"subagent_type":"paper-analyzer","description":"Analyze one paper","prompt":"write expected output"}}]}}
2026-07-05T16:50:47.113Z [DEBUG] [API REQUEST] /coding/v1/messages source=agent:custom:paper-analyzer
Bash(echo ".")
Bash(echo "report writer still running")
Bash(echo "pause")
Bash(python3 -m json.tool < missing.json > /dev/null || echo "not ready")
EOF
if python3 tools/cc_migration_monitor.py postrun \
  --survey-dir "$TMP_ROOT/project/idea-survey" \
  --stream-log "$TMP_ROOT/project/heartbeat-transcript.txt" \
  --expect-paper-analyzer >/dev/null 2>&1; then
  echo "FAIL: postrun monitor accepted repeated progress-only Bash heartbeats" >&2
  exit 1
fi

cat > "$TMP_ROOT/project/wait-once-loop-transcript.txt" <<'EOF'
{"type":"assistant","message":{"content":[{"type":"tool_use","id":"tool_1","name":"Agent","input":{"subagent_type":"paper-analyzer","description":"Analyze one paper","prompt":"write expected output"}}]}}
Bash(python3 tools/wait_for_outputs.py --label "search-agent" --once idea-survey/.search_results.json)
MISSING search-agent: idea-survey/.search_results.json
Bash(python3 tools/wait_for_outputs.py --label "search-agent" --once idea-survey/.search_results.json)
MISSING search-agent: idea-survey/.search_results.json
Bash(python3 tools/wait_for_outputs.py --label "search-agent" --once idea-survey/.search_results.json)
MISSING search-agent: idea-survey/.search_results.json
EOF
if python3 tools/cc_migration_monitor.py postrun \
  --survey-dir "$TMP_ROOT/project/idea-survey" \
  --stream-log "$TMP_ROOT/project/wait-once-loop-transcript.txt" \
  --expect-paper-analyzer >/dev/null 2>&1; then
  echo "FAIL: postrun monitor accepted repeated wait_for_outputs.py --once polling" >&2
  exit 1
fi

echo "[selftest] proposal postrun validation on synthetic output"
mkdir -p "$TMP_ROOT/project/proposal/body"
cat > "$TMP_ROOT/project/proposal/main.tex" <<'EOF'
\documentclass{article}
\begin{document}
\input{body/abstract}
\cite{sample2026}
\end{document}
EOF
cat > "$TMP_ROOT/project/proposal/body/abstract.tex" <<'EOF'
Synthetic proposal body \cite{sample2026}.
EOF
cat > "$TMP_ROOT/project/proposal/references.bib" <<'EOF'
@article{sample2026,
  title={Synthetic Paper},
  author={Sample, Alice},
  year={2026}
}
EOF
cat > "$TMP_ROOT/project/proposal/bib_index.json" <<'EOF'
{"sample2026": {"year": 2026, "first_author_surname": "Sample", "title": "Synthetic Paper", "venue": "Synthetic"}}
EOF
cat > "$TMP_ROOT/project/proposal-stream.jsonl" <<'EOF'
{"type":"assistant","message":{"content":[{"type":"tool_use","id":"tool_2","name":"Agent","input":{"subagent_type":"paper-editor","description":"Draft proposal","prompt":"write proposal files"}}]}}
{"type":"assistant","message":{"content":[{"type":"text","text":"completed"}]},"subagent_type":"paper-editor"}
EOF

python3 tools/cc_migration_monitor.py postrun \
  --survey-dir "$TMP_ROOT/project/idea-survey" \
  --stage proposal \
  --proposal-dir "$TMP_ROOT/project/proposal" \
  --stream-log "$TMP_ROOT/project/proposal-stream.jsonl" \
  --expect-paper-editor >/dev/null

echo "[selftest] PASS"
