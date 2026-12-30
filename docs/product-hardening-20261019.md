# Product integration hardening — 19 October 2026

This revision turns integration findings into executable contracts. It is a source-level regression record; deployment must be checked separately.

| Boundary | Change and evidence | Remaining scope |
| --- | --- | --- |
| Molecular form | The evaluator reads the actual manifest payload, matches its attachment exactly, and preserves explicit row chemistry. Generated CSVs carry the C terminus. Charge, mass and pI use the recorded terminal state. Regression exercises the real generation writer with a stubbed model, persistence, readback and CSV; also two batches and explicit free acid. | Sequence-only predictors are unchanged. Historical evaluations must be reviewed and re-evaluated as new records; they are not silently rewritten. |
| Mixed fallback | Each candidate carries quality metadata for its actual endpoint model. Gate eligibility is checked on that row. The batch description uses the weakest actual model. | Eligibility is an exploratory software policy, not clinical validation. |
| Approved scope | Explicitly empty deliverables close output tools at both menu and dispatch. Every generation checks count and length against the latest answered brief. | Free-text constraints and downstream scientific interpretation still require review; this is not full five-field semantic fidelity or a completed 24-task study. |
| Chinese retrieval | A visible, deterministic bilingual glossary expands selected scientific terms into English keywords. Unknown phrases retain the existing semantic fallback and status explanation. | This is targeted vocabulary support, not a general Chinese segmenter or a new multilingual retrieval benchmark. Existing benchmark aggregates precede this revision. |
| Documentation guard | Negative fixtures cover unrelated paragraphs, distant withdrawal text and decimal lookalikes. Existing repository scan rechecks the known claim sites. | A textual consistency guard cannot certify every scientific statement. |
| Latency instrumentation | Existing attempt-ID tests verify winners, canceled hedges, failures and unfinished calls; rerun with this revision. | No new production latency or cost benefit is claimed from deterministic fixtures. |
| Scientific review | The review receipt explicitly defines a pass as no issue flagged. Existing evidence attribution and bounded retry tests were rerun. | Independent sensitivity, recall and false-positive rates still need a labelled benchmark. |
| Measurement planning | The user-facing planner is labelled Experimental. API output records equal-cost, approximate-posterior and configurable-default assumptions. | Shuffle, corrected threshold-policy and heterogeneous-cost comparisons remain experimental work. |
| Ranking metadata | Missing Spearman is unassessable; positive R² no longer substitutes for rank evidence. | The 0.25 floor is an operational policy, not an independently optimized cutoff. |

Validation in an isolated source snapshot: **185 targeted tests passed**, with five optional old Wiki-draft checks skipped because those drafts are not in the repository. The complete `tests/agent` suite then passed **1,322 tests**, with 42 tests skipped by the suite. These suites overlap and their counts must not be added. Python compilation and the changed Vue template compiled successfully. The local Python/expat loading mismatch was resolved for the test process by selecting the already-installed Homebrew expat library; no system libraries were changed. This is not a claim that the entire multi-package repository suite or production deployment was exercised.

## Historical review

Run `python tools/audit_terminal_chemistry.py /path/to/studio.sqlite` against an accessible database. This opens SQLite in read-only mode and emits record identifiers, never peptide sequences. Review explicit candidate chemistry before re-evaluating flagged attachments. Keep old evaluations and link the replacement records; do not overwrite historical model predictions or infer unavailable terminal chemistry.

A runtime database audit and remote product deployment are separate release steps. Neither is implied by the regression results above.
