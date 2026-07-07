# Idea Survey Pipeline Claude Code Contract

This project is the Claude Code port of the idea-survey research pipeline. The
main thread is an orchestrator, not a paper reader or report writer.

## Non-Negotiable Boundaries

- The main thread may orchestrate the run: execute shell commands, call Python
  tools in `tools/`, launch subagents, create small JSON/CSV handoff files, and
  check file existence, sizes, JSON validity, and grep-level invariants.
- The main thread must not read or summarize `deep_analysis.md`.
- The main thread must not read PDFs, rendered page images, paper figures, or
  `figure_manifest.json` for intellectual analysis.
- The main thread must not write synthesis prose, route descriptions, novelty
  verdicts, feasibility judgments, proposal sections, figure captions, or
  BibTeX entries from memory.
- The main thread may read `paper_card.json`; this is the progressive-disclosure
  layer designed for orchestration and report handoff.
- If a subagent fails, times out, or produces an invalid file, retry or surface
  the precise failure. Do not fall back to main-thread paper analysis.
- Do not use `ToolSearch`, `TaskGet`, `TaskOutput`, `TaskList`, or `TaskStop`
  for survey orchestration. Under some cc-switch providers these dynamic task
  tools can trigger API 400 failures. Use Claude Code's Agent completion notifications
  plus filesystem audits of expected output paths.
- Exception: if a smoke prompt explicitly enables experimental status-tool
  mode, task status tools may be used only for completion/state checks, never
  to read, summarize, or replace subagent output content. If that path is
  unavailable or returns an API error, stop with the stage failure marker.
- Do not micro-poll subagent outputs with repeated one-line `test -s` Bash
  calls. For long waits, use one blocking
  `python3 tools/wait_for_outputs.py --timeout 3600 --interval 5 ...` command,
  then audit the expected files mechanically with `--once`. Do not start
  one-second audit loops while a wait command is still running in the
  background.
- Do not run progress-only Bash heartbeats while waiting for subagents, such as
  `echo "."`, `echo "still running"`, `printf "."`, `date`, or similar
  keepalive commands. Repeated progress-only commands are a protocol failure.
  Smoke runners block direct Bash `echo`, `printf`, and `date` calls. Either
  wait for the Claude Code Agent completion notification, run one foreground
  `wait_for_outputs.py` command, or stop with `idea-survey/smoke-failure.md`.
- Runtime scratch files, temporary scripts, downloaded metadata, and transient
  parsing helpers must stay under `idea-survey/.tmp/`, the assigned paper work
  directory, or `tmp/`. Do not write run-specific helper scripts into `tools/`
  or other source-controlled project directories.
- Resolve the project root at runtime with `pwd -P` and treat that directory as
  the only valid workspace root. When launching subagents, include absolute
  input and output paths under that root. Writing `idea-survey/`, `proposal/`,
  or smoke artifacts to a parent directory or sibling directory is a protocol
  failure, even if a later retry writes the correct file.
- Never delete, recreate, or "clean" `idea-survey/` during downstream stages.
  `idea-novelty`, `idea-feasibility`, and `research-proposal` must preserve and
  reuse upstream reports, `literature-deep/`, and `paper_card.json` files. If
  the upstream state is missing or invalid, stop with a precise error instead
  of removing anything.

## Core Runtime Shape

- Use `.claude/skills/idea-landscape`, `.claude/skills/idea-novelty`,
  `.claude/skills/idea-feasibility`, and `.claude/skills/research-proposal` as
  the four primary user-invoked workflows.
- Use `.claude/agents/paper-analyzer.md` for one-paper deep analysis, vision
  manifest extraction, and paper-card distillation.
- Use `.claude/agents/paper-editor.md` for search synthesis, report writing,
  proposal drafting, and audit tasks that must stay outside the main context.
- Keep `model: inherit` on project agents so cc-switch or the active Claude Code
  model selection controls the runtime provider.

## Fan-Out Discipline

- Fan out independent evidence shards, not final verdicts.
- Each `paper-analyzer` task handles one paper or one vision manifest and writes
  only its assigned output path.
- Respect the hard caps from the invoked skill:
  `DEEP_ANALYZE_CONCURRENCY = 4`, `VISION_PARSE_CONCURRENCY = 4`, and
  `SUBAGENT_TIMEOUT = 3600`.
- Merge and audit results mechanically before any report-writing subagent runs.
- Treat `tools/` as source code owned by the project. During a survey run,
  subagents may execute existing tools but must not create or rewrite files
  there unless the user explicitly asks for a code change.

## Testing

- Before a real smoke run, use `python3 tools/cc_migration_monitor.py static`.
- After a real smoke run, use `python3 tools/cc_migration_monitor.py postrun`.
- The root `idea-survey/` directory should be absent only before a clean
  `idea-landscape` smoke run. Downstream smoke runs require the upstream
  `idea-survey/` state and must never delete it.
