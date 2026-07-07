#!/usr/bin/env bash
# Launch a minimal non-interactive Claude Code diagnostic run.
#
# This script uses `claude -p`, which is useful for capturing stream-json logs
# and diagnosing interface regressions. It is not the preferred end-to-end
# runner for the real multi-subagent workflow because Claude Code 2.1.x can
# still launch Agent tasks asynchronously under print mode. Use
# tools/run_claude_migration_interactive_smoke.sh for the real E2E smoke.
#
# Run from repository root:
#   bash tools/run_claude_migration_smoke.sh "your test topic"
#   bash tools/run_claude_migration_smoke.sh --dry-run "your test topic"

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"
WORKSPACE_ROOT="$REPO_ROOT"
SURVEY_DIR="$WORKSPACE_ROOT/idea-survey"

DRY_RUN=0
if [[ "${1:-}" == "--dry-run" ]]; then
  DRY_RUN=1
  shift
fi

TOPIC="${1:-Dynamic sparse attention for long-document LLMs}"
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
LOG_DIR="tmp/claude-migration-smoke/$RUN_ID"
STREAM_LOG="$LOG_DIR/stream.jsonl"
DEBUG_LOG="$LOG_DIR/debug.jsonl"
FINDINGS_JSON="$LOG_DIR/findings.json"
MAX_BUDGET_USD="${CLAUDE_MAX_BUDGET_USD:-3}"

PROMPT="/idea-landscape \"$TOPIC\" — deep-analyze-max: 1 — loop: false — tex-only: true — workspace-root: $WORKSPACE_ROOT — survey-dir: $SURVEY_DIR/ — language: zh — smoke-mode: true — smoke-search-max: 3

NON-INTERACTIVE SMOKE CONTRACT:
- You are running under \`claude -p\`. Treat this as a print-mode diagnostic.
- Project root / current workspace: \`$WORKSPACE_ROOT\`.
- Survey directory: \`$SURVEY_DIR\`.
- Do not call ScheduleWakeup. Do not return a progress/waiting message as the final answer.
- If the Agent tool result says \`Async agent launched successfully\` or says the agent is working in the background, do not call ToolSearch, TaskGet, TaskOutput, TaskList, or any background-task polling tool. Instead write \`$SURVEY_DIR/smoke-failure.md\` explaining that \`claude -p\` cannot complete Agent-based workflows in this Claude Code version, then stop.
- If foreground Agent execution is actually available, complete the minimal run before the final answer.
- All subagent prompts must use absolute input/output paths under \`$WORKSPACE_ROOT\`; writing to a parent/sibling \`idea-survey/\` is a smoke failure.
- Do not run progress-only Bash heartbeats while waiting, such as \`echo \".\"\`, \`echo \"still running\"\`, \`printf \".\"\`, \`date\`, or similar keepalive commands. Direct Bash echo/printf/date calls are blocked in smoke mode. Do not run \`wait_for_outputs.py --once\` audits inside the smoke session; the runner audits final outputs after Claude exits.
- Keep the run tiny: arXiv-only search, at most 3 raw results, select exactly 1 paper for deep analysis when possible, and skip loop expansion.
- Success means these files exist before the final answer: \`$SURVEY_DIR/landscape-report.md\`, at least one \`$SURVEY_DIR/literature-deep/paper_*/deep_analysis.md\`, and its sibling \`paper_card.json\`.
- If a required network/source-preparation step fails after one retry, write \`$SURVEY_DIR/smoke-failure.md\` with the failed command and stop."

echo "[smoke] claude version: $(claude --version)"
echo "[smoke] prompt: $PROMPT"
echo "[smoke] logs: $LOG_DIR"
echo "[smoke] max budget USD: $MAX_BUDGET_USD"

if [[ "$DRY_RUN" == "1" ]]; then
  if [[ -e "$SURVEY_DIR" ]]; then
    echo "[smoke] dry run warning: $SURVEY_DIR exists; live smoke would refuse to run"
  fi
  echo "[smoke] dry run: not calling Claude Code"
  python3 tools/cc_migration_monitor.py all
  exit 0
fi

if [[ -e "$SURVEY_DIR" ]]; then
  echo "FAIL: $SURVEY_DIR already exists. Move or archive it before a clean smoke run." >&2
  exit 2
fi

mkdir -p "$LOG_DIR"

set +e
claude -p \
  --verbose \
  --output-format stream-json \
  --include-hook-events \
  --disallowedTools="ScheduleWakeup,ToolSearch,TaskGet,TaskOutput,TaskList,TaskStop,TaskUpdate,TaskCreate,Bash(rm *),Bash(echo *),Bash(printf *),Bash(date *),Bash(python3 tools/wait_for_outputs.py *--once*)" \
  --max-budget-usd "$MAX_BUDGET_USD" \
  --debug-file "$DEBUG_LOG" \
  "$PROMPT" | tee "$STREAM_LOG"
CLAUDE_EXIT=${PIPESTATUS[0]}
set -e

set +e
python3 tools/cc_migration_monitor.py postrun \
  --survey-dir "$SURVEY_DIR" \
  --stage landscape \
  --min-paper-cards 1 \
  --min-deep-analyses 1 \
  --stream-log "$STREAM_LOG" \
  --debug-log "$DEBUG_LOG" \
  --expect-paper-analyzer \
  --forbid-schedule-wakeup \
  --json-out "$FINDINGS_JSON"
MONITOR_EXIT=$?
set -e

echo "[smoke] findings: $FINDINGS_JSON"
if [[ "$CLAUDE_EXIT" -ne 0 ]]; then
  echo "[smoke] claude exited with status $CLAUDE_EXIT" >&2
fi
if [[ "$MONITOR_EXIT" -ne 0 ]]; then
  echo "[smoke] monitor found failures" >&2
fi
if [[ "$CLAUDE_EXIT" -ne 0 || "$MONITOR_EXIT" -ne 0 ]]; then
  exit 1
fi
