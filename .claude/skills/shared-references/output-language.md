# Output Language Protocol

## Language Detection

Determine the output language using this priority:
1. Check `CLAUDE.md` for a `language:` field in `## Pipeline Status` — if `language: zh` or `language: cn`, output in Chinese
2. If the user's most recent message is in Chinese, output in Chinese
3. Default: English

## What to Localize

- Section headings and labels
- Descriptions, analysis, commentary, recommendations
- Template boilerplate text
- Status messages and warnings

## What NOT to Localize

- Code, shell commands, file paths, directory names
- Paper titles, author names, venue names, BibTeX entries
- Technical terms with no standard Chinese translation (keep English, optionally annotate: "attention mechanism (注意力机制)")
- LaTeX content — paper-writing workflow always outputs English for venue submission
- JSON state files — keys and structure remain English
- **Machine-parsed markers** — never localize the following, regardless of language setting:
  - Markdown frontmatter keys (e.g., `outcome:`, `node_id:`, `title:`, `type:`)
  - Research Wiki schema fields parsed by `tools/research_wiki.py` (e.g., `outcome: negative`, `outcome: positive`, `node_id:`)
  - `MANIFEST.md` column headers and table structure
  - Any field that downstream tools or scripts read programmatically

## Skill-Specific Rules

| Skill | Language Support | Notes |
|-------|-----------------|-------|
| /idea-landscape | Full | `landscape-report.md` follows language setting |
| /idea-novelty | Full | `novelty-report.md` follows language setting |
| /idea-feasibility | Full | `feasibility-report.md` follows language setting |
| /research-proposal | Full | Proposal prose follows language setting; BibTeX, paths, and paper metadata stay English |
