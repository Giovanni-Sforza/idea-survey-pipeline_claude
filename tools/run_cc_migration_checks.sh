#!/usr/bin/env bash
# Run all offline Claude Code migration checks.
#
# This does not call the model, does not require network access, and does not
# create a new idea-survey run. It is the default local gate before requesting a
# live Claude Code smoke run.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

echo "[checks] monitor all"
python3 tools/cc_migration_monitor.py all

echo "[checks] monitor selftest"
bash tools/run_cc_migration_monitor_selftest.sh

echo "[checks] smoke dry-run"
bash tools/run_claude_migration_smoke.sh --dry-run "Dynamic sparse attention for long-document LLMs"
bash tools/run_claude_migration_interactive_smoke.sh --dry-run "Dynamic sparse attention for long-document LLMs"
bash tools/run_claude_migration_interactive_smoke.sh --dry-run --stage proposal "Gated sparse attention proposal"
bash tools/run_final_4skill_smoke.sh --dry-run "Dynamic sparse attention for long-document LLMs"

echo "[checks] shell syntax"
bash -n tools/run_claude_migration_smoke.sh tools/run_claude_migration_interactive_smoke.sh tools/run_final_4skill_smoke.sh tools/run_cc_migration_monitor_selftest.sh tools/run_cc_migration_checks.sh

echo "[checks] python syntax"
python3 -m py_compile tools/cc_migration_monitor.py tools/final_4skill_smoke_report.py tools/wait_for_outputs.py

echo "[checks] PASS"
