# SAYJJ: ATLAS, Verified Performance Engineering for ML Services

AC215 (Harvard) course project, Team SAYJJ. ATLAS stress-tests a sandboxed copy of a user's service, diagnoses its bottleneck, verifies configuration fixes with controlled experiments, and generates CI performance tests that keep them fixed.

- `latex/proposal.tex` builds `proposal.pdf`, the full project proposal.
- `latex/sow.tex` builds `sow.pdf`, the Milestone 1 Statement of Work.
- Team names and emails are in `latex/meta.tex`.
- Figures are TikZ files in `latex/figures/`.
- `docs/datasets.md` describes every dataset, its fields and how it feeds training.

Build: `cd latex && latexmk -pdf proposal.tex sow.tex`
