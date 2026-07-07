#!/usr/bin/env python3
"""Migration checks for the Claude Code port of the idea-survey pipeline.

The checks are intentionally local and file-oriented. They do not inspect API
traffic. The goal is to verify the contracts that matter for this project:

- Claude Code skill/agent files follow the expected layout.
- Kimi-only protocol tokens are gone from migrated files.
- Paper-card fixtures and run outputs preserve the progressive-disclosure
  contract.
- Optional Claude stream/debug logs can be scanned for likely orchestration
  regressions.

Examples:

    python3 tools/cc_migration_monitor.py fixture
    python3 tools/cc_migration_monitor.py static --allow-missing-claude
    python3 tools/cc_migration_monitor.py postrun --survey-dir idea-survey
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


CORE_SKILLS = (
    "idea-landscape",
    "idea-novelty",
    "idea-feasibility",
    "research-proposal",
)

CORE_AGENTS = (
    "paper-analyzer",
    "paper-editor",
)

SHARED_REFERENCES = (
    "output-language.md",
    "citation-discipline.md",
    "writing-principles.md",
    "survey-fanout-protocol.md",
    "paper-card-contract.md",
)

KIMI_ONLY_PATTERNS = (
    (re.compile(r"/skill:"), "Kimi slash-command syntax"),
    (re.compile(r"\.kimi\b"), "Kimi project-skill directory"),
    (re.compile(r"~/.kimi\b"), "Kimi user-skill directory"),
    (re.compile(r"\bKimi\b|\bkimi-cli\b|\bkimi\b"), "Kimi runtime wording"),
    (re.compile(r"\bsubagent_type\b"), "Kimi Agent subagent_type"),
    (re.compile(r"\brun_in_background\b"), "Kimi background flag"),
    (re.compile(r"\bTaskList\b"), "Kimi TaskList polling"),
    (re.compile(r"\bTaskOutput\b"), "Kimi TaskOutput polling"),
    (re.compile(r"\bTaskStop\b"), "Kimi TaskStop polling"),
    (re.compile(r"\bReadFile\b"), "Kimi ReadFile tool name"),
    (re.compile(r"\bReadMediaFile\b"), "Kimi ReadMediaFile tool name"),
    (re.compile(r"\bShell\b"), "Kimi Shell tool name"),
    (re.compile(r"^Agent:$"), "Kimi-style Agent pseudo-YAML block"),
    (re.compile(r"^\s+agent:\s+\"paper-"), "ambiguous Agent pseudo-YAML agent field"),
)

CARD_TOP_LEVEL_REQUIRED = (
    "schema_version",
    "paper_key",
    "metadata",
    "one_line_thesis",
    "method_summary",
    "core_contributions",
    "core_claims",
    "technical_route",
    "experimental_setting",
    "novelty_signals",
    "feasibility_signals",
    "gap_signals",
    "limitations_acknowledged",
    "limitations_observed",
    "key_figures",
    "key_equations",
    "key_tables",
    "relevance_at_first_analysis",
    "provenance",
)

CARD_METADATA_REQUIRED = (
    "title",
    "authors",
    "year",
    "venue",
    "arxiv_id",
    "doi",
    "url",
)

CARD_PROVENANCE_REQUIRED = (
    "deep_analysis_path",
    "deep_analysis_mtime_utc",
    "deep_analysis_status",
    "card_generated_at_utc",
    "card_schema_version",
    "distiller_notes",
)

ANSI_CONTROL_RE = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*(?:\x07|\x1b\\)|\r"
)


@dataclass
class Finding:
    level: str
    code: str
    message: str
    path: str | None = None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "level": self.level,
            "code": self.code,
            "message": self.message,
            "path": self.path,
        }


class Reporter:
    def __init__(self) -> None:
        self.findings: list[Finding] = []

    def pass_(self, code: str, message: str, path: Path | str | None = None) -> None:
        self.findings.append(Finding("PASS", code, message, path_to_str(path)))

    def warn(self, code: str, message: str, path: Path | str | None = None) -> None:
        self.findings.append(Finding("WARN", code, message, path_to_str(path)))

    def fail(self, code: str, message: str, path: Path | str | None = None) -> None:
        self.findings.append(Finding("FAIL", code, message, path_to_str(path)))

    @property
    def failed(self) -> bool:
        return any(f.level == "FAIL" for f in self.findings)

    def print_text(self) -> None:
        order = {"FAIL": 0, "WARN": 1, "PASS": 2}
        for finding in sorted(self.findings, key=lambda f: (order[f.level], f.code, f.path or "")):
            suffix = f" [{finding.path}]" if finding.path else ""
            print(f"{finding.level} {finding.code}: {finding.message}{suffix}")

    def write_json(self, out_path: Path) -> None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "ok": not self.failed,
            "findings": [finding.as_dict() for finding in self.findings],
        }
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def path_to_str(path: Path | str | None) -> str | None:
    if path is None:
        return None
    return str(path)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def load_json(path: Path, reporter: Reporter) -> Any | None:
    try:
        return json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        reporter.fail("json.parse", f"invalid JSON: {exc}", path)
        return None
    except OSError as exc:
        reporter.fail("json.read", f"cannot read JSON: {exc}", path)
        return None


def parse_frontmatter(path: Path, reporter: Reporter) -> dict[str, str]:
    text = read_text(path)
    if not text.startswith("---\n"):
        reporter.fail("frontmatter.missing", "missing YAML frontmatter", path)
        return {}
    end = text.find("\n---", 4)
    if end == -1:
        reporter.fail("frontmatter.unclosed", "frontmatter block is not closed", path)
        return {}
    block = text[4:end]
    data: dict[str, str] = {}
    for line in block.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def find_kimi_only_tokens(path: Path) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for idx, line in enumerate(read_text(path).splitlines(), start=1):
        for pattern, label in KIMI_ONLY_PATTERNS:
            if is_allowed_negative_runtime_reference(label, line):
                continue
            if pattern.search(line):
                findings.append((idx, label, line.strip()))
    return findings


def is_allowed_negative_runtime_reference(label: str, line: str) -> bool:
    if label not in {
        "Kimi TaskList polling",
        "Kimi TaskOutput polling",
        "Kimi TaskStop polling",
    }:
        return False
    return bool(re.search(r"\b(Do not use|No .*shortcuts|disallow|blocks?)\b", line, re.I))


def check_no_kimi_only_tokens(path: Path, reporter: Reporter, code: str) -> None:
    for line_no, label, line in find_kimi_only_tokens(path):
        reporter.fail(
            code,
            f"{label} remains at line {line_no}: {line[:120]}",
            path,
        )
    text = read_text(path)
    if "wait_for_outputs.py" in text and "--timeout 1" in text and "--interval 1" in text:
        reporter.fail(
            "wait.micro-audit-loop",
            "wait_for_outputs.py should use --once for audits, not one-second wait loops",
            path,
        )


def iter_markdown_files(root: Path) -> Iterable[Path]:
    if not root.exists():
        return []
    return sorted(root.rglob("*.md"))


def check_static(args: argparse.Namespace, reporter: Reporter) -> None:
    root = Path(args.root).resolve()
    claude_dir = root / ".claude"
    skills_dir = claude_dir / "skills"
    agents_dir = claude_dir / "agents"

    if not claude_dir.exists():
        if args.allow_missing_claude:
            reporter.warn("claude.dir.missing", ".claude directory is not present yet", claude_dir)
            return
        reporter.fail("claude.dir.missing", ".claude directory is required for migrated Claude Code project", claude_dir)
        return

    for agent_name in CORE_AGENTS:
        path = agents_dir / f"{agent_name}.md"
        if not path.exists():
            reporter.fail("agent.missing", f"missing core agent {agent_name}", path)
            continue
        reporter.pass_("agent.exists", f"core agent {agent_name} exists", path)
        fm = parse_frontmatter(path, reporter)
        if fm.get("name") != agent_name:
            reporter.fail("agent.name", f"agent name should be {agent_name!r}", path)
        if fm.get("model") != "inherit":
            reporter.fail("agent.model", "core survey agents should use model: inherit", path)
        if fm.get("background") != "true":
            reporter.fail("agent.background", "core survey agents should set background: true", path)
        if "tools" not in fm:
            reporter.warn("agent.tools", "agent frontmatter does not declare tools", path)
        check_no_kimi_only_tokens(path, reporter, "agent.kimi-token")

    for skill_name in CORE_SKILLS:
        path = skills_dir / skill_name / "SKILL.md"
        if not path.exists():
            reporter.fail("skill.missing", f"missing core skill {skill_name}", path)
            continue
        reporter.pass_("skill.exists", f"core skill {skill_name} exists", path)
        fm = parse_frontmatter(path, reporter)
        if fm.get("name") != skill_name:
            reporter.fail("skill.name", f"skill name should be {skill_name!r}", path)
        if fm.get("disable-model-invocation") == "true":
            reporter.fail(
                "skill.disable-model-invocation",
                "core survey skills need model invocation; remove disable-model-invocation: true",
                path,
            )
        allowed = fm.get("allowed-tools", "")
        if "Agent" not in allowed:
            reporter.warn("skill.agent-tool", "skill does not pre-approve Agent in allowed-tools", path)
        for ref_name in ("survey-fanout-protocol.md", "paper-card-contract.md"):
            if ref_name not in read_text(path):
                if skill_name == "research-proposal" and ref_name == "survey-fanout-protocol.md":
                    continue
                reporter.warn("skill.protocol-ref", f"skill does not mention {ref_name}", path)
        check_no_kimi_only_tokens(path, reporter, "skill.kimi-token")

    for ref_name in SHARED_REFERENCES:
        path = skills_dir / "shared-references" / ref_name
        if path.exists():
            reporter.pass_("shared-ref.exists", f"shared reference {ref_name} exists", path)
            check_no_kimi_only_tokens(path, reporter, "shared-ref.kimi-token")
        else:
            reporter.fail("shared-ref.missing", f"missing shared reference {ref_name}", path)

    claude_md = root / "CLAUDE.md"
    if not claude_md.exists():
        reporter.fail("claude-md.missing", "missing project CLAUDE.md with orchestration rules", claude_md)
    else:
        text = read_text(claude_md)
        required_phrases = ("orchestrate", "deep_analysis.md", "paper_card.json")
        for phrase in required_phrases:
            if phrase not in text:
                reporter.warn("claude-md.contract", f"CLAUDE.md does not mention {phrase!r}", claude_md)
        check_no_kimi_only_tokens(claude_md, reporter, "claude-md.kimi-token")
        reporter.pass_("claude-md.exists", "project CLAUDE.md exists", claude_md)

    check_readme_contract(root, reporter)
    check_smoke_script(root, reporter)
    check_git_visibility(root, reporter)


def check_git_visibility(root: Path, reporter: Reporter) -> None:
    git_probe = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if git_probe.returncode != 0:
        reporter.warn("git.visibility", "not a git worktree; skipping ignore-rule visibility checks", root)
        return

    required_visible = (
        "CLAUDE.md",
        "CLAUDE_CODE_MIGRATION_PLAN.md",
        ".claude/agents/paper-analyzer.md",
        ".claude/agents/paper-editor.md",
        "tools/cc_migration_monitor.py",
        "tools/wait_for_outputs.py",
        "tools/run_claude_migration_smoke.sh",
        "tools/run_claude_migration_interactive_smoke.sh",
    )
    for rel in required_visible:
        path = root / rel
        if not path.exists():
            continue
        ignored = subprocess.run(
            ["git", "-C", str(root), "check-ignore", "-q", rel],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if ignored.returncode == 0:
            reporter.fail("git.ignored-required", f"required migration file is ignored by git: {rel}", path)
        else:
            reporter.pass_("git.visible-required", f"required migration file is git-visible: {rel}", path)


def check_readme_contract(root: Path, reporter: Reporter) -> None:
    readme = root / "README.md"
    if not readme.exists():
        reporter.warn("readme.missing", "README.md is missing", readme)
        return
    text = read_text(readme)
    if ".claude/skills/" in text and "/idea-landscape" in text:
        reporter.pass_("readme.claude-path", "README documents the Claude Code skill path", readme)
    else:
        reporter.fail("readme.claude-path", "README should document .claude/skills/ and /idea-landscape", readme)
    forbidden = re.compile(r"/skill:(idea-landscape|idea-novelty|idea-feasibility|research-proposal)")
    match = forbidden.search(text)
    if match:
        reporter.fail("readme.core-skill-syntax", f"README still uses legacy core syntax {match.group(0)!r}", readme)
    else:
        reporter.pass_("readme.core-skill-syntax", "README uses Claude syntax for core survey skills", readme)


def check_smoke_script(root: Path, reporter: Reporter) -> None:
    script = root / "tools" / "run_claude_migration_smoke.sh"
    if not script.exists():
        reporter.fail("smoke-script.missing", "missing live smoke runner", script)
        return
    text = read_text(script)
    if "--max-budget-usd" in text and "CLAUDE_MAX_BUDGET_USD" in text:
        reporter.pass_("smoke-script.budget", "smoke runner has a configurable budget cap", script)
    else:
        reporter.fail("smoke-script.budget", "smoke runner should set --max-budget-usd", script)
    if "/idea-landscape" in text and "/skill:idea-landscape" not in text:
        reporter.pass_("smoke-script.skill-syntax", "smoke runner uses Claude skill syntax", script)
    else:
        reporter.fail("smoke-script.skill-syntax", "smoke runner should call /idea-landscape, not /skill:idea-landscape", script)
    if "--dry-run" in text and "not calling Claude Code" in text:
        reporter.pass_("smoke-script.dry-run", "smoke runner supports offline dry-run mode", script)
    else:
        reporter.fail("smoke-script.dry-run", "smoke runner should support --dry-run for offline validation", script)
    if "--output-format stream-json" in text and "--verbose" not in text:
        reporter.fail("smoke-script.verbose", "Claude Code stream-json mode now requires --verbose", script)
    else:
        reporter.pass_("smoke-script.verbose", "smoke runner satisfies stream-json verbose requirement", script)
    if "ScheduleWakeup" in text and "--disallowedTools=" in text:
        reporter.pass_("smoke-script.no-wakeup", "smoke runner disables ScheduleWakeup in non-interactive mode", script)
    else:
        reporter.warn("smoke-script.no-wakeup", "smoke runner should disable ScheduleWakeup for claude -p live smoke", script)
    if "TaskGet" in text and "TaskOutput" in text and "--disallowedTools=" in text:
        reporter.pass_("smoke-script.no-task-polling", "print-mode smoke runner blocks task polling tools")
    else:
        reporter.warn("smoke-script.no-task-polling", "print-mode smoke runner should block task polling tools")
    if "Bash(rm *)" in text:
        reporter.pass_("smoke-script.no-rm", "print-mode smoke runner blocks rm")
    else:
        reporter.warn("smoke-script.no-rm", "print-mode smoke runner should block rm")
    if all(token in text for token in ("Bash(echo *)", "Bash(printf *)", "Bash(date *)")):
        reporter.pass_("smoke-script.no-heartbeats", "print-mode smoke runner blocks progress-only Bash heartbeats")
    else:
        reporter.warn("smoke-script.no-heartbeats", "print-mode smoke runner should block echo/printf/date heartbeats")
    if "wait_for_outputs.py *--once*" in text:
        reporter.pass_("smoke-script.no-wait-once", "print-mode smoke runner blocks wait_for_outputs.py --once polling")
    else:
        reporter.warn("smoke-script.no-wait-once", "print-mode smoke runner should block wait_for_outputs.py --once polling")

    interactive_script = root / "tools" / "run_claude_migration_interactive_smoke.sh"
    if not interactive_script.exists():
        reporter.fail("interactive-smoke.missing", "missing interactive E2E smoke runner", interactive_script)
        return
    interactive_text = read_text(interactive_script)
    if "claude -p" in interactive_text and "not use `claude -p`" in interactive_text and "--debug-file" in interactive_text:
        reporter.pass_("interactive-smoke.mode", "interactive smoke runner avoids print mode and records debug logs", interactive_script)
    else:
        reporter.fail("interactive-smoke.mode", "interactive smoke runner should avoid claude -p and write debug logs", interactive_script)
    if "--stage" in interactive_text and "novelty" in interactive_text and "feasibility" in interactive_text and "proposal" in interactive_text:
        reporter.pass_("interactive-smoke.stage", "interactive smoke runner supports staged survey checks", interactive_script)
    else:
        reporter.fail("interactive-smoke.stage", "interactive smoke runner should support --stage for downstream survey/proposal checks", interactive_script)
    if "Bash(rm *)" in interactive_text:
        reporter.pass_("interactive-smoke.no-rm", "interactive smoke runner blocks rm")
    else:
        reporter.fail("interactive-smoke.no-rm", "interactive smoke runner should block rm during smoke runs", interactive_script)
    if all(token in interactive_text for token in ("Bash(echo *)", "Bash(printf *)", "Bash(date *)")):
        reporter.pass_("interactive-smoke.no-heartbeats", "interactive smoke runner blocks progress-only Bash heartbeats")
    else:
        reporter.fail("interactive-smoke.no-heartbeats", "interactive smoke runner should block echo/printf/date heartbeats", interactive_script)
    if "wait_for_outputs.py *--once*" in interactive_text:
        reporter.pass_("interactive-smoke.no-wait-once", "interactive smoke runner blocks wait_for_outputs.py --once polling")
    else:
        reporter.fail("interactive-smoke.no-wait-once", "interactive smoke runner should block wait_for_outputs.py --once polling", interactive_script)
    if "TaskGet" in interactive_text and "TaskOutput" in interactive_text and "--disallowedTools=" in interactive_text:
        reporter.pass_("interactive-smoke.no-task-polling", "interactive smoke runner blocks dynamic task polling tools")
    else:
        reporter.fail("interactive-smoke.no-task-polling", "interactive smoke runner should block dynamic task polling tools", interactive_script)


def validate_card(path: Path, reporter: Reporter) -> bool:
    card = load_json(path, reporter)
    if card is None:
        return False
    if not isinstance(card, dict):
        reporter.fail("card.type", "paper card root must be a JSON object", path)
        return False

    ok = True
    for key in CARD_TOP_LEVEL_REQUIRED:
        if key not in card:
            reporter.fail("card.key", f"missing top-level key {key!r}", path)
            ok = False

    if card.get("schema_version") != "1.1":
        reporter.warn("card.schema-version", f"expected schema_version '1.1', got {card.get('schema_version')!r}", path)

    if not card.get("paper_key"):
        reporter.fail("card.paper-key", "paper_key is empty", path)
        ok = False

    metadata = card.get("metadata")
    if isinstance(metadata, dict):
        for key in CARD_METADATA_REQUIRED:
            if key not in metadata:
                reporter.fail("card.metadata", f"metadata missing key {key!r}", path)
                ok = False
    else:
        reporter.fail("card.metadata", "metadata must be an object", path)
        ok = False

    provenance = card.get("provenance")
    if isinstance(provenance, dict):
        for key in CARD_PROVENANCE_REQUIRED:
            if key not in provenance:
                reporter.fail("card.provenance", f"provenance missing key {key!r}", path)
                ok = False
        deep_path = provenance.get("deep_analysis_path")
        if isinstance(deep_path, str) and not deep_path.endswith("deep_analysis.md"):
            reporter.fail("card.provenance-path", "deep_analysis_path should point to deep_analysis.md", path)
            ok = False
    else:
        reporter.fail("card.provenance", "provenance must be an object", path)
        ok = False

    for key in ("core_contributions", "core_claims", "gap_signals", "key_figures", "key_equations", "key_tables"):
        if key in card and not isinstance(card[key], list):
            reporter.fail("card.list-field", f"{key} must be a list", path)
            ok = False

    if ok:
        reporter.pass_("card.valid", "paper card matches required migration schema", path)
    return ok


def check_fixture(args: argparse.Namespace, reporter: Reporter) -> None:
    fixture = Path(args.fixture).resolve()
    if not fixture.exists():
        reporter.fail("fixture.missing", "fixture directory does not exist", fixture)
        return

    manifest = fixture / "sample_manifest.json"
    if manifest.exists():
        if load_json(manifest, reporter) is not None:
            reporter.pass_("fixture.manifest", "fixture manifest parses", manifest)
    else:
        reporter.warn("fixture.manifest", "fixture has no sample_manifest.json", manifest)

    report = fixture / "landscape-report.md"
    if report.exists() and report.stat().st_size > 0:
        reporter.pass_("fixture.report", "sample landscape report exists", report)
    else:
        reporter.fail("fixture.report", "sample landscape report is missing or empty", report)

    card_paths = sorted((fixture / "paper_cards").glob("*.json"))
    if not card_paths:
        reporter.fail("fixture.cards", "fixture contains no paper_cards/*.json", fixture / "paper_cards")
        return
    reporter.pass_("fixture.cards", f"fixture contains {len(card_paths)} paper cards", fixture / "paper_cards")
    for path in card_paths:
        validate_card(path, reporter)


@dataclass
class LogSignals:
    strings: list[str]
    assistant_texts: list[str]
    result_texts: list[str]
    tool_names: list[str]
    read_paths: list[str]
    bash_commands: list[str]
    toolsearch_queries: list[str]
    task_agent_types: list[str]
    async_agent_launched: bool = False
    background_wind_down: bool = False
    api_400: bool = False
    skill_disabled: bool = False


def empty_log_signals() -> LogSignals:
    return LogSignals([], [], [], [], [], [], [], [])


def merge_log_signals(signals: Iterable[LogSignals]) -> LogSignals:
    merged = empty_log_signals()
    for item in signals:
        merged.strings.extend(item.strings)
        merged.assistant_texts.extend(item.assistant_texts)
        merged.result_texts.extend(item.result_texts)
        merged.tool_names.extend(item.tool_names)
        merged.read_paths.extend(item.read_paths)
        merged.bash_commands.extend(item.bash_commands)
        merged.toolsearch_queries.extend(item.toolsearch_queries)
        merged.task_agent_types.extend(item.task_agent_types)
        merged.async_agent_launched = merged.async_agent_launched or item.async_agent_launched
        merged.background_wind_down = merged.background_wind_down or item.background_wind_down
        merged.api_400 = merged.api_400 or item.api_400
        merged.skill_disabled = merged.skill_disabled or item.skill_disabled
    return merged


def scan_jsonl_signals(path: Path, reporter: Reporter) -> LogSignals:
    signals = empty_log_signals()
    if not path.exists():
        reporter.warn("log.missing", "log file does not exist", path)
        return signals
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        reporter.warn("log.read", f"cannot read log file: {exc}", path)
        return signals
    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped:
            continue
        update_line_level_log_signals(stripped, signals)
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError:
            signals.strings.append(stripped)
            continue
        signals.strings.extend(iter_strings(obj))
        signals.strings.append(f"__jsonl_line__:{idx}")
        update_structured_log_signals(obj, signals)
    reporter.pass_("log.scanned", f"scanned {len(lines)} log lines", path)
    return signals


def update_line_level_log_signals(line: str, signals: LogSignals) -> None:
    line = strip_terminal_controls(line)
    ui_bash_match = re.search(r"\bBash\(([^)\n]+)\)", line)
    if ui_bash_match:
        signals.bash_commands.append(ui_bash_match.group(1).strip())
    agent_match = re.search(r"source=agent:custom:([A-Za-z0-9_-]+)", line)
    if agent_match:
        signals.task_agent_types.append(agent_match.group(1))
    if "Async agent launched successfully" in line or "The agent is working in the background" in line:
        signals.async_agent_launched = True
    if "no longer waiting on background" in line:
        signals.background_wind_down = True
    if "API Error: 400 Invalid request Error" in line or "api_error_status\":400" in line:
        signals.api_400 = True
    if "API error" in line and " 400 " in line:
        signals.api_400 = True
    if "cannot be used with Skill tool due to disable-model-invocation" in line:
        signals.skill_disabled = True
    if "ToolSearchTool: selected" in line and ("TaskGet" in line or "TaskOutput" in line):
        signals.toolsearch_queries.append(line)


def update_structured_log_signals(obj: Any, signals: LogSignals) -> None:
    if not isinstance(obj, dict):
        return

    if obj.get("api_error_status") == 400:
        signals.api_400 = True

    subagent_type = obj.get("subagent_type")
    if isinstance(subagent_type, str):
        signals.task_agent_types.append(subagent_type)

    tool_result = obj.get("tool_use_result")
    if isinstance(tool_result, dict) and tool_result.get("status") in {"async_launched", "running"}:
        signals.async_agent_launched = True

    if obj.get("type") == "result" and isinstance(obj.get("result"), str):
        signals.result_texts.append(obj["result"])

    message = obj.get("message")
    if not isinstance(message, dict):
        return
    content = message.get("content")
    if isinstance(content, str):
        signals.assistant_texts.append(content)
        return
    if not isinstance(content, list):
        return

    for block in content:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type == "tool_use":
            record_tool_use(block, signals)
        elif block_type == "tool_result":
            content_text = block.get("content")
            if isinstance(content_text, str):
                update_line_level_log_signals(content_text, signals)
        elif block_type == "text" and isinstance(block.get("text"), str):
            signals.assistant_texts.append(block["text"])


def record_tool_use(block: dict[str, Any], signals: LogSignals) -> None:
    name = block.get("name")
    if not isinstance(name, str):
        return
    signals.tool_names.append(name)
    tool_input = block.get("input")
    if not isinstance(tool_input, dict):
        return

    if name == "Read" and isinstance(tool_input.get("file_path"), str):
        signals.read_paths.append(tool_input["file_path"])
    elif name == "Bash" and isinstance(tool_input.get("command"), str):
        signals.bash_commands.append(tool_input["command"])
    elif name == "ToolSearch":
        query = tool_input.get("query")
        if isinstance(query, str):
            signals.toolsearch_queries.append(query)
    elif name == "Agent":
        agent_name = tool_input.get("subagent_type") or tool_input.get("agent")
        if isinstance(agent_name, str):
            signals.task_agent_types.append(agent_name)


def iter_strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from iter_strings(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            yield str(key)
            yield from iter_strings(item)


def strip_terminal_controls(text: str) -> str:
    return ANSI_CONTROL_RE.sub("", text)


def is_progress_heartbeat_command(command: str) -> bool:
    stripped = command.strip()
    if re.fullmatch(r"echo\s+['\"]?\.{1,}['\"]?", stripped):
        return True
    if re.fullmatch(r"printf\s+['\"]?\.{1,}['\"]?", stripped):
        return True
    if re.fullmatch(r"date(?:\s+['\"]?\+?[%A-Za-z0-9:._ -]+['\"]?)?", stripped):
        return True
    if re.fullmatch(
        r"echo\s+['\"]?(?:.*\bstill\s+(?:running|waiting)\b|.*\bwaiting\b.*|.*\brunning\b.*|pause|not ready)['\"]?",
        stripped,
        re.I,
    ):
        return True
    if re.search(
        r"\|\|\s*echo\s+['\"]?(?:not ready|waiting|still waiting|still running|pause|\.{1,})['\"]?",
        stripped,
        re.I,
    ):
        return True
    return False


def is_wait_once_audit_command(command: str) -> bool:
    stripped = strip_terminal_controls(command).strip()
    return "wait_for_outputs.py" in stripped and "--once" in stripped


def wait_once_audit_key(command: str) -> str:
    stripped = strip_terminal_controls(command).strip()
    label_match = re.search(r"--label\s+(?:['\"])?([A-Za-z0-9_.-]+)", stripped)
    if label_match:
        return label_match.group(1)
    path_match = re.search(r"--once\s+(.+)$", stripped)
    if path_match:
        return path_match.group(1).strip()[:120]
    return stripped[:120]


def repeated_missing_wait_labels(strings: Iterable[str]) -> Counter[str]:
    labels: Counter[str] = Counter()
    for text in strings:
        clean = strip_terminal_controls(text)
        for match in re.finditer(r"\bMISSING\s+([A-Za-z0-9_.-]+):", clean):
            labels[match.group(1)] += 1
    return labels


def check_logs(args: argparse.Namespace, reporter: Reporter) -> None:
    paths: list[Path] = []
    if args.stream_log:
        paths.append(Path(args.stream_log).resolve())
    if args.debug_log:
        paths.append(Path(args.debug_log).resolve())
    if not paths:
        reporter.warn("log.none", "no stream/debug log provided; skipping log checks")
        return

    signals = merge_log_signals(scan_jsonl_signals(path, reporter) for path in paths)

    joined = "\n".join(signals.strings)
    actual_agents = set(signals.task_agent_types)
    progress_heartbeats = [
        command for command in signals.bash_commands if is_progress_heartbeat_command(command)
    ]
    wait_once_audits = [
        command for command in signals.bash_commands if is_wait_once_audit_command(command)
    ]
    wait_once_by_label = Counter(wait_once_audit_key(command) for command in wait_once_audits)
    repeated_wait_once = [(label, count) for label, count in wait_once_by_label.items() if count >= 3]
    missing_wait_by_label = repeated_missing_wait_labels(signals.strings)
    repeated_missing_wait = [
        (label, count) for label, count in missing_wait_by_label.items() if count >= 3
    ]
    if len(progress_heartbeats) >= 2:
        sample = "; ".join(progress_heartbeats[:3])
        reporter.fail(
            "log.progress-heartbeat",
            f"repeated progress-only Bash heartbeat commands observed ({len(progress_heartbeats)}); use one foreground wait_for_outputs.py wait instead. sample: {sample}",
        )
    elif progress_heartbeats:
        reporter.warn(
            "log.progress-heartbeat",
            f"progress-only Bash heartbeat command observed; avoid keepalive commands while waiting. command: {progress_heartbeats[0]}",
        )
    if repeated_wait_once:
        sample = "; ".join(f"{label} x{count}" for label, count in repeated_wait_once[:3])
        reporter.fail(
            "log.wait-once-loop",
            f"repeated wait_for_outputs.py --once audits observed while waiting; use one foreground wait instead. sample: {sample}",
        )
    elif wait_once_audits:
        reporter.pass_(
            "log.wait-once-audit",
            f"observed {len(wait_once_audits)} one-shot audit command(s) without repeated-label loops",
        )
    if repeated_missing_wait:
        sample = "; ".join(f"{label} x{count}" for label, count in repeated_missing_wait[:3])
        reporter.fail(
            "log.wait-missing-loop",
            f"repeated MISSING audit output observed; do not poll readiness with --once while a wait is still running. sample: {sample}",
        )
    expect_paper_editor = getattr(args, "expect_paper_editor", False)
    if "paper-analyzer" in actual_agents:
        reporter.pass_("log.paper-analyzer", "paper-analyzer was launched or ran")
    elif args.expect_paper_analyzer:
        reporter.fail("log.paper-analyzer", "paper-analyzer was not actually launched or run")
    elif not expect_paper_editor:
        reporter.warn("log.paper-analyzer", "paper-analyzer was not actually launched or run")

    if "paper-editor" in actual_agents:
        reporter.pass_("log.paper-editor", "paper-editor was launched or ran")
    elif expect_paper_editor:
        reporter.fail("log.paper-editor", "paper-editor was not actually launched or run")

    if "Agent" in signals.tool_names or actual_agents:
        reporter.pass_("log.agent", "agent/subagent tool activity appears in logs")
    else:
        reporter.warn("log.agent", "no agent/subagent tool activity observed in logs")

    if any(path.endswith("deep_analysis.md") for path in signals.read_paths) or any(
        re.search(r"\b(cat|sed|awk|head|tail|less|more)\b.*deep_analysis\.md", command)
        for command in signals.bash_commands
    ):
        reporter.warn("log.deep-analysis-read", "main session actually read deep_analysis.md; inspect ownership/context")

    if re.search(r"/skill:(idea-landscape|idea-novelty|idea-feasibility|research-proposal)", joined):
        reporter.warn("log.legacy-skill-syntax", "legacy /skill: syntax appeared in logs")

    schedule_wakeup = "ScheduleWakeup" in signals.tool_names
    waiting_text = "\n".join(signals.assistant_texts + signals.result_texts)
    waiting_result = bool(re.search(r"正在等待|waiting on background|waiting for .*subagent|waiting for .*agent", waiting_text, re.I))
    task_toolsearch = any("TaskGet" in query or "TaskOutput" in query for query in signals.toolsearch_queries)
    forbid_task_tools = getattr(args, "forbid_task_tools", False)
    if getattr(args, "fail_api_400", False) and signals.api_400:
        reporter.fail("log.api-400", "Claude Code returned API Error 400")
    if getattr(args, "forbid_schedule_wakeup", False):
        if schedule_wakeup:
            reporter.fail("log.schedule-wakeup", "ScheduleWakeup was actually called in a non-interactive smoke log")
        if signals.background_wind_down:
            reporter.fail("log.background-wind-down", "print mode stopped while a background agent was still running")
        if waiting_result:
            reporter.fail("log.interim-result", "run ended with an interim waiting/progress message")
        if signals.api_400:
            reporter.fail("log.api-400", "Claude Code returned API Error 400 during non-interactive smoke")
        if signals.skill_disabled:
            reporter.fail("log.skill-disabled", "skill invocation was blocked by disable-model-invocation")
        if signals.async_agent_launched:
            reporter.fail("log.agent-async-in-print", "Agent launched asynchronously during claude -p smoke")
        if task_toolsearch:
            reporter.fail("log.task-toolsearch", "main session tried to load TaskGet/TaskOutput in non-interactive smoke")
    else:
        if schedule_wakeup:
            reporter.warn("log.schedule-wakeup", "ScheduleWakeup was actually called; OK only for interactive runs")
    if forbid_task_tools:
        if task_toolsearch:
            reporter.fail("log.task-toolsearch", "main session tried to load TaskGet/TaskOutput")
        if signals.api_400:
            reporter.fail("log.api-400", "Claude Code returned API Error 400")


def check_postrun(args: argparse.Namespace, reporter: Reporter) -> None:
    survey_dir = Path(args.survey_dir).resolve()
    if not survey_dir.exists():
        reporter.fail("postrun.survey-dir", "survey output directory does not exist", survey_dir)
        check_logs(args, reporter)
        return
    reporter.pass_("postrun.survey-dir", "survey output directory exists", survey_dir)

    reports = {
        "landscape": survey_dir / "landscape-report.md",
        "novelty": survey_dir / "novelty-report.md",
        "feasibility": survey_dir / "feasibility-report.md",
    }
    expected_report = reports.get(args.stage)
    report_ok = False
    if expected_report is not None:
        if expected_report.exists() and expected_report.stat().st_size > 0:
            reporter.pass_("postrun.report", f"{args.stage} report exists", expected_report)
            report_ok = True
        else:
            reporter.fail("postrun.report", f"{args.stage} report is missing or empty", expected_report)

    smoke_failure = survey_dir / "smoke-failure.md"
    if smoke_failure.exists():
        text = read_text(smoke_failure)
        if report_ok and re.search(r"\bRESOLVED\b", text):
            reporter.warn(
                "postrun.resolved-smoke-failure",
                "resolved smoke-failure marker remains; archive it before the next staged run",
                smoke_failure,
            )
        elif report_ok:
            reporter.fail(
                "postrun.smoke-failure",
                "smoke-failure marker exists alongside a successful report; inspect mixed run state",
                smoke_failure,
            )
        else:
            reporter.warn("postrun.smoke-failure", "smoke-failure marker exists", smoke_failure)

    if args.stage == "proposal":
        check_proposal_outputs(args, reporter)

    deep_paths = sorted(survey_dir.glob("literature-deep/paper_*/deep_analysis.md"))
    card_paths = sorted(survey_dir.glob("literature-deep/paper_*/paper_card.json"))
    if len(deep_paths) < args.min_deep_analyses:
        reporter.fail(
            "postrun.deep-analysis-count",
            f"expected at least {args.min_deep_analyses} deep analyses, found {len(deep_paths)}",
            survey_dir / "literature-deep",
        )
    else:
        reporter.pass_("postrun.deep-analysis-count", f"found {len(deep_paths)} deep analyses", survey_dir / "literature-deep")

    if len(card_paths) < args.min_paper_cards:
        reporter.fail(
            "postrun.card-count",
            f"expected at least {args.min_paper_cards} paper cards, found {len(card_paths)}",
            survey_dir / "literature-deep",
        )
    else:
        reporter.pass_("postrun.card-count", f"found {len(card_paths)} paper cards", survey_dir / "literature-deep")
    for path in card_paths:
        validate_card(path, reporter)

    missing_cards = []
    for deep_path in deep_paths:
        card_path = deep_path.parent / "paper_card.json"
        if not card_path.exists():
            missing_cards.append(card_path)
    if missing_cards:
        for path in missing_cards[:10]:
            reporter.fail("postrun.card-missing-for-deep", "deep_analysis.md exists without paper_card.json", path)
        if len(missing_cards) > 10:
            reporter.fail("postrun.card-missing-for-deep", f"{len(missing_cards) - 10} additional missing cards omitted")
    elif deep_paths:
        reporter.pass_("postrun.progressive-disclosure", "every deep_analysis.md has a paper_card.json")

    check_logs(args, reporter)


def extract_cite_keys(text: str) -> set[str]:
    keys: set[str] = set()
    for match in re.finditer(r"\\cite[a-zA-Z]*\*?\s*(?:\[[^\]]*\]){0,2}\s*\{([^}]+)\}", text):
        for key in match.group(1).split(","):
            stripped = key.strip()
            if stripped:
                keys.add(stripped)
    return keys


def check_proposal_outputs(args: argparse.Namespace, reporter: Reporter) -> None:
    proposal_dir = Path(args.proposal_dir).resolve()
    if not proposal_dir.exists():
        reporter.fail("proposal.dir", "proposal output directory does not exist", proposal_dir)
        return
    reporter.pass_("proposal.dir", "proposal output directory exists", proposal_dir)

    required = (
        proposal_dir / "main.tex",
        proposal_dir / "references.bib",
        proposal_dir / "bib_index.json",
    )
    for path in required:
        if path.exists() and path.stat().st_size > 0:
            reporter.pass_("proposal.required", f"{path.name} exists", path)
        else:
            reporter.fail("proposal.required", f"{path.name} is missing or empty", path)

    body_paths = sorted((proposal_dir / "body").glob("*.tex"))
    if len(body_paths) < args.min_proposal_body_files:
        reporter.fail(
            "proposal.body-count",
            f"expected at least {args.min_proposal_body_files} body tex files, found {len(body_paths)}",
            proposal_dir / "body",
        )
    else:
        reporter.pass_("proposal.body-count", f"found {len(body_paths)} body tex files", proposal_dir / "body")

    bib_index_path = proposal_dir / "bib_index.json"
    bib_index = load_json(bib_index_path, reporter) if bib_index_path.exists() else None

    tex_paths = [proposal_dir / "main.tex", *body_paths]
    placeholder_hits = []
    cite_keys: set[str] = set()
    for path in tex_paths:
        if not path.exists():
            continue
        text = read_text(path)
        if "<<" in text:
            placeholder_hits.append(path)
        cite_keys.update(extract_cite_keys(text))
    if placeholder_hits:
        for path in placeholder_hits[:10]:
            reporter.fail("proposal.placeholder", "unsubstituted <<...>> placeholder remains", path)
    elif tex_paths:
        reporter.pass_("proposal.placeholder", "no <<...>> placeholders found in proposal tex")

    if isinstance(bib_index, dict):
        missing = sorted(key for key in cite_keys if key not in bib_index)
        if missing:
            reporter.fail(
                "proposal.citations",
                f"{len(missing)} cite keys are absent from bib_index.json: {', '.join(missing[:8])}",
                bib_index_path,
            )
        elif cite_keys:
            reporter.pass_("proposal.citations", f"all {len(cite_keys)} cite keys exist in bib_index.json", bib_index_path)
        else:
            reporter.warn("proposal.citations", "no cite keys found in proposal tex", proposal_dir)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Claude Code migration checks for idea-survey.")
    parser.add_argument("--json-out", type=Path, help="Write findings as JSON.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_static = sub.add_parser("static", help="Check migrated .claude skills/agents.")
    p_static.add_argument("--json-out", type=Path, help="Write findings as JSON.")
    p_static.add_argument("--root", default=".", help="Repository root.")
    p_static.add_argument("--allow-missing-claude", action="store_true", help="Warn instead of fail when .claude is absent.")
    p_static.set_defaults(func=check_static)

    p_fixture = sub.add_parser("fixture", help="Validate the small Kimi output fixture.")
    p_fixture.add_argument("--json-out", type=Path, help="Write findings as JSON.")
    p_fixture.add_argument("--fixture", default="tools/fixtures/kimi-idea-survey-sample", help="Fixture directory.")
    p_fixture.set_defaults(func=check_fixture)

    p_postrun = sub.add_parser("postrun", help="Validate a real Claude Code survey run output.")
    p_postrun.add_argument("--json-out", type=Path, help="Write findings as JSON.")
    p_postrun.add_argument("--survey-dir", default="idea-survey", help="Survey output directory.")
    p_postrun.add_argument("--stage", choices=("landscape", "novelty", "feasibility", "proposal"), default="landscape")
    p_postrun.add_argument("--min-paper-cards", type=int, default=1)
    p_postrun.add_argument("--min-deep-analyses", type=int, default=1)
    p_postrun.add_argument("--proposal-dir", default="proposal", help="Proposal output directory for --stage proposal.")
    p_postrun.add_argument("--min-proposal-body-files", type=int, default=1)
    p_postrun.add_argument("--stream-log", help="Optional claude --output-format stream-json log.")
    p_postrun.add_argument("--debug-log", help="Optional claude --debug-file log.")
    p_postrun.add_argument("--expect-paper-analyzer", action="store_true")
    p_postrun.add_argument("--expect-paper-editor", action="store_true")
    p_postrun.add_argument("--forbid-schedule-wakeup", action="store_true", help="Fail if non-interactive logs use ScheduleWakeup/background wind-down.")
    p_postrun.add_argument("--forbid-task-tools", action="store_true", help="Fail if logs load dynamic TaskGet/TaskOutput tools or hit API 400.")
    p_postrun.add_argument("--fail-api-400", action="store_true", help="Fail if logs contain API Error 400, while permitting status-tool probes.")
    p_postrun.set_defaults(func=check_postrun)

    p_all = sub.add_parser("all", help="Run fixture, static, and optional postrun checks.")
    p_all.add_argument("--json-out", type=Path, help="Write findings as JSON.")
    p_all.add_argument("--root", default=".")
    p_all.add_argument("--fixture", default="tools/fixtures/kimi-idea-survey-sample")
    p_all.add_argument("--allow-missing-claude", action="store_true")
    p_all.add_argument("--survey-dir", default=None, help="Optional survey output directory for postrun checks.")
    p_all.add_argument("--stage", choices=("landscape", "novelty", "feasibility", "proposal"), default="landscape")
    p_all.add_argument("--proposal-dir", default="proposal")
    p_all.add_argument("--min-proposal-body-files", type=int, default=1)
    p_all.add_argument("--stream-log")
    p_all.add_argument("--debug-log")
    p_all.add_argument("--expect-paper-analyzer", action="store_true")
    p_all.add_argument("--expect-paper-editor", action="store_true")
    p_all.add_argument("--forbid-schedule-wakeup", action="store_true")
    p_all.add_argument("--forbid-task-tools", action="store_true")
    p_all.add_argument("--fail-api-400", action="store_true")
    p_all.set_defaults(func=check_all)
    return parser


def check_all(args: argparse.Namespace, reporter: Reporter) -> None:
    check_fixture(argparse.Namespace(fixture=args.fixture), reporter)
    check_static(
        argparse.Namespace(root=args.root, allow_missing_claude=args.allow_missing_claude),
        reporter,
    )
    if args.survey_dir:
        check_postrun(
            argparse.Namespace(
                survey_dir=args.survey_dir,
                stage=args.stage,
                min_paper_cards=1,
                min_deep_analyses=1,
                proposal_dir=args.proposal_dir,
                min_proposal_body_files=args.min_proposal_body_files,
                stream_log=args.stream_log,
                debug_log=args.debug_log,
                expect_paper_analyzer=args.expect_paper_analyzer,
                expect_paper_editor=args.expect_paper_editor,
                forbid_schedule_wakeup=args.forbid_schedule_wakeup,
                forbid_task_tools=args.forbid_task_tools,
                fail_api_400=args.fail_api_400,
            ),
            reporter,
        )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    reporter = Reporter()
    args.func(args, reporter)
    reporter.print_text()
    if args.json_out:
        reporter.write_json(args.json_out)
    return 1 if reporter.failed else 0


if __name__ == "__main__":
    sys.exit(main())
