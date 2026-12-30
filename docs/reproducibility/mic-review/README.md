# MIC and measurement-policy review — 20 October 2026 UTC

AMPilot delivers an integrated, deployed research workbench: contextual evidence,
local candidate analysis, researcher decisions and traceable handoff artifacts. That
operational contribution is distinct from a claim that every proposed statistical
method beats a simpler baseline. The changes below make that distinction executable.

## Product changes

- Measurement suggestions now default to `greedy_mean`, a transparent baseline.
  `random` is available for comparison; `target_contrast_weighted` requires explicit
  selection and is labelled experimental in the API and UI. The corrected ranking
  replay supports greedy versus random, not a universal optimum or threshold-policy
  advantage. Selection policy and its scope accompany each returned plan.
- The S. epidermidis point model remains archived and inspectable, but is excluded
  from automatic target-specific serving. Its interval crosses zero and 10/16 positive
  splits fails the shared 14/16 release criterion. The former exception is retained as
  history, not as current authorization. No person is named as approving the earlier
  exception because an approval record was not established in this review.
- Candidate MIC values are explicitly exploratory estimates; the measurement panel
  places their predictive interval and target scope beside that interpretation.
  A model estimate is not an assay concentration or a clinically validated threshold.
- Active service text no longer repeats the withdrawn r=1/r=2/r=3 superiority rationale.
  Historical H2 numbers remain in marked withdrawal records so their origin is auditable.

## New external-panel export

`apex-paired/` contains 7,150 treatment-level predictions (five treatments × 1,430
readings), 1,430 D−B paired differences, and all 11 strain summaries. The rerun reproduces
the published overall D−B estimate +0.0197 with the peptide-bootstrap interval
[−0.0050, +0.0456]. This does not establish an overall gain.

All strain intervals are exploratory and unadjusted for multiple comparisons. There
is one external study; eleven strains do not create eleven independent laboratories.
The export includes predictive means, spreads, censoring bounds and log scores, so
point-prediction bound satisfaction can be inspected separately from predictive tail
probability. No failed subgroup is omitted. Source hashes and file checksums are supplied.
The saved predictions cover the current treatment list, including the E pair-minimum
control in addition to the historically emphasized A/B/C/D arms.

## Interpretation by question

| Items | Supported interpretation and action |
| --- | --- |
| M1–M2 | Internal D−B and overall external D−B intervals cross zero. Low internal censoring and dependent study components limit information about the bound contribution; they do not prove why the result is uncertain. The full external per-strain export enables inspection of heterogeneous results. A censoring-response association is exploratory, not a causal explanation or independent confirmation. |
| M3 | The HC50 shuffled-bound control does not identify a benefit from true bound values. Keep this control visible; disentangling value information from weighting/training effects requires an additional controlled ablation. |
| M4 | Retain the descriptor representation supported by the reported comparison. Sample size, pooling and task mismatch are hypotheses for the ESM-2 result, not established causes. |
| M5 | Old H2 reduction figures are withdrawn. README and current planner do not use them as benefits; API and method history identify them as withdrawn. This audit cannot certify unknown external slides, screenshots or private promotional copies. |
| M6 | Improved predictive log score measures distribution quality, not immediate classification throughput. The extra 26.47 percentage points undetermined at one reading remain a decision cost, shown beside the score. |
| M7–M8 | The proposed acquisition rule is explicit experimental opt-in. The default simple baseline is justified by the corrected ranking comparison, with no universal superiority claim. |
| M9–M10 | QMAP strict-protocol R² near 0.018 limits absolute-MIC claims. The homology-mask comparison indicates sensitivity to sequence overlap, not proven transfer to novel peptides. Do not transfer this benchmark score to every endpoint model. |
| M11 | Zero point-prediction lower-bound satisfaction is preserved. Tail probabilities and censored log scores answer different questions; neither repairs the failed point prediction by relabelling it. |
| M12 | The serving exception is removed; the archived model and historical comparisons remain accessible. |

No retraining, new wet-lab validation, prospective independent confirmation, PI endorsement
or measured time saving is claimed by this review.

## Verification

The local backend suite passed 2,671 tests with six skips; 154 frontend tests, type checking and the production build passed. Skips are not successful scientific-model checks. `product-acceptance.json` separately records execution of all three policies with the installed measurement bundle and synthetic inputs. See `verification.json` for command scope and log hashes.

### Main-branch integration

The integrated main suite ran 2,695 cases: 2,693 passed, one skipped, and one stale test failed because it asserted that an uploaded terminal modification could not reach the charge calculation. That upload path had already been fixed. The test now verifies both saved charges through the real upload path; all 21 tests in that module passed on recheck. The initial failure and recheck are retained separately. The integrated frontend passed 154 tests, type checking and build; lint found no always-a-bug or parse errors. `main-product-acceptance.json` records all three policies executing on the integrated main source, with its existing planning assumptions retained.
