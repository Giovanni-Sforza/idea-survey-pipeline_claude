#!/usr/bin/env bash
# Run a final end-to-end smoke test for the four migrated Claude Code skills.
#
# The script creates an isolated workspace under tmp/final-4skill-smoke/ for
# each round, then runs:
#   idea-landscape -> idea-novelty -> idea-feasibility -> research-proposal
#
# It reuses tools/run_claude_migration_interactive_smoke.sh for each stage, so
# the per-stage contracts stay in one place.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

usage() {
  cat <<'USAGE'
Usage:
  bash tools/run_final_4skill_smoke.sh [options] ["topic"]

Options:
  --rounds <N>                       Number of isolated full-pipeline rounds. Default: 1
  --run-root <DIR>                   Where run workspaces/reports are written.
                                     Default: tmp/final-4skill-smoke
  --deep-analyze-max <N>             New papers per survey stage smoke. Default: 1
  --smoke-search-max <N>             Raw search-result target per search shard. Default: 3
  --landscape-topic <TEXT>           Stage-1 prompt override
  --novelty-direction <TEXT>         Stage-2 prompt override
  --feasibility-direction <TEXT>     Stage-3 prompt override
  --proposal-title <TEXT>            Stage-4 prompt override
  --allow-task-status-tools          Pass through experimental task-status mode
  --dry-run                          Create no live Claude calls; print resolved plan
  -h, --help                         Show this help

Examples:
  bash tools/run_final_4skill_smoke.sh \
    "Dynamic sparse attention for long-document LLMs"

  bash tools/run_final_4skill_smoke.sh --rounds 2 \
    --deep-analyze-max 1 \
    "Dynamic sparse attention for long-document LLMs"

Outputs:
  tmp/final-4skill-smoke/<RUN_ID>-round<N>/
  ├── workspace/                     # isolated repo copy; contains idea-survey/ outputs
  ├── final-report.json
  └── final-report.md
USAGE
}

ROUNDS=1
RUN_ROOT="tmp/final-4skill-smoke"
DEEP_ANALYZE_MAX=1
SMOKE_SEARCH_MAX=3
DRY_RUN=0
ALLOW_TASK_STATUS_TOOLS=0
LANDSCAPE_TOPIC=""
NOVELTY_DIRECTION=""
FEASIBILITY_DIRECTION=""
PROPOSAL_TITLE=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --rounds)
      ROUNDS="${2:-}"
      shift 2
      ;;
    --run-root)
      RUN_ROOT="${2:-}"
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
    --landscape-topic)
      LANDSCAPE_TOPIC="${2:-}"
      shift 2
      ;;
    --novelty-direction)
      NOVELTY_DIRECTION="${2:-}"
      shift 2
      ;;
    --feasibility-direction)
      FEASIBILITY_DIRECTION="${2:-}"
      shift 2
      ;;
    --proposal-title)
      PROPOSAL_TITLE="${2:-}"
      shift 2
      ;;
    --allow-task-status-tools)
      ALLOW_TASK_STATUS_TOOLS=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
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

TOPIC="${1:-}"

if ! [[ "$ROUNDS" =~ ^[0-9]+$ ]] || [[ "$ROUNDS" -lt 1 ]]; then
  echo "FAIL: --rounds must be a positive integer" >&2
  exit 2
fi
if ! [[ "$DEEP_ANALYZE_MAX" =~ ^[0-9]+$ ]] || [[ "$DEEP_ANALYZE_MAX" -lt 1 ]]; then
  echo "FAIL: --deep-analyze-max must be a positive integer" >&2
  exit 2
fi
if ! [[ "$SMOKE_SEARCH_MAX" =~ ^[0-9]+$ ]] || [[ "$SMOKE_SEARCH_MAX" -lt 1 ]]; then
  echo "FAIL: --smoke-search-max must be a positive integer" >&2
  exit 2
fi

if [[ -z "$TOPIC" ]]; then
  DEFAULT_LANDSCAPE="Dynamic sparse attention for long-document LLMs"
  DEFAULT_DIRECTION="Gated sparse attention for stable long-context language models"
  DEFAULT_PROPOSAL="Gated sparse attention proposal for stable long-context language models"
else
  DEFAULT_LANDSCAPE="$TOPIC"
  DEFAULT_DIRECTION="$TOPIC"
  DEFAULT_PROPOSAL="$TOPIC proposal"
fi

LANDSCAPE_TOPIC="${LANDSCAPE_TOPIC:-$DEFAULT_LANDSCAPE}"
NOVELTY_DIRECTION="${NOVELTY_DIRECTION:-$DEFAULT_DIRECTION}"
FEASIBILITY_DIRECTION="${FEASIBILITY_DIRECTION:-$NOVELTY_DIRECTION}"
PROPOSAL_TITLE="${PROPOSAL_TITLE:-$DEFAULT_PROPOSAL}"

copy_workspace() {
  local dest="$1"
  mkdir -p "$dest"
  if command -v rsync >/dev/null 2>&1; then
    rsync -a \
      --exclude '.git/' \
      --exclude 'idea-survey/' \
      --exclude 'proposal/' \
      --exclude 'tmp/' \
      --exclude '.tmp/' \
      --exclude '__pycache__/' \
      --exclude '*.pyc' \
      "$REPO_ROOT/" "$dest/"
  else
    python3 - "$REPO_ROOT" "$dest" <<'PY'
import shutil
import sys
from pathlib import Path

src = Path(sys.argv[1])
dst = Path(sys.argv[2])
excluded_names = {".git", "idea-survey", "proposal", "tmp", ".tmp", "__pycache__"}

def ignore(dirpath, names):
    ignored = set()
    for name in names:
        if name in excluded_names or name.endswith(".pyc"):
            ignored.add(name)
    return ignored

for child in src.iterdir():
    if child.name in excluded_names:
        continue
    target = dst / child.name
    if child.is_dir():
        shutil.copytree(child, target, ignore=ignore)
    else:
        shutil.copy2(child, target)
PY
  fi

  # The workspace lives under this repo's ignored tmp/ tree. Give the copy its
  # own lightweight git root so migration visibility checks use the copied
  # .gitignore rather than inheriting the parent repo's "tmp/" ignore rule.
  if command -v git >/dev/null 2>&1; then
    git -C "$dest" init -q
  fi
}

run_stage() {
  local workspace="$1"
  local stage="$2"
  local prompt="$3"
  shift 3
  (
    cd "$workspace"
    if [[ "$ALLOW_TASK_STATUS_TOOLS" == "1" ]]; then
      IDEA_SURVEY_FINAL_SMOKE_ROUND_DIR="$(dirname "$workspace")" \
      IDEA_SURVEY_FINAL_SMOKE_WORKSPACE="$workspace" \
      IDEA_SURVEY_FINAL_SMOKE_RUN_ROOT="$RUN_ROOT_ABS" \
      bash tools/run_claude_migration_interactive_smoke.sh \
        --stage "$stage" \
        --deep-analyze-max "$DEEP_ANALYZE_MAX" \
        --smoke-search-max "$SMOKE_SEARCH_MAX" \
        --allow-task-status-tools \
        "$@" \
        "$prompt"
    else
      IDEA_SURVEY_FINAL_SMOKE_ROUND_DIR="$(dirname "$workspace")" \
      IDEA_SURVEY_FINAL_SMOKE_WORKSPACE="$workspace" \
      IDEA_SURVEY_FINAL_SMOKE_RUN_ROOT="$RUN_ROOT_ABS" \
      bash tools/run_claude_migration_interactive_smoke.sh \
        --stage "$stage" \
        --deep-analyze-max "$DEEP_ANALYZE_MAX" \
        --smoke-search-max "$SMOKE_SEARCH_MAX" \
        "$@" \
        "$prompt"
    fi
  )
}

RUN_BATCH_ID="$(date -u +%Y%m%dT%H%M%SZ)"
RUN_ROOT_ABS="$REPO_ROOT/$RUN_ROOT"
mkdir -p "$RUN_ROOT_ABS"

echo "[final-smoke] batch: $RUN_BATCH_ID"
echo "[final-smoke] rounds: $ROUNDS"
echo "[final-smoke] run root: $RUN_ROOT_ABS"
echo "[final-smoke] landscape: $LANDSCAPE_TOPIC"
echo "[final-smoke] novelty: $NOVELTY_DIRECTION"
echo "[final-smoke] feasibility: $FEASIBILITY_DIRECTION"
echo "[final-smoke] proposal: $PROPOSAL_TITLE"
echo "[final-smoke] deep-analyze-max: $DEEP_ANALYZE_MAX"
echo "[final-smoke] smoke-search-max: $SMOKE_SEARCH_MAX"

if [[ "$DRY_RUN" == "1" ]]; then
  echo "[final-smoke] dry run: no workspace copy and no Claude calls"
  echo "[final-smoke] would run stages: landscape -> novelty -> feasibility -> proposal"
  python3 tools/cc_migration_monitor.py static
  exit 0
fi

for round in $(seq 1 "$ROUNDS"); do
  ROUND_ID="$RUN_BATCH_ID-round$round"
  ROUND_DIR="$RUN_ROOT_ABS/$ROUND_ID"
  WORKSPACE="$ROUND_DIR/workspace"

  if [[ -e "$ROUND_DIR" ]]; then
    echo "FAIL: run directory already exists: $ROUND_DIR" >&2
    exit 2
  fi

  mkdir -p "$ROUND_DIR"
  echo "[final-smoke] round $round/$ROUNDS: creating isolated workspace"
  copy_workspace "$WORKSPACE"

  echo "[final-smoke] round $round/$ROUNDS: static check"
  (
    cd "$WORKSPACE"
    python3 tools/cc_migration_monitor.py static
  )

  echo "[final-smoke] round $round/$ROUNDS: stage 1 landscape"
  run_stage "$WORKSPACE" landscape "$LANDSCAPE_TOPIC"

  echo "[final-smoke] round $round/$ROUNDS: stage 2 novelty"
  run_stage "$WORKSPACE" novelty "$NOVELTY_DIRECTION"

  echo "[final-smoke] round $round/$ROUNDS: stage 3 feasibility"
  run_stage "$WORKSPACE" feasibility "$FEASIBILITY_DIRECTION"

  echo "[final-smoke] round $round/$ROUNDS: stage 4 proposal"
  run_stage "$WORKSPACE" proposal "$PROPOSAL_TITLE"

  echo "[final-smoke] round $round/$ROUNDS: final report"
  python3 "$WORKSPACE/tools/final_4skill_smoke_report.py" \
    --workspace "$WORKSPACE" \
    --round-dir "$ROUND_DIR" \
    --json-out "$ROUND_DIR/final-report.json" \
    --md-out "$ROUND_DIR/final-report.md"

  echo "[final-smoke] round $round/$ROUNDS PASS"
  echo "[final-smoke] workspace: $WORKSPACE"
  echo "[final-smoke] report: $ROUND_DIR/final-report.md"
done

echo "[final-smoke] all rounds PASS"
