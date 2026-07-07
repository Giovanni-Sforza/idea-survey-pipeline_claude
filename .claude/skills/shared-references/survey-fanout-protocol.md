# Survey Fan-Out Protocol

This protocol is shared by `idea-landscape`, `idea-novelty`, and
`idea-feasibility`.

## Purpose

Fan-out exists to isolate independent evidence work. It is for breadth and
context isolation, not for outsourcing final judgment.

## Rules

1. Fan out search shards, vision manifests, per-paper deep analysis, and
   paper-card distillation.
2. Do not fan out final verdicts. The final synthesis/report step must make one
   coherent judgment after mechanical merge and deduplication.
3. Each subagent receives one clearly bounded shard and one explicit output
   path.
4. A subagent may write only its assigned output path and any task-specific
   scratch files under its assigned paper/work directory, `idea-survey/.tmp/`,
   or `tmp/`.
5. The main thread queues work, respects concurrency caps, launches subagents,
   retries failed shards, and validates files mechanically.
6. The main thread must not read `deep_analysis.md`, figures, page images, PDFs,
   or `figure_manifest.json` for intellectual analysis.
7. The main thread may read `paper_card.json` and small structured JSON files.
8. If a shard fails, retry the shard or report the exact failure; do not replace
   the shard with main-thread analysis.
9. `tools/` is project source code. Survey runs may execute existing tools but
   must not create or modify run-specific helper scripts there.
10. Do not micro-poll subagent outputs by repeatedly calling `test -s` in
    separate Bash tool calls. Use `python3 tools/wait_for_outputs.py` for a
    single foreground wait with a clear timeout and a short heartbeat interval.
    Use `--once` only after the wait has completed; do not run one-second audit
    loops while a wait command is still running in the background.
11. Do not run progress-only Bash heartbeats while waiting for subagents, such
    as `echo "."`, `echo "still running"`, `printf "."`, `date`, or similar
    keepalive commands. Repeated progress-only commands are a protocol failure.
    Smoke runners block direct Bash `echo`, `printf`, and `date` calls. Either
    wait for the Claude Code Agent completion notification, run one foreground
    `wait_for_outputs.py` command, or stop with `idea-survey/smoke-failure.md`.
12. Resolve `PROJECT_ROOT=$(pwd -P)` before dispatching subagents. Every
    subagent prompt must include absolute input and output paths under that
    project root. Writing `idea-survey/`, `proposal/`, or smoke artifacts to a
    parent/sibling directory is a protocol failure, even if a retry later writes
    the correct file.

## Concurrency Caps

- `DEEP_ANALYZE_CONCURRENCY = 4`
- `VISION_PARSE_CONCURRENCY = 4`
- `SUBAGENT_TIMEOUT = 3600`

These are hard caps. Do not exceed them even if Claude Code can launch more
background subagents.

## Claude Code Dispatch Wording

When launching subagents from a skill, use named Claude Code subagents:

```text
Launch the `paper-analyzer` subagent in the background for this one paper.
Prompt: ...
Expected output path: ...
```

or:

```text
Launch the `paper-editor` subagent in the background for this synthesis step.
Prompt: ...
Expected output path: ...
```

Collect only the subagent's completion status and expected output files in the
main thread. Let downstream subagents read the large files when needed.
