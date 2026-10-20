# Analysis prompt

`analyze.md` tells Gemini how to turn experiment evidence into findings and suggestions. The agent loads it as the system instruction and requests structured JSON matching `AnalysisContent`.

When editing it, keep the boundaries clear: the Processor owns SLO calculations, the Coordinator owns stop/continue decisions, and unsupported explanations should stay hypotheses. Run `tests/unit/test_analysis.py` from the agents-service directory after changes.
