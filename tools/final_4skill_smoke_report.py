#!/usr/bin/env python3
"""Summarize and validate a completed four-skill final smoke run.

This script is intentionally file-oriented. It does not call Claude Code and it
does not read deep_analysis.md contents; it only checks that the migrated
skills produced the expected reports, paper cards, and proposal artifacts.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REQUIRED_REPORTS = (
    ("landscape", "idea-survey/landscape-report.md"),
    ("novelty", "idea-survey/novelty-report.md"),
    ("feasibility", "idea-survey/feasibility-report.md"),
)

CARD_REQUIRED_KEYS = (
    "schema_version",
    "paper_key",
    "metadata",
    "one_line_thesis",
    "core_claims",
    "technical_route",
    "novelty_signals",
    "feasibility_signals",
    "provenance",
)


@dataclass
class Check:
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


class Report:
    def __init__(self) -> None:
        self.checks: list[Check] = []

    def pass_(self, code: str, message: str, path: Path | str | None = None) -> None:
        self.checks.append(Check("PASS", code, message, str(path) if path else None))

    def warn(self, code: str, message: str, path: Path | str | None = None) -> None:
        self.checks.append(Check("WARN", code, message, str(path) if path else None))

    def fail(self, code: str, message: str, path: Path | str | None = None) -> None:
        self.checks.append(Check("FAIL", code, message, str(path) if path else None))

    @property
    def ok(self) -> bool:
        return not any(check.level == "FAIL" for check in self.checks)

    def print_text(self) -> None:
        order = {"FAIL": 0, "WARN": 1, "PASS": 2}
        for check in sorted(self.checks, key=lambda c: (order[c.level], c.code, c.path or "")):
            suffix = f" [{check.path}]" if check.path else ""
            print(f"{check.level} {check.code}: {check.message}{suffix}")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def nonempty(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0


def find_latest_proposal_dir(workspace: Path) -> Path | None:
    candidates: list[Path] = []
    root_proposal = workspace / "proposal"
    if nonempty(root_proposal / "main.tex"):
        candidates.append(root_proposal)
    smoke_root = workspace / "tmp" / "claude-migration-smoke"
    if smoke_root.exists():
        candidates.extend(path.parent for path in smoke_root.glob("*-proposal/proposal/main.tex") if nonempty(path))
    if not candidates:
        return None
    return max(candidates, key=lambda path: (path / "main.tex").stat().st_mtime)


def count_and_validate_cards(workspace: Path, report: Report) -> tuple[int, int]:
    literature_dir = workspace / "idea-survey" / "literature-deep"
    if not literature_dir.exists():
        report.fail("literature-deep.missing", "literature-deep directory is missing", literature_dir)
        return 0, 0

    cards = sorted(literature_dir.glob("paper_*/paper_card.json"))
    deep_analyses = sorted(literature_dir.glob("paper_*/deep_analysis.md"))
    report.pass_("paper-card.count", f"found {len(cards)} paper cards", literature_dir)
    report.pass_("deep-analysis.count", f"found {len(deep_analyses)} deep analyses", literature_dir)

    for card_path in cards:
        try:
            card = read_json(card_path)
        except Exception as exc:  # noqa: BLE001 - user-facing validation script
            report.fail("paper-card.json", f"cannot parse card JSON: {exc}", card_path)
            continue
        missing = [key for key in CARD_REQUIRED_KEYS if key not in card]
        if missing:
            report.fail("paper-card.schema", f"missing required keys: {', '.join(missing)}", card_path)
        else:
            title = card.get("metadata", {}).get("title") or card.get("paper_key") or card_path.parent.name
            report.pass_("paper-card.schema", f"card schema looks usable: {title}", card_path)

    for analysis_path in deep_analyses:
        sibling_card = analysis_path.with_name("paper_card.json")
        if not nonempty(sibling_card):
            report.fail("deep-analysis.card-sibling", "deep_analysis.md has no nonempty sibling paper_card.json", analysis_path)

    return len(cards), len(deep_analyses)


def validate_reports(workspace: Path, report: Report) -> None:
    for stage, rel_path in REQUIRED_REPORTS:
        path = workspace / rel_path
        if nonempty(path):
            report.pass_(f"{stage}.report", "stage report exists", path)
        else:
            report.fail(f"{stage}.report", "stage report is missing or empty", path)


def validate_proposal(workspace: Path, proposal_dir: Path | None, report: Report) -> Path | None:
    if proposal_dir is None:
        proposal_dir = find_latest_proposal_dir(workspace)
    if proposal_dir is None:
        report.fail("proposal.dir", "could not locate proposal output directory")
        return None
    if not proposal_dir.is_absolute():
        proposal_dir = workspace / proposal_dir

    main_tex = proposal_dir / "main.tex"
    if nonempty(main_tex):
        report.pass_("proposal.main-tex", "main.tex exists", main_tex)
    else:
        report.fail("proposal.main-tex", "main.tex is missing or empty", main_tex)

    body_files = sorted((proposal_dir / "body").glob("*.tex"))
    if body_files:
        report.pass_("proposal.body", f"found {len(body_files)} body .tex files", proposal_dir / "body")
    else:
        report.fail("proposal.body", "no body .tex files found", proposal_dir / "body")

    for rel in ("references.bib", "bib_index.json"):
        path = proposal_dir / rel
        if nonempty(path):
            report.pass_(f"proposal.{rel}", f"{rel} exists", path)
        else:
            report.fail(f"proposal.{rel}", f"{rel} is missing or empty", path)

    bib_index_path = proposal_dir / "bib_index.json"
    bib_keys: set[str] = set()
    if nonempty(bib_index_path):
        try:
            index = read_json(bib_index_path)
            if isinstance(index, dict):
                bib_keys = set(index.keys())
            report.pass_("proposal.bib-index-json", f"bib_index.json parses with {len(bib_keys)} keys", bib_index_path)
        except Exception as exc:  # noqa: BLE001
            report.fail("proposal.bib-index-json", f"bib_index.json does not parse: {exc}", bib_index_path)

    tex_paths = [path for path in [main_tex, *body_files] if nonempty(path)]
    if tex_paths:
        tex_texts = [(path, path.read_text(encoding="utf-8", errors="replace")) for path in tex_paths]
        combined_text = "\n".join(text for _, text in tex_texts)
        placeholders = sorted(set(re.findall(r"<<[^>\n]+>>", combined_text)))
        if placeholders:
            report.fail(
                "proposal.placeholders",
                f"unresolved placeholders remain: {', '.join(placeholders[:5])}",
                proposal_dir,
            )
        else:
            report.pass_("proposal.placeholders", "no <<...>> placeholders in main/body tex files", proposal_dir)

        cite_keys = sorted(set(re.findall(r"\\(?:cite|parencite|textcite|autocite|citep|citet)\{([^}]+)\}", combined_text)))
        flat_cite_keys = sorted({key.strip() for group in cite_keys for key in group.split(",") if key.strip()})
        missing_cites = [key for key in flat_cite_keys if bib_keys and key not in bib_keys]
        if missing_cites:
            report.fail("proposal.citations", f"cite keys missing from bib_index.json: {', '.join(missing_cites[:10])}", proposal_dir)
        else:
            report.pass_("proposal.citations", f"all {len(flat_cite_keys)} cite keys are indexed", proposal_dir)

    return proposal_dir


def collect_monitor_findings(workspace: Path, report: Report) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    smoke_root = workspace / "tmp" / "claude-migration-smoke"
    if not smoke_root.exists():
        report.warn("logs.missing", "tmp/claude-migration-smoke does not exist", smoke_root)
        return findings
    finding_paths = sorted(smoke_root.glob("*/findings.json"), key=lambda p: p.stat().st_mtime)
    if not finding_paths:
        report.warn("logs.findings", "no per-stage findings.json files found", smoke_root)
        return findings
    report.pass_("logs.findings", f"found {len(finding_paths)} per-stage findings files", smoke_root)
    for path in finding_paths[-8:]:
        try:
            payload = read_json(path)
        except Exception as exc:  # noqa: BLE001
            report.warn("logs.findings-json", f"cannot parse findings.json: {exc}", path)
            continue
        if not payload.get("ok", False):
            report.fail("logs.stage-monitor", "a per-stage monitor reported failures", path)
        findings.append({"path": str(path), "ok": bool(payload.get("ok", False))})
    return findings


def validate_workspace_containment(workspace: Path, round_dir: Path | None, report: Report) -> None:
    if round_dir is None:
        report.warn("workspace.containment", "round directory not provided; skipping parent-directory leak check")
        return
    round_dir = round_dir.resolve()
    workspace = workspace.resolve()
    if workspace.parent != round_dir:
        report.warn("workspace.containment", "workspace is not an immediate child of round directory", workspace)

    leaked = []
    for name in ("idea-survey", "proposal"):
        candidate = round_dir / name
        if candidate.exists():
            leaked.append(candidate)
    if leaked:
        for path in leaked:
            report.fail("workspace.leak", "output directory exists outside workspace", path)
    else:
        report.pass_("workspace.containment", "no idea-survey/proposal outputs leaked outside workspace", round_dir)


def write_outputs(
    report: Report,
    workspace: Path,
    round_dir: Path | None,
    proposal_dir: Path | None,
    monitor_findings: list[dict[str, Any]],
    json_out: Path | None,
    md_out: Path | None,
) -> None:
    payload = {
        "ok": report.ok,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "workspace": str(workspace),
        "round_dir": str(round_dir) if round_dir else None,
        "proposal_dir": str(proposal_dir) if proposal_dir else None,
        "checks": [check.as_dict() for check in report.checks],
        "monitor_findings": monitor_findings,
    }
    if json_out:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if md_out:
        md_out.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Final Four-Skill Smoke Report",
            "",
            f"- Status: {'PASS' if report.ok else 'FAIL'}",
            f"- Workspace: `{workspace}`",
            f"- Round dir: `{round_dir}`" if round_dir else "- Round dir: not provided",
            f"- Proposal dir: `{proposal_dir}`" if proposal_dir else "- Proposal dir: not found",
            "",
            "## Checks",
            "",
        ]
        for check in report.checks:
            suffix = f" — `{check.path}`" if check.path else ""
            lines.append(f"- **{check.level}** `{check.code}`: {check.message}{suffix}")
        md_out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", default=".", help="Workspace root to inspect. Default: current directory.")
    parser.add_argument("--round-dir", default=None, help="Final smoke round directory for workspace containment checks.")
    parser.add_argument("--proposal-dir", default="auto", help="Proposal output dir, or 'auto'. Default: auto.")
    parser.add_argument("--min-paper-cards", type=int, default=1, help="Minimum paper_card.json count. Default: 1.")
    parser.add_argument("--min-deep-analyses", type=int, default=1, help="Minimum deep_analysis.md count. Default: 1.")
    parser.add_argument("--json-out", default=None, help="Optional JSON report path.")
    parser.add_argument("--md-out", default=None, help="Optional Markdown report path.")
    args = parser.parse_args()

    workspace = Path(args.workspace).resolve()
    report = Report()
    if not workspace.exists():
        report.fail("workspace.exists", "workspace does not exist", workspace)
        report.print_text()
        return 1

    round_dir = Path(args.round_dir).resolve() if args.round_dir else None
    validate_workspace_containment(workspace, round_dir, report)
    validate_reports(workspace, report)
    card_count, deep_count = count_and_validate_cards(workspace, report)
    if card_count < args.min_paper_cards:
        report.fail("paper-card.min-count", f"expected at least {args.min_paper_cards} paper cards, found {card_count}")
    if deep_count < args.min_deep_analyses:
        report.fail("deep-analysis.min-count", f"expected at least {args.min_deep_analyses} deep analyses, found {deep_count}")

    proposal_arg = None if args.proposal_dir == "auto" else Path(args.proposal_dir)
    proposal_dir = validate_proposal(workspace, proposal_arg, report)
    monitor_findings = collect_monitor_findings(workspace, report)

    json_out = Path(args.json_out).resolve() if args.json_out else None
    md_out = Path(args.md_out).resolve() if args.md_out else None
    write_outputs(report, workspace, round_dir, proposal_dir, monitor_findings, json_out, md_out)
    report.print_text()
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
