#!/usr/bin/env bash
# Launch a minimal interactive Claude Code smoke run and audit the outputs.
#
# This is the end-to-end smoke runner for the real multi-subagent workflow.
# It intentionally does not use `claude -p`: Claude Code 2.1.x print mode can
# return Agent tasks asynchronously and then end before the pipeline completes.
#
# Run from repository root:
#   bash tools/run_claude_migration_interactive_smoke.sh "your test topic"
#   bash tools/run_claude_migration_interactive_smoke.sh --stage novelty "your concrete direction"
#   bash tools/run_claude_migration_interactive_smoke.sh --stage feasibility "your direction"
#   bash tools/run_claude_migration_interactive_smoke.sh --stage proposal "your proposal title"
#   bash tools/run_claude_migration_interactive_smoke.sh --dry-run "your test topic"

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"
WORKSPACE_ROOT="$REPO_ROOT"
SURVEY_DIR="$WORKSPACE_ROOT/idea-survey"

usage() {
  cat <<'USAGE'
Usage:
  bash tools/run_claude_migration_interactive_smoke.sh [options] "topic or direction"

Options:
  --stage <landscape|novelty|feasibility|proposal>
                                            Survey stage to smoke-test. Default: landscape
  --deep-analyze-max <N>                   New papers to deep-analyze. Default: 1
  --smoke-search-max <N>                   Raw search-result target for smoke prompt. Default: 3
  --allow-task-status-tools                Experimental: allow Claude Code task-status tools.
  --dry-run                                Print checks without calling Claude Code
  -h, --help                               Show this help

Stage prerequisites:
  landscape    requires root idea-survey/ to be absent
  novelty      requires idea-survey/landscape-report.md
  feasibility  requires idea-survey/novelty-report.md
  proposal     requires all three upstream idea-survey reports
USAGE
}

DRY_RUN=0
STAGE="landscape"
DEEP_ANALYZE_MAX=1
SMOKE_SEARCH_MAX=3
ALLOW_TASK_STATUS_TOOLS=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --stage)
      STAGE="${2:-}"
      shift 2
      ;;
    --deep-analyze-max)
      DEEP_ANALYZE_MAX="${2:-}"
      shift 2
      ;;
    --smoke-search-max)
      SMOKE_SEARCH_MAX="${2:-}"
      shift 2
      ;;
    --allow-task-status-tools)
      ALLOW_TASK_STATUS_TOOLS=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    --)
      shift
      break
      ;;
    -*)
      echo "FAIL: unknown option $1" >&2
      usage >&2
      exit 2
      ;;
    *)
      break
      ;;
  esac
done

case "$STAGE" in
  landscape)
    SKILL_NAME="idea-landscape"
    EXPECTED_REPORT="landscape-report.md"
    DEFAULT_TOPIC="Dynamic sparse attention for long-document LLMs"
    ;;
  novelty)
    SKILL_NAME="idea-novelty"
    EXPECTED_REPORT="novelty-report.md"
    DEFAULT_TOPIC="Gated sparse attention for stable long-context language models"
    ;;
  feasibility)
    SKILL_NAME="idea-feasibility"
    EXPECTED_ARTIFACT="idea-survey/feasibility-report.md"
    DEFAULT_TOPIC="Gated sparse attention for stable long-context language models"
    ;;
  proposal)
    SKILL_NAME="research-proposal"
    EXPECTED_ARTIFACT="proposal/main.tex"
    DEFAULT_TOPIC="Gated sparse attention proposal for stable long-context language models"
    ;;
  *)
    echo "FAIL: unsupported stage '$STAGE' (expected landscape, novelty, feasibility, or proposal)" >&2
    exit 2
    ;;
esac

case "$STAGE" in
  landscape) EXPECTED_ARTIFACT="${EXPECTED_ARTIFACT:-$SURVEY_DIR/landscape-report.md}" ;;
  novelty) EXPECTED_ARTIFACT="${EXPECTED_ARTIFACT:-$SURVEY_DIR/novelty-report.md}" ;;
  feasibility) EXPECTED_ARTIFACT="${EXPECTED_ARTIFACT:-$SURVEY_DIR/feasibility-report.md}" ;;
esac

if ! [[ "$DEEP_ANALYZE_MAX" =~ ^[0-9]+$ ]] || [[ "$DEEP_ANALYZE_MAX" -lt 0 ]]; then
  echo "FAIL: --deep-analyze-max must be a non-negative integer" >&2
  exit 2
fi
if ! [[ "$SMOKE_SEARCH_MAX" =~ ^[0-9]+$ ]] || [[ "$SMOKE_SEARCH_MAX" -lt 1 ]]; then
  echo "FAIL: --smoke-search-max must be a positive integer" >&2
  exit 2
fi

TOPIC="${1:-$DEFAULT_TOPIC}"
RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)"
LOG_DIR="tmp/claude-migration-smoke/$RUN_ID-$STAGE"
DEBUG_LOG="$LOG_DIR/debug.jsonl"
TRANSCRIPT_LOG="$LOG_DIR/transcript.txt"
FINDINGS_JSON="$LOG_DIR/findings.json"
SESSION_NAME="idea-survey-$STAGE-smoke-$RUN_ID"
PROPOSAL_DIR="$WORKSPACE_ROOT/proposal"
PROPOSAL_STAGE_CONTRACT=""

if [[ "$ALLOW_TASK_STATUS_TOOLS" == "1" ]]; then
  DISALLOWED_TOOLS="Bash(rm *),Bash(echo *),Bash(printf *),Bash(date *),Bash(python3 tools/wait_for_outputs.py *--once*)"
  STATUS_TOOL_CONTRACT="- Experimental status-tool mode is enabled. If Claude Code exposes TaskGet, TaskOutput, or TaskList through ToolSearch, you may use them only to inspect background subagent status/completion. Do not use task output to read, summarize, or replace \`deep_analysis.md\` or report prose. If these tools are unavailable or return API 400, write \`idea-survey/smoke-failure.md\` and stop. Do not use progress-only Bash heartbeats such as \`echo \".\"\`, \`echo \"still running\"\`, \`printf \".\"\`, \`date\`, or similar keepalive commands; direct Bash echo/printf/date calls are blocked in smoke mode. Do not run \`wait_for_outputs.py --once\` audits inside the smoke session; final postrun monitoring performs the mechanical audit."
  MONITOR_STATUS_ARGS=(--fail-api-400)
else
  DISALLOWED_TOOLS="ToolSearch,TaskGet,TaskOutput,TaskList,TaskStop,TaskUpdate,TaskCreate,Bash(rm *),Bash(echo *),Bash(printf *),Bash(date *),Bash(python3 tools/wait_for_outputs.py *--once*)"
  STATUS_TOOL_CONTRACT="- Do not use ToolSearch, TaskGet, TaskOutput, TaskList, TaskStop, TaskUpdate, or TaskCreate. Use Claude Code Agent completion notifications and filesystem audits of expected output paths. For file readiness waits, use one foreground \`python3 tools/wait_for_outputs.py --timeout 3600 --interval 5 ...\` command; do not micro-poll with repeated \`test -s\` calls, do not run \`wait_for_outputs.py --once\` audits inside the smoke session, do not run one-second audit loops while a wait command is still running in the background, and do not use progress-only Bash heartbeats such as \`echo \".\"\`, \`echo \"still running\"\`, \`printf \".\"\`, \`date\`, or similar keepalive commands. Direct Bash echo/printf/date calls are blocked in smoke mode. Final postrun monitoring performs the mechanical audit."
  MONITOR_STATUS_ARGS=(--forbid-task-tools)
fi

if [[ "$STAGE" == "proposal" ]]; then
  # Keep proposal output short and directly under the workspace. Deeply nested
  # paths that repeat tmp/final-4skill-smoke/.../workspace/tmp/... are easy for
  # weaker routed models to shorten incorrectly when dispatching subagents.
  EXPECTED_ARTIFACT="$PROPOSAL_DIR/main.tex"
  PROPOSAL_STAGE_CONTRACT="- Proposal output directory: \`$PROPOSAL_DIR\`."
  PROMPT_INVOCATION="/$SKILL_NAME \"$TOPIC\" — literature-dir: $SURVEY_DIR/ — output: $PROPOSAL_DIR/ — workspace-root: $WORKSPACE_ROOT — language: zh — compile: false — smoke-mode: true"
  SCALE_CONTRACT="- Keep the run tiny: use the existing three upstream reports and existing paper index, skip optional supporting-literature expansion in smoke mode, and do not run LaTeX compilation."
  SUCCESS_CONTRACT="- Success means these files exist before the final answer: \`$PROPOSAL_DIR/main.tex\`, at least one \`$PROPOSAL_DIR/body/*.tex\`, \`$PROPOSAL_DIR/references.bib\`, and \`$PROPOSAL_DIR/bib_index.json\`."
else
  PROMPT_INVOCATION="/$SKILL_NAME \"$TOPIC\" — deep-analyze-max: $DEEP_ANALYZE_MAX — loop: false — tex-only: true — workspace-root: $WORKSPACE_ROOT — survey-dir: $SURVEY_DIR/ — language: zh — smoke-mode: true — smoke-search-max: $SMOKE_SEARCH_MAX"
  SCALE_CONTRACT="- Keep the run tiny: arXiv-only search when possible, at most $SMOKE_SEARCH_MAX raw results per search shard, select up to $DEEP_ANALYZE_MAX new paper(s) for deep analysis when possible, and skip loop expansion."
  SUCCESS_CONTRACT="- Success means these files exist before the final answer: \`$EXPECTED_ARTIFACT\`, at least one \`$SURVEY_DIR/literature-deep/paper_*/deep_analysis.md\`, and its sibling \`paper_card.json\`."
fi

PROMPT="$PROMPT_INVOCATION

INTERACTIVE SMOKE CONTRACT:
- You are running in normal Claude Code, not under \`claude -p\`.
- Use the normal background subagent protocol from the skill. Do not switch to print-mode foreground execution.
- Project root / current workspace: \`$WORKSPACE_ROOT\`.
- Survey directory: \`$SURVEY_DIR\`.
$PROPOSAL_STAGE_CONTRACT
- Stage: $STAGE. Expected artifact: \`$EXPECTED_ARTIFACT\`.
- All subagent prompts must use absolute input/output paths under \`$WORKSPACE_ROOT\`. Do not write \`idea-survey/\`, \`proposal/\`, logs, or smoke artifacts to any parent or sibling directory. Do not infer output paths from the session name, run id, or log directory. A parent-directory write is a smoke failure even if a retry later writes the correct file.
- Do not delete, move, recreate, or clean \`$SURVEY_DIR/\`. For downstream stages, \`$SURVEY_DIR/\` is required upstream state. If required upstream files are missing, stop and write a precise failure message.
$STATUS_TOOL_CONTRACT
$SCALE_CONTRACT
$SUCCESS_CONTRACT
- If a required network/source-preparation step fails after one retry, write \`$SURVEY_DIR/smoke-failure.md\` with the failed command and stop.
- Do not end with a waiting/progress message; end only after the success files or \`$SURVEY_DIR/smoke-failure.md\` exist.
- Do not run progress-only Bash commands while waiting for background agents. Repeated \`echo \".\"\`, \`echo \"still running\"\`, \`printf \".\"\`, \`date\`, or similar keepalive commands are a smoke failure. Direct Bash echo/printf/date calls are blocked; \`wait_for_outputs.py --once\` audits are also blocked during the smoke session. Use a single foreground \`wait_for_outputs.py\` wait or stop with \`$SURVEY_DIR/smoke-failure.md\`; the runner will audit final outputs after Claude exits."

echo "[interactive-smoke] claude version: $(claude --version)"
echo "[interactive-smoke] stage: $STAGE"
echo "[interactive-smoke] session: $SESSION_NAME"
echo "[interactive-smoke] prompt: $PROMPT"
echo "[interactive-smoke] logs: $LOG_DIR"
echo "[interactive-smoke] transcript: $TRANSCRIPT_LOG"
echo "[interactive-smoke] note: --max-budget-usd is only supported by claude -p, so this interactive smoke cannot enforce a CLI budget cap."

if [[ "$DRY_RUN" == "1" ]]; then
  if [[ "$STAGE" == "landscape" && -e "$SURVEY_DIR" ]]; then
    echo "[interactive-smoke] dry run warning: $SURVEY_DIR exists; live smoke would refuse to run"
  elif [[ "$STAGE" == "novelty" && ! -s "$SURVEY_DIR/landscape-report.md" ]]; then
    echo "[interactive-smoke] dry run warning: novelty smoke expects $SURVEY_DIR/landscape-report.md"
  elif [[ "$STAGE" == "feasibility" && ! -s "$SURVEY_DIR/novelty-report.md" ]]; then
    echo "[interactive-smoke] dry run warning: feasibility smoke expects $SURVEY_DIR/novelty-report.md"
  elif [[ "$STAGE" == "proposal" && ! -s "$SURVEY_DIR/feasibility-report.md" ]]; then
    echo "[interactive-smoke] dry run warning: proposal smoke expects $SURVEY_DIR/{landscape,novelty,feasibility}-report.md"
  fi
  echo "[interactive-smoke] dry run: not calling Claude Code"
  python3 tools/cc_migration_monitor.py all
  exit 0
fi

case "$STAGE" in
  landscape)
    if [[ -e "$SURVEY_DIR" ]]; then
      echo "FAIL: $SURVEY_DIR already exists. Move or archive it before a clean landscape smoke run." >&2
      exit 2
    fi
    ;;
  novelty)
    if [[ ! -s "$SURVEY_DIR/landscape-report.md" ]]; then
      echo "FAIL: novelty smoke requires $SURVEY_DIR/landscape-report.md from a successful landscape run." >&2
      exit 2
    fi
    ;;
  feasibility)
    if [[ ! -s "$SURVEY_DIR/novelty-report.md" ]]; then
      echo "FAIL: feasibility smoke requires $SURVEY_DIR/novelty-report.md from a successful novelty run." >&2
      exit 2
    fi
    ;;
  proposal)
    for report in "$SURVEY_DIR/landscape-report.md" "$SURVEY_DIR/novelty-report.md" "$SURVEY_DIR/feasibility-report.md"; do
      if [[ ! -s "$report" ]]; then
        echo "FAIL: proposal smoke requires $report from the completed three-stage survey." >&2
        exit 2
      fi
    done
    if [[ -e "$PROPOSAL_DIR" ]]; then
      echo "FAIL: proposal smoke output already exists: $PROPOSAL_DIR. Use a fresh workspace or archive it before rerunning." >&2
      exit 2
    fi
    ;;
esac

mkdir -p "$LOG_DIR"

if [[ -f "$SURVEY_DIR/smoke-failure.md" ]]; then
  ARCHIVED_FAILURE="$LOG_DIR/preexisting-smoke-failure.md"
  mv "$SURVEY_DIR/smoke-failure.md" "$ARCHIVED_FAILURE"
  echo "[interactive-smoke] archived pre-existing smoke failure marker: $ARCHIVED_FAILURE"
fi

set +e
if command -v script >/dev/null 2>&1 && script -q "$LOG_DIR/script-probe.txt" /bin/echo transcript-probe >/dev/null 2>&1; then
  script -q "$TRANSCRIPT_LOG" \
    claude \
    --name "$SESSION_NAME" \
    --debug-file "$DEBUG_LOG" \
    --disallowedTools="$DISALLOWED_TOOLS" \
    "$PROMPT"
else
  echo "[interactive-smoke] warning: terminal transcript unavailable; using debug log only" >&2
  claude \
    --name "$SESSION_NAME" \
    --debug-file "$DEBUG_LOG" \
    --disallowedTools="$DISALLOWED_TOOLS" \
    "$PROMPT"
fi
CLAUDE_EXIT=$?
set -e

LEAK_EXIT=0
if [[ -n "${IDEA_SURVEY_FINAL_SMOKE_ROUND_DIR:-}" ]]; then
  for leaked_path in "$IDEA_SURVEY_FINAL_SMOKE_ROUND_DIR/idea-survey" "$IDEA_SURVEY_FINAL_SMOKE_ROUND_DIR/proposal"; do
    if [[ -e "$leaked_path" ]]; then
      echo "[interactive-smoke] FAIL: output leaked outside workspace: $leaked_path" >&2
      LEAK_EXIT=1
    fi
  done
fi
if [[ -n "${IDEA_SURVEY_FINAL_SMOKE_RUN_ROOT:-}" ]]; then
  leaked_stage_dir="$IDEA_SURVEY_FINAL_SMOKE_RUN_ROOT/$RUN_ID-$STAGE"
  if [[ -e "$leaked_stage_dir" ]]; then
    echo "[interactive-smoke] FAIL: stage output leaked to final-smoke run root: $leaked_stage_dir" >&2
    LEAK_EXIT=1
  fi
fi

MONITOR_LOG_ARGS=(--debug-log "$DEBUG_LOG")
if [[ -s "$TRANSCRIPT_LOG" ]]; then
  MONITOR_LOG_ARGS+=(--stream-log "$TRANSCRIPT_LOG")
fi

set +e
if [[ "$STAGE" == "proposal" ]]; then
  python3 tools/cc_migration_monitor.py postrun \
    --survey-dir "$SURVEY_DIR" \
    --stage "$STAGE" \
    --proposal-dir "$PROPOSAL_DIR" \
    --min-paper-cards 1 \
    --min-deep-analyses 1 \
    "${MONITOR_LOG_ARGS[@]}" \
    --expect-paper-editor \
    "${MONITOR_STATUS_ARGS[@]}" \
    --json-out "$FINDINGS_JSON"
else
  python3 tools/cc_migration_monitor.py postrun \
    --survey-dir "$SURVEY_DIR" \
    --stage "$STAGE" \
    --min-paper-cards 1 \
    --min-deep-analyses 1 \
    "${MONITOR_LOG_ARGS[@]}" \
    --expect-paper-analyzer \
    "${MONITOR_STATUS_ARGS[@]}" \
    --json-out "$FINDINGS_JSON"
fi
MONITOR_EXIT=$?
set -e

echo "[interactive-smoke] findings: $FINDINGS_JSON"
if [[ "$CLAUDE_EXIT" -ne 0 ]]; then
  echo "[interactive-smoke] claude exited with status $CLAUDE_EXIT" >&2
fi
if [[ "$MONITOR_EXIT" -ne 0 ]]; then
  echo "[interactive-smoke] monitor found failures" >&2
fi
if [[ "$LEAK_EXIT" -ne 0 ]]; then
  echo "[interactive-smoke] workspace containment check failed" >&2
fi
if [[ "$CLAUDE_EXIT" -ne 0 || "$MONITOR_EXIT" -ne 0 || "$LEAK_EXIT" -ne 0 ]]; then
  exit 1
fi
