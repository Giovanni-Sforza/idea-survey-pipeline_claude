# Kimi Idea Survey Sample Fixture

This fixture is a small, committed sample extracted from a previous Kimi CLI
`idea-survey/` run. It is intended for migration tests that need realistic
output shapes without keeping the full runtime directory in the repository.

Included:

- `landscape-report.md`: one real Stage 1 report.
- `paper_cards/*.json`: three real `paper_card.json` outputs.
- `sample_manifest.json`: source paths and fixture purpose.

Excluded:

- PDFs, page images, TeX sources, and generated figures.
- `deep_analysis.md` files.
- Full `literature-deep/` workspaces.

Use this fixture for schema validation, monitor development, and regression
tests around progressive disclosure. Do not use it as a quality benchmark for
new literature surveys.
