# Idea Survey Pipeline — Self-Contained Package

A **self-contained, portable** toolkit for AI-assisted research **idea validation** and **literature survey**, now ported to **Claude Code** for the four core survey stages. The project grew out of [ARIS (Auto-Research-In-Sleep)](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep), but the maintained runtime is now the Claude Code project-local skill package in `.claude/`. The survey pipeline, deep-analysis workflow, paper-card layer, and proposal generator are original work. The package runs as project-local Claude Code *Skills* that orchestrate specialized *subagents*. The domain emphasis is theoretical / phenomenological physics — especially HEP × heavy-ion × deep-learning crossover — but the three `idea-*` survey skills work for general ML / LLM topics too.

Use this package to:

- **Map** a vague research inspiration onto the literature landscape (`idea-landscape`)
- **Verify** whether a concrete direction is novel, claim by claim (`idea-novelty`)
- **Assess** whether an idea is technically feasible before investing months (`idea-feasibility`)
- **Assemble** an evidence-grounded proposal pack and LaTeX draft from the completed survey (`research-proposal`)

> **Claude Code primary path — invoke long skills explicitly.** The four core survey skills live under `.claude/skills/` and should be called by name, e.g. `/idea-landscape "..."`. The legacy Kimi runtime package has been removed from the maintained distribution.

> **Recommended model split.** Use inexpensive / high-throughput routed models for breadth-oriented batch work: literature search, downloading, paper-card generation, first-pass novelty checks, feasibility evidence tables, and cached `literature-deep/` assets. Use the strongest model you can justify for the final intellectual synthesis: deciding the real claim, choosing what to omit, writing the proposal narrative, and polishing the final argument. Skills can enforce workflow and evidence discipline, but they do not compensate for a weak base model at the final writing stage.

---

## What's Inside

The Claude Code port currently exposes the **4 core survey Skills**, **2 core subagents**, and the existing survey / paper-analysis templates and tools. The legacy Kimi package and old registration files have been removed from the maintained distribution; ARIS remains credited as the project this work grew out of (see [Relationship to ARIS](#relationship-to-aris)).

The maintained skills are:

| Skill | Group | Purpose | Input |
|-------|-------|---------|-------|
| `idea-landscape` | survey (stage 1) | Decompose a fuzzy inspiration into hypotheses, search literature, identify technical routes and gaps | A vague idea or direction |
| `idea-novelty` | survey (stage 2) | Extract claims, search for competition, deep claim-by-claim novelty assessment | A concrete direction (often from stage 1) |
| `idea-feasibility` | survey (stage 3) | Evaluate key assumptions, find supporting / contradicting evidence, suggest an MVP experiment | A direction that passed the novelty check |
| `research-proposal` | survey (stage 4) | Read all three upstream reports as ground truth, assemble a proposal material pack and LaTeX draft with embedded figures, equations, and a verified bibliography | A completed three-stage survey |

### The survey pipeline (project start → proposal)

```
┌─────────────────┐     ┌──────────────────┐     ┌──────────────────┐     ┌──────────────────┐
│  idea-landscape │ ──→ │   idea-novelty   │ ──→ │ idea-feasibility │ ──→ │ research-proposal│
└─────────────────┘     └──────────────────┘     └──────────────────┘     └──────────────────┘
   ↺ Step 4.6           ↺ Step 4.6              ↺ Step 4.6
   loop expansion       loop expansion          loop expansion
```

Each `idea-*` skill internally runs a one-shot **loop expansion** (Step 4.6) after round-1 deep reading: round-1 cards seed a second round of citation-graph + precise-term search, capped at `deep-analyze-max × expand-budget-factor` NEW papers. See [Loop Expansion](#loop-expansion-step-46).

---

## Directory Layout

```
.
├── README.md                          # This file
├── LICENSE                            # MIT (this project) + upstream ARIS credit
├── requirements.txt                   # Python dependencies
├── CLAUDE.md                          # Claude Code contract: main thread orchestrates only
├── .claude/
│   ├── agents/                        # Claude Code native subagents for the survey pipeline
│   │   ├── paper-analyzer.md          # Per-paper deep analysis / paper-card distillation
│   │   └── paper-editor.md            # Search synthesis / report writing / proposal drafting
│   └── skills/                        # Claude Code primary path for the four core survey skills
│       ├── idea-landscape/SKILL.md
│       ├── idea-novelty/SKILL.md
│       ├── idea-feasibility/SKILL.md
│       ├── research-proposal/SKILL.md
│       └── shared-references/         # Fan-out, paper-card, language, citation, writing contracts
├── tools/                             # Python tools (see Tool Reference) + migration checks
└── templates/                         # Survey / paper-analysis templates
```

---

## Requirements & Installation

### Step 0 — install Claude Code

The four core survey Skills run inside **Claude Code** as project-local skills and subagents. Install or update Claude Code first:

```bash
claude --version
claude update
```

Launch Claude Code from the repository root so it can discover `.claude/skills/`, `.claude/agents/`, and `CLAUDE.md`. If you use cc-switch or another model router, keep the project agents on `model: inherit` so the active provider/model selection is inherited.

### Python & system packages

**Python ≥ 3.9.** The literature fetchers (arXiv, Semantic Scholar, BibTeX) use only the standard library, so a metadata-only run needs no third-party packages. The packages below are imported lazily by the tools that need them.

```bash
# Baseline — covers the common path (figures + vision/legacy PDF)
pip install -r requirements.txt
# ...or explicitly:
pip install Pillow PyMuPDF

# Optional, per source / backend
pip install pdf2image            # fallback for image preprocessing (needs poppler)
pip install exa-py               # Exa web-search source
pip install deepxiv              # DeepXiv source (CLI)

# Optional, heavy — full-fidelity non-arXiv PDF parsing (skip on MacBook Air / CPU-only)
pip install -U "mineru[core]"    # ~5 GB weights on first run
pip install "pix2tex"            # equation-OCR fallback for the MinerU path
```

**System binaries** (for figure / PDF handling — install what your backend needs):

```bash
# Ubuntu / Debian
apt-get install ghostscript poppler-utils
apt-get install imagemagick        # optional fallback

# macOS
brew install ghostscript poppler
brew install imagemagick           # optional fallback
```

**LaTeX toolchain** — only for `research-proposal` with `compile: true`: `xelatex` + `biber` (TeX Live / MacTeX), plus `ctex` for Chinese-language proposals. Without them, pass `— compile: false`; the `.tex` source is always the primary deliverable.

| What you run | What to install |
|---|---|
| Metadata-only fetchers | nothing (stdlib only) |
| `idea-*` with `pdf-parser: vision` or `legacy` | `Pillow`, `PyMuPDF` |
| `idea-*` with `pdf-parser: full` (MinerU) | `mineru[core]` (+ optional `pix2tex`); GPU recommended |
| `research-proposal — compile: true` | `xelatex` + `biber` (+ `ctex` for zh) |

---

## Usage — Every Invocation in One Place

This is the single source of truth for how to run everything.

### Invocation syntax

```
/<skill-name> "free-text argument"  — param1: value1  — param2: value2
```

- The quoted free-text argument becomes `$ARGUMENTS` (the idea, topic, question, or run directory).
- Override any parameter inline with the **em-dash** form `— param: value` (em-dash `—`, *not* hyphen `-`). Chain as many as you like.
- **Always invoke long survey skills explicitly.** Do not rely on keyword triggering for multi-hour workflows.

### Global parameter (all skills)

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `language` | `zh` / `en` / `auto` | `auto` | Output language. `auto` detects from the user message or `CLAUDE.md`; `zh` forces Chinese; `en` forces English. Paper titles, venues, BibTeX, and file paths stay English regardless. Protocol: [`.claude/skills/shared-references/output-language.md`](.claude/skills/shared-references/output-language.md). |

### Pipeline at a glance

| Skill | Minimal call | Primary output |
|-------|--------------|----------------|
| `idea-landscape` | `/idea-landscape "fuzzy idea"` | `idea-survey/landscape-report.md` |
| `idea-novelty` | `/idea-novelty "concrete direction"` | `idea-survey/novelty-report.md` |
| `idea-feasibility` | `/idea-feasibility "direction"` | `idea-survey/feasibility-report.md` |
| `research-proposal` | `/research-proposal "title" — language: zh` | `proposal/main.tex` draft (+ material pack / `main.pdf`) |

Stages 2–4 auto-load their upstream reports from `idea-survey/`, so run the survey stages in order.

### Practical workflow: cheap breadth, strong synthesis

For real projects, the recommended operating mode is a two-tier model strategy:

1. Run `idea-landscape`, `idea-novelty`, and `idea-feasibility` with a cheaper or routed high-throughput model. These stages are intentionally batch-heavy: they search broadly, fan out paper analysis, cache `paper_card.json`, and produce structured evidence. Their job is to collect and organize material, not to write the final argument.
2. Treat `idea-survey/landscape-report.md`, `idea-survey/novelty-report.md`, `idea-survey/feasibility-report.md`, and `idea-survey/literature-deep/**/paper_card.json` as the project evidence pack. Inspect the claims, competitors, failure modes, and bibliography before committing to a direction.
3. Switch to a stronger model for the last mile. If you use cc-switch or another router, change the active provider/model before this step. Either run `research-proposal` under that stronger model, or use its generated LaTeX project as a structured draft and ask the stronger model to rewrite the claim, narrative, and section logic.
4. Do not treat `research-proposal` output from a weak model as a final proposal. It is better understood as a source-grounded draft / material pack: useful for citations, figures, equations, and factual scaffolding, but still needing high-quality synthesis and human review.

---

### `idea-landscape` — map the terrain

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `deep-analyze-max` | int | `6` | Max **NEW** papers to deep-analyze in **round 1**. Already-analyzed papers (prior runs / upstream stages) are reused for free and do not count. |
| `loop` | `true` / `false` | `true` | Run [Step 4.6 Loop Expansion](#loop-expansion-step-46) after round 1. |
| `expand-budget-factor` | int | `2` | Total NEW deep-analysis budget across both rounds = `deep-analyze-max × expand-budget-factor`. Defaults → ≤ 6 in round 1, ≤ 6 in round 2 (hard total 12). `1` is equivalent to `loop: false`. |
| `tex-only` | `true` / `false` | `false` | Only select papers with an arXiv ID (TeX source). PDF-only papers are skipped, no PDF fallback. Useful when MinerU is unavailable. |
| `pdf-parser` | `auto` / `full` / `legacy` / `vision` | `auto` | PDF backend for non-arXiv papers. `auto` = MinerU if installed else `legacy`; `full` forces MinerU; `legacy` = PyMuPDF image-only; `vision` = local render + multimodal subagent. See [Non-arXiv PDF Parsing](#non-arxiv-pdf-parsing-three-backends). Use `vision` on a MacBook Air. |

```bash
# Default: round-1 cap 6, round-2 cap 6 (≤ 12 NEW papers)
/idea-landscape "Dynamic sparse attention for long-document LLMs"

# Analyze up to 10 in round 1; quick run with no loop; triple the budget
/idea-landscape "..." — deep-analyze-max: 10
/idea-landscape "..." — deep-analyze-max: 3 — loop: false
/idea-landscape "..." — expand-budget-factor: 3

# Force Chinese; skip PDF-only papers; vision PDF path (MacBook Air)
/idea-landscape "..." — language: zh
/idea-landscape "..." — tex-only: true
/idea-landscape "..." — pdf-parser: vision
```

### `idea-novelty` — check novelty

Auto-loads `idea-survey/landscape-report.md` for domain context and dedup. Same parameters as `idea-landscape`, with a higher default cap and a competitor-biased loop:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `deep-analyze-max` | int | `8` | Max NEW **competitive** papers to deep-analyze in round 1. Papers already analyzed upstream are reused and do not count. |
| `loop` | `true` / `false` | `true` | Loop expansion biased toward **competitor discovery** (citation hubs + named baselines mined from `core_claims` / `key_tables.what_compared`). |
| `expand-budget-factor` | int | `2` | Defaults → round-1 ≤ 8, round-2 ≤ 8 (total 16). |
| `tex-only` | `true` / `false` | `false` | As above. |
| `pdf-parser` | `auto` / `full` / `legacy` / `vision` | `auto` | As above. |

```bash
/idea-novelty "Gumbel-softmax gating for per-layer sparse attention selection"
/idea-novelty "..." — deep-analyze-max: 12
/idea-novelty "..." — deep-analyze-max: 4 — loop: false
/idea-novelty "..." — pdf-parser: vision
```

### `idea-feasibility` — assess feasibility

Auto-loads both upstream reports. Same parameters; its loop adds a **gap-driven** third signal:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `deep-analyze-max` | int | `6` | Max NEW **evidence** papers in round 1. Upstream papers reused for free. |
| `loop` | `true` / `false` | `true` | Loop expansion adds **gap-driven search** built from round-1 cards' `gap_signals`, `limitations_acknowledged`, `limitations_observed`, and `feasibility_signals.reported_failure_modes` — the most direct way to learn whether a failure mode recurs. |
| `expand-budget-factor` | int | `2` | Defaults → round-1 ≤ 6, round-2 ≤ 6 (total 12). |
| `tex-only` | `true` / `false` | `false` | As above. |
| `pdf-parser` | `auto` / `full` / `legacy` / `vision` | `auto` | As above. |

```bash
/idea-feasibility "Gumbel-softmax gating for per-layer sparse attention selection"
/idea-feasibility "..." — deep-analyze-max: 10
/idea-feasibility "..." — deep-analyze-max: 3 — loop: false
/idea-feasibility "..." — pdf-parser: vision
```

### `research-proposal` — assemble the proposal pack and LaTeX draft

Reads the three upstream reports + `literature-deep/` and emits a Type-B LaTeX proposal project. In the recommended workflow, this stage is best treated as an evidence-grounded material pack plus structured draft unless it is run with a strong writing model. See [How `research-proposal` works](#how-research-proposal-works) for the internal 11-step pipeline and anti-fabrication design.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `literature-dir` | path | `idea-survey/` | Root with the three reports + `literature-deep/`. Fails fast if missing — run stages 1–3 first. |
| `output` | path | `proposal/` | Where the LaTeX project, audits, and JSON state are written. |
| `language` | `zh` / `en` / `auto` | `auto` | `zh` triggers the mandatory Chinese "Research Features and Innovations" section + `\usepackage{ctex}`; `en` keeps an optional "Innovation Points" section + standard preamble. |
| `author` | string | empty | Author on the title page. Empty renders `作者待定` / `Author TBD` instead of a red placeholder. |
| `compile` | `true` / `false` | `true` | Run `xelatex` + `biber` after generating source. Chinese path auto-skips if `ctex.sty` is missing — the `.tex` source is always the primary deliverable. |

```bash
# Chinese-language proposal with defaults
/research-proposal "Physics-constrained Schrödinger Bridge calibration for heavy-ion collisions" — language: zh

# English proposal, custom paths and named author
/research-proposal "Physics-constrained SB for HIC calibration" \
    — literature-dir: my-survey/  — output: my-proposal/  — author: "Jane Doe"

# Source only (no LaTeX toolchain on the machine)
/research-proposal "topic" — compile: false
```

Tuning constants (`MAX_FIGURES_PER_PAPER=3`, `MAX_TOTAL_FIGURES=10`, `SUPPORTING_LIT_HIGH=12`, `SUPPORTING_LIT_MEDIUM=8`, `SUPPORTING_LIT_MAX=20`, `SUBAGENT_TIMEOUT=3600`) are **not** command-line overridable — edit the `## Constants` block in `.claude/skills/research-proposal/SKILL.md`.

## How the Survey Pipeline Works

### How `deep-analyze-max` actually counts

`deep-analyze-max` counts **NEW** papers only, never reused ones. Example: run `idea-landscape` (cap 6) → 6 papers saved to `literature-deep/`. Then run `idea-novelty` (cap 8); of 10 competitive papers found, 3 were already analyzed in stage 1. The system **reuses** those 3 at zero cost and analyzes only **5 NEW** papers (5 < 8 cap), for 11 papers in the report. Each paper takes ~5 min; with 4 concurrent subagents, 8 papers ≈ 10–15 min wall-clock. Rule of thumb: `3–4` = quick sanity check, `6–8` = default thoroughness, `10–12` = very thorough.

`literature-deep/` is **shared across stages** — if `idea-novelty` needs a paper `idea-landscape` already analyzed, it reuses the existing `deep_analysis.md` and `paper_card.json` automatically.

### Loop Expansion (Step 4.6)

A single keyword search built from the user's fuzzy phrasing reliably misses (a) citation hubs (papers everyone in the sub-field cites but whose title uses an older term) and (b) the field's precise mechanism vocabulary, which only becomes visible after reading a few representative papers. So after round-1 deep analysis and card distillation, **Step 4.6** fires once:

1. **Mine round-1 cards** for citation-graph seeds (`arxiv_id` / `doi`) and precise terms (`technical_route.method_family`, `novelty_signals.specific_mechanism`, named methods in `core_claims`).
2. **Surface candidates** via up to three signals: **citation-graph hubs** (all skills — papers referenced or cited by ≥ 2 round-1 seeds, via `semantic_scholar_fetch.py cross-cited`); **precise-term search** (all skills); and **gap-driven search** (`idea-feasibility` only — queries built from each card's gap/limitation/failure-mode fields).
3. **Round-2 deep analysis** of up to `(expand-budget-factor − 1) × deep-analyze-max` newly-surfaced papers, reusing the same Step 3/4/4.5 prompts.

**Per-skill flavor:** `idea-landscape` weights hubs + term refinement equally (field coverage); `idea-novelty` weights hubs + **named baselines** heavily (find the closest competitor); `idea-feasibility` adds gap-driven search (evidence saturation around failure modes).

**Termination** (any one → `.loop_skipped`, jump to report): `loop: false`; round 1 produced < 2 NEW analyses; round-2 budget ≤ 0; zero new candidates surfaced; or the synthesizer rejected every candidate. The loop runs **exactly once** — no nested loop, no third round. The audit (`idea-survey/.loop_audit.json`) records seeds, selections, and per-candidate `expansion_source` (`hub_refs` / `hub_cites` / `term_search` / `gap_search`), which the report-writer uses to tag round-2 entries.

### Progressive disclosure via `paper_card.json` (Step 4.5)

Right before each report-writer, every paper in `literature-deep/` is distilled by a `paper-analyzer` subagent into a compact `paper_card.json` (~3–10 KB) following `templates/PAPER_CARD_SCHEMA.md`. The report-writer then consumes only the small JSON cards, reading a full `deep_analysis.md` only on demand for a verbatim quote or number. This shrinks the report-writer's input from O(MB) of paper text to O(100 KB) of structured JSON — the single biggest fix for the "compaction at final report" failure mode with 6+ papers. Cards are cached by `deep_analysis.md` mtime + schema version, so re-running a downstream skill regenerates nothing, and cards from `idea-landscape` are reused by `idea-novelty` / `idea-feasibility` for free.

### How `research-proposal` works

The skill runs an 11-step pipeline. **The main agent never reads paper files directly** — steps marked [Subagent] delegate to a `paper-editor`; [shell] steps run mechanical commands.

| # | Step | Owner | Output |
|---|------|-------|--------|
| 0 | Directory setup | shell | `proposal/{body,figures,supporting_papers}/` |
| 1 | Extract upstream metadata + consistency audit | Subagent A | `upstream_metadata.json` + `CONSISTENCY_NOTES.md` |
| 2 | Index paper assets (figures, equations, tex source dirs) | Subagent B | `paper_index.json` |
| 3 | Copy selected figures | shell | `paperN_figM.png` |
| 4a | Identify supporting claims, classify HIGH / MEDIUM | Subagent C | `supporting_queue.json` |
| 4b–4d | Fetch + index + dedup BibTeX (`bibtex_fetch.py`) | shell | `references.bib`, `bib_index.json` |
| 5 | Draft 9 body files (abstract + 8 sections) | Subagent D | `body/*.tex` |
| 6 | **Rigor audit** (7 checks; revises body) | Subagent E | revised body + `rigor_audit.md` |
| 7 | **Language audit** (strictly AFTER rigor, never parallel) | Subagent F | revised body + `language_audit.md` |
| 8 | Assemble `main.tex` from template | shell | `main.tex` |
| 9 | Compile `xelatex` + `biber` (optional) | shell | `main.pdf` |
| 10 | Final verification (citations, undefined refs, `??`, group-author artifacts) | shell | go/no-go |

**Anti-fabrication** closes four modes: (1) hallucinated BibTeX — every entry is fetched and validated against expected year / first author / title tokens; (2) hallucinated arXiv IDs — every ID is HEAD-probed against `arxiv.org/abs/{id}` (a 404 rejects it; a network error is "unknown", not "fail"); (3) mismatched author/year in prose — Subagent D is fed `bib_index.json` and must look up every "(YYYY)" and surname there; (4) fabricated numbers — every number in prose must be grep-locatable in the cited paper's arXiv TeX source, its `deep_analysis.md`, or the upstream reports, else it is rewritten qualitatively or marked `\needfix{}`.

The two audit files (`rigor_audit.md`, `language_audit.md`) are the human-review surface — each change shows `old → new` and the reason; items the subagent could not auto-fix appear under "require human decision". Stage originals are archived under `body/.archive/{draft,after_rigor}/` for A/B comparison.

---

## Non-arXiv PDF Parsing (three backends)

Many physics papers — older PRL/PRD/PRC/PRB issues, collaboration internal notes (ATLAS/CMS/ALICE/STAR/PHENIX), national-lab reports, Chinese-language journals, conference proceedings — never get an arXiv preprint. For these the pipeline ships three PDF parsers, selected with the `pdf-parser` skill argument (see [Usage](#usage--every-invocation-in-one-place)) or auto-selected by the orchestrator:

| Backend | When to use | Local cost | Output quality |
|---------|-------------|-----------|----------------|
| `full` (MinerU) | GPU available; want highest fidelity | ~5 GB weights, 30 s/page CPU, ~1 s/page GPU | figures + tables + equations + caption attribution |
| `vision` (LLM) | CPU-only laptop; full schema without MinerU | seconds locally + LLM API quota | figures + tables + equations via a multimodal subagent |
| `legacy` (PyMuPDF) | Last-resort offline fallback | seconds, no API | image-only, no captions / tables / equations |

All three emit a `figure_manifest.json` whose schema is **byte-for-byte identical** to the TeX-source path, so every paper-analyzer and `research-proposal` consume all paths transparently. Each figure/table carries a `caption_provenance` field; `parse_log.json` flags every heuristic caption and every suspect equation. Caption correctness is prioritized over equation precision (a hand-curated figure is the primary unit of comprehension; a garbled equation is a one-minute fix): MinerU's native caption first → ±3-block `Figure N` / `Fig. N` (or the Chinese figure label `图 N`) heuristic with index verification → nearest caption-shaped neighbor → `null` + logged.

### Direct tool usage

```bash
# Install (one-time)
pip install -U "mineru[core]"          # ~5 GB model on first run
pip install "pix2tex"                  # optional equation fallback

python3 tools/pdf_full_parser.py check-deps                 # what's available here
python3 tools/pdf_full_parser.py parse --pdf paper.pdf --output-dir literature-deep/paper_x/
python3 tools/pdf_vision_parser.py finalize --output-dir literature-deep/paper_x/   # after the vision subagent writes vision_extraction.json

# Self-test without a PDF or MinerU (bundled fixture):
python3 tools/pdf_full_parser.py parse --pdf /dev/null \
    --output-dir /tmp/selftest/ \
    --mock-mineru-output tools/tests/fixtures/mineru_minimal/ --no-pix2tex
# Expect: figure_count=2, table_count=1, equation_count=3
```

### Low-spec machines (MacBook Air / CPU-only)

MinerU is the heaviest dependency — on a fan-less laptop it can pin all cores and freeze the machine for the duration of a parse. **Don't run MinerU there.** In order of preference: (1) **`— pdf-parser: vision`** — full schema (captions, tables, equations) with no local model, offloaded to the same multimodal subagent that already reads figures; (2) **`— tex-only: true`** — skip PDF-only papers entirely (fine for most ML/LLM topics); (3) **`— pdf-parser: legacy`** — figures-only, no API spend; (4) **`pip uninstall mineru`** — the orchestrator then auto-falls-back to legacy. Never run MinerU on battery.

---

## Multi-Project Shared Paper Pool

If several projects share overlapping literature, configure a **shared paper pool** so each paper is analyzed exactly once and later projects mount it by symlink for free. The pool is **opt-in and fully backward compatible**: if `ARIS_PAPERS_POOL` is unset, the pipeline runs project-local exactly as before — no shared state, no symlinks, no dedup.

```
~/aris/papers-pool/                      ← shared paper database
├── index.json                           ← arxiv_id / DOI / title-hash → paper_key
└── paper_arxiv_2301_07041/
    ├── deep_analysis.md, paper_card.json, figure_manifest.json, figures/, 2301.07041_src/
    └── analyzed_by.json                  ← which projects/topics used this paper

~/research/<project>/idea-survey/literature-deep/
    └── paper_arxiv_2301_07041 -> ~/aris/papers-pool/paper_arxiv_2301_07041   ← symlink
```

```bash
# 1. First-time setup (once per machine)
export ARIS_PAPERS_POOL=$HOME/aris/papers-pool
python3 tools/papers_pool.py init
echo 'export ARIS_PAPERS_POOL=$HOME/aris/papers-pool' >> ~/.zshrc   # make permanent
python3 tools/papers_pool.py status                                 # verify

# 2. Day-to-day: nothing extra per project — just run skills as usual.
#    After Step 2 selects papers, each idea-* skill runs `papers_pool.py resolve`
#    automatically: pool hit → symlink (zero cost); miss → new pool dir, then Step 3/4/4.5 fill it.

# 3. Migrate an existing pre-pool project into the pool (always dry-run first)
python3 tools/papers_pool.py migrate --project-dir ~/research/old-project \
    --topic "Dynamic sparse attention" --dry-run
python3 tools/papers_pool.py migrate --project-dir ~/research/old-project \
    --topic "Dynamic sparse attention"            # add --on-conflict skip if conflicts > 0

# 4. Management
python3 tools/papers_pool.py status               # pool stats
python3 tools/papers_pool.py selftest             # end-to-end check in a throwaway dir
```

**Resolution:** for each paper the resolver computes a canonical `paper_key` (first of `arxiv_id` → `DOI` → title-hash) and looks it up across all three sub-indices. Hit → `reuse` (symlink, skip download + deep analysis); miss → `analyze` (new pool dir). `migrate` is idempotent and atomic; pool writes are serialized by an exclusive `fcntl` lock so parallel Claude Code sessions are safe. **Caveats:** disk format is symlinks (keep the pool path stable; moving it requires re-linking); two synthesizers naming the same paper differently (arXiv vs. DOI-only) may fail to dedup; the pool is single-user. `paper_card.json` is project-agnostic except `relevance_at_first_analysis`, which a reusing project treats as a *hint* and re-evaluates against its own topic. To detach a project from the pool, replace each symlink with a copy of its target (`cp -RL`).

---

## Tool Reference

17 Python tools under `tools/`. None are invoked by the main agent directly except mechanical shell steps; paper-reading tools are driven by subagents.

| Tool | Role | Key deps |
|------|------|----------|
| `paper_analyzer_orchestrator.py` | Prepares the analysis workspace (figures from PDF or TeX + manifest). Auto-selects `pdf_full_parser` if MinerU installed, else `pdf_figure_extractor`. | latex/pdf parsers |
| `image_preprocessor.py` | Converts EPS/PDF/TIFF → PNG, downsamples to ≤ 1536 px / ≤ 2 MB | Pillow, ghostscript*, pdf2image* |
| `latex_source_parser.py` | Extracts figures / equations / tables from arXiv TeX source | stdlib |
| `pdf_full_parser.py` | Full-spectrum non-arXiv PDF parser (MinerU): figures + tables + equations + caption attribution; pix2tex fallback on suspect equations; writes `parse_log.json` | MinerU, pix2tex*, Pillow |
| `pdf_vision_parser.py` | Vision-LLM PDF parser. `render` (PyMuPDF page render + image extraction) then `finalize` (assemble manifest from the subagent's `vision_extraction.json`). Layout understanding is done by a multimodal subagent | PyMuPDF; a multimodal model |
| `pdf_figure_extractor.py` | Legacy image-only PDF extractor (degenerate manifest) | PyMuPDF |
| `papers_pool.py` | Multi-project paper pool: `init` / `resolve` / `status` / `migrate` / `selftest`. No-op when `$ARIS_PAPERS_POOL` is unset | stdlib |
| `arxiv_fetch.py` | arXiv search + PDF / source-tarball download | — |
| `bibtex_fetch.py` | BibTeX for `research-proposal`: `fetch` (DBLP → DOI → arXiv, with year/author/title validation + arXiv HEAD probe), `build-index`, `verify-tex`. Handles group-author surnames | — |
| `semantic_scholar_fetch.py` | Semantic Scholar client: `search`, `search-bulk`, `paper`, `references`, `citations`, `cross-cited` (citation-graph hub detection for Step 4.6) | — |
| `exa_search.py` | AI web search beyond academic databases | exa-py |
| `deepxiv_fetch.py` | Progressive paper retrieval (brief → head → section) | deepxiv |
| `research_wiki.py` | Paper relationship graph, slugs, query packs, evidence links | — |
| `figure_renderer.py` | SVG/HTML figure rendering for reports | — |
| `arxiv_eps_converter.py` | Legacy EPS→PNG; superseded by `image_preprocessor.py` | ghostscript, Pillow |

(* = optional dependency)

---

## Templates

Strict output templates under `templates/`.

**Survey + paper analysis:** `PAPER_DEEP_ANALYSIS_TEMPLATE.md` (figure/equation/table-by-table; used by every paper-analyzer), `PAPER_CARD_SCHEMA.md` (compact JSON distillation — Step 4.5 output), `IDEA_LANDSCAPE_TEMPLATE.md`, `IDEA_NOVELTY_TEMPLATE.md`, `IDEA_FEASIBILITY_TEMPLATE.md`, `RESEARCH_PROPOSAL_TEMPLATE.tex` (Type-B LaTeX skeleton with `<<...>>` placeholders).

Idea-survey templates include an `ARIS_GUIDANCE_START/END` block for human-in-the-loop refinement.

---

## Output Structure

```
idea-survey/
├── landscape-report.md / novelty-report.md / feasibility-report.md   # stage reports + user guidance
├── .loop_*.json                # Step 4.6 state: budget, mined terms, hubs, term/gap search, candidates, audit
├── .loop_skipped               # sentinel + reason when the loop is skipped
└── literature-deep/            # SHARED across stages and rounds
    └── paper_arxiv_2301.xxxx/
        ├── deep_analysis.md        # full per-paper analysis (50–150 KB)
        ├── paper_card.json         # compact distillation (3–10 KB)
        ├── figure_manifest.json + figures/
        └── phase1_*.md / phase2_*.md   # if Two-Phase analysis was used

proposal/
├── main.tex (+ main.pdf)
├── body/{abstract,sec1..sec8}.tex + .archive/{draft,after_rigor}/
├── figures/  supporting_papers/
├── references.bib  bib_index.json
├── upstream_metadata.json  paper_index.json  supporting_queue.json
├── CONSISTENCY_NOTES.md  rigor_audit.md  language_audit.md
└── bibtex_fetch_failures.json    # only if HIGH-priority fetches failed

```

---

## Claude Code Runtime & Migration Tests

The core survey skills are long-running Claude Code orchestrations. Their
important safety boundary is not a step budget; it is the project contract in
`CLAUDE.md`: the main thread orchestrates, subagents read papers, and
`paper_card.json` is the progressive-disclosure layer.

Before a real run:

```bash
bash tools/run_cc_migration_checks.sh
```

That wrapper runs the static migration monitor, the paper-card fixture checks,
the monitor selftest, the smoke dry-runs, shell syntax checks, and Python syntax
checks without calling Claude Code or requiring network access. The individual
checks are:

```bash
python3 tools/cc_migration_monitor.py all
bash tools/run_cc_migration_monitor_selftest.sh
bash tools/run_claude_migration_smoke.sh --dry-run "Dynamic sparse attention for long-document LLMs"
```

For a minimal live smoke run after the Claude Code port is installed:

```bash
bash tools/run_claude_migration_interactive_smoke.sh "Dynamic sparse attention for long-document LLMs"
```

This is the end-to-end smoke runner for the real multi-subagent workflow. It
uses normal Claude Code rather than `claude -p`, because Claude Code 2.1.x print
mode can launch `Agent` tasks asynchronously and then end before the pipeline
finishes.

The interactive smoke script refuses to run if root `idea-survey/` already
exists, then calls:

```text
/idea-landscape "..." — deep-analyze-max: 1 — loop: false — tex-only: true — language: zh
```

It records Claude Code debug logs under
`tmp/claude-migration-smoke/<timestamp>/`, then runs:

```bash
python3 tools/cc_migration_monitor.py postrun --survey-dir idea-survey
```

By default, the interactive runner keeps cc-switch compatibility by disabling
Claude Code's dynamic task-status tools. Waiting is handled by a single blocking
file-readiness helper instead of repeated `test -s` calls:

```bash
python3 tools/wait_for_outputs.py --timeout 3600 --interval 5 <expected-file>...
```

Use `--once` only for a final mechanical audit after the wait has completed;
do not loop one-second audits while a wait command is still running.

If you want to explicitly test Claude Code's built-in task-status path on a
provider that supports it, add:

```bash
--allow-task-status-tools
```

That mode permits status-tool probes but still fails the monitor on API 400.

After Stage 1 succeeds, the same runner can test downstream stages without
moving `idea-survey/`:

```bash
bash tools/run_claude_migration_interactive_smoke.sh \
  --stage novelty \
  "Gated sparse attention for stable long-context language models"

bash tools/run_claude_migration_interactive_smoke.sh \
  --stage feasibility \
  "Gated sparse attention for stable long-context language models"

bash tools/run_claude_migration_interactive_smoke.sh \
  --stage proposal \
  "Gated sparse attention proposal for stable long-context language models"
```

`--stage landscape` requires a clean root without `idea-survey/`; `--stage
novelty` requires `idea-survey/landscape-report.md`; `--stage feasibility`
requires `idea-survey/novelty-report.md`; `--stage proposal` requires all three
upstream reports and writes a compile-free LaTeX project under that run's smoke
log directory. Downstream stages reuse the upstream `idea-survey/` state and
must not clean it; the smoke runners disallow `rm` during Claude Code
execution.

For the final one- or two-round acceptance test of all four migrated skills,
use the wrapper below. It creates an isolated workspace under
`tmp/final-4skill-smoke/<timestamp>-roundN/workspace/`, runs all four stages in
order, then writes `final-report.md` and `final-report.json` beside that
workspace:

```bash
bash tools/run_final_4skill_smoke.sh \
  "Dynamic sparse attention for long-document LLMs"

bash tools/run_final_4skill_smoke.sh \
  --rounds 2 \
  "Dynamic sparse attention for long-document LLMs"
```

Use the more explicit form when you want the downstream prompts to be sharper
than the broad landscape topic:

```bash
bash tools/run_final_4skill_smoke.sh \
  --landscape-topic "Dynamic sparse attention for long-document LLMs" \
  --novelty-direction "Gated sparse attention for stable long-context language models" \
  --feasibility-direction "Gated sparse attention for stable long-context language models" \
  --proposal-title "Gated sparse attention proposal for stable long-context language models"
```

The final report checker verifies the three upstream reports, at least one
`deep_analysis.md` + sibling `paper_card.json`, proposal `main.tex`, body TeX
files, `references.bib`, `bib_index.json`, unresolved placeholders, and indexed
LaTeX citation keys. It does not read `deep_analysis.md` contents.

For print-mode diagnostics with `stream-json` logs, use:

```bash
bash tools/run_claude_migration_smoke.sh "Dynamic sparse attention for long-document LLMs"
```

That script is intentionally diagnostic. If print mode launches `Agent`
asynchronously, the expected outcome is a controlled `smoke-failure.md` plus a
monitor finding that says to use the interactive smoke runner for E2E testing.

---

## Design Principles

1. **Zero interruption.** Each pipeline skill runs start-to-finish without asking questions.
2. **Main agent orchestrates, never reads papers.** All paper analysis, prose, claim extraction, and rigor/language auditing is delegated to subagents. The main agent's file-reading budget is < 50 KB per run; the only allowed exception is `paper_card.json` (< 10 KB, an explicit derived index). Full `deep_analysis.md` files are off-limits to the main agent.
3. **Progressive disclosure across subagent layers.** The Step 5 report-writer reads compact `paper_card.json` cards (Step 4.5), not 6–10 full `deep_analysis.md` files, falling back to a targeted read only for a specific quote or number.
4. **No false precision.** Verdicts are qualitative (`PROCEED` / `CAUTION` / `REFRAME` / `ABANDON`), not fake-numerical scores.
5. **Resume-friendly.** Each stage re-runs with updated guidance; previously analyzed papers are reused via the shared `literature-deep/`.
6. **Graceful degradation.** If image analysis hits transient LLM errors, the system falls back to text-only (`PARTIAL`) rather than failing.
7. **Rigor before language** (`research-proposal`). The rigor audit and language audit run strictly sequentially — polishing un-corrected rigor entrenches half-true prose with prettier wording.
8. **Zero numerical fabrication** (`research-proposal`). Every number in prose must be grep-locatable in the cited paper's arXiv TeX source, its `deep_analysis.md`, or the upstream reports; unverified numbers are rewritten qualitatively or marked `\needfix{}` (numbers inside `\needfix{}` are themselves stripped).

---

## Status Codes (Deep Analysis Index)

| Status | Meaning |
|--------|---------|
| `Completed` | Full single-subagent analysis succeeded |
| `COMPLETED_2PHASE` | Paper too large; analyzed via Phase 1 (text) + Phase 2 (parallel image shards) |
| `PARTIAL` | Images skipped after repeated LLM provider errors; text / equations / tables usable |
| `FINAL_TIMEOUT` | Subagent exceeded 1 h twice; paper skipped |
| `FINAL_FAILED` | Subagent failed twice; paper skipped |

---

## Relationship to ARIS

This project **grew out of** [ARIS (Auto-Research-In-Sleep)](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep) by wanshuiyin — an autonomous overnight-research system built on **Claude Code** — but it is now a standalone Claude Code project-local skill package. The four-stage survey pipeline was originally prototyped around a Kimi runtime and has now been ported to Claude Code as project-local skills and subagents:

- the four-stage survey pipeline (`idea-landscape` → `idea-novelty` → `idea-feasibility` → `research-proposal`), including the Step 4.6 loop expansion and the `paper_card.json` progressive-disclosure design;
- the per-paper deep-analysis, figure/equation extraction, and multi-backend PDF tooling used internally by the survey skills.

So while the old name (`aris-kimi`) and a handful of conventions trace back to ARIS, the core capability of this package does not depend on ARIS being installed. ARIS is credited as the origin in [Citation & License](#citation--license).

---

## Citation & License

This project **grew out of** [ARIS (Auto-Research-In-Sleep)](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep) (built on **Claude Code**). The survey pipeline, deep-analysis workflow, paper-card layer, and proposal generator are original work, now provided through Claude Code project skills. ARIS is credited here as the origin, not as a dependency.

- **Upstream repository**: https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep
- **License**: [MIT License](LICENSE)

If you use this work, please cite the upstream project:

```bibtex
@software{aris2026,
  author = {wanshuiyin},
  title  = {ARIS: Auto Research Intelligence System},
  url    = {https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep},
  year   = {2026}
}
```

### Acknowledgments

Sincere thanks to **wanshuiyin**, author of the ARIS project, from which this package grew.

---

*This pipeline is designed for overnight runs. Start a stage before you sleep, review the report in the morning.*
