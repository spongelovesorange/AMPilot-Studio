# Methodology correction and replay receipts

Audit date: 20 October 2026 UTC (19 October on the deployment host). This release turns five methodological corrections into inspectable records and regression checks. It is a retrospective development-region reanalysis, not a new blinded confirmation or a wet-lab validation. No production model weights were retrained by this review.

## What changed

| Issue | Applied repair | Evidence boundary |
|---|---|---|
| H2 leakage / unequal predictive quantities | Export every study, seed, support size and arm; retain all 30 component-excluded folds; reproduce the common next-reading comparison. | Reuses development data. Other-target support is not a guarantee of support/query peptide independence. |
| H3 corrected ranking | Export each policy replay and independently recompute the ordering and paired component intervals. | Ranking, all-target pool, budget 5 only. Threshold-policy and other-target-pool rankings are not newly certified. |
| Withdrawn dimension selection | Remove the stale superiority statement from the live model card, its training-script template and service documentation; run a new r=1/2/3 comparison. | New comparisons cover 1 and 5 references, are exploratory and unadjusted for multiplicity. They do not validate the withdrawn run. |
| Invalid repartition redraws | Reconstruct four protected draws, save every observation ID, region and component, and assert zero overlap with frozen calibration or confirmation members. | Membership is reconstructed now; historical H1 effect estimates are not rerun in this review. Previously exposed data do not become blind again. |
| In-training uncertainty calibration | Reject calibration peptides or studies used in fitting; reject recalibration of legacy assets without membership; independently recompute the installed study model's affine scale. | Existing legacy weights remain usable for inference. Their historical fit is supported by the manifest, not retroactively proven by the new guard. |

## H2 replay and dimension comparison

30 studies, 17 family–study components, seeds 1/2/3, 1 and 5 references, five arms: 900 saved rows. Each fold excludes the evaluated study's whole component from model fitting. `h2-folds.json` records the isolation checks. `h2-rows.json` preserves the actual per-study scores; no study points are invented from the old aggregates.

All intervals below resample components (4,000 draws, seed 97); seeds are averaged within study first. Higher log score is better. These exploratory intervals have no multiplicity adjustment.

| Contrast in log score | References | Mean difference | 95% component interval |
|---|---:|---:|---|
| r=1 − plug-in offset | 1 | +0.1276 | [+0.0211, +0.2007] |
| r=1 − plug-in offset | 5 | +0.0386 | [+0.0131, +0.0605] |
| r=2 − r=1 | 1 | −0.0192 | [−0.0284, +0.0051] |
| r=3 − r=1 | 1 | −0.0503 | [−0.0677, −0.0075] |
| r=2 − r=1 | 5 | +0.0058 | [−0.0049, +0.0125] |
| r=3 − r=1 | 5 | +0.0037 | [−0.0115, +0.0135] |

This supports a limited one-reference log-score comparison, not a universal optimum. The default prediction dimension remains a configuration choice. Planning uses r=3 because an intercept-only adaptation has zero pairwise contrast rank; that algebraic property does not prove a policy advantage. MAE and undetermined-share contrasts are retained in `summary.json` rather than selecting only the favourable metric. In particular, the one-reference r=1 versus plug-in undetermined-share cost remains +0.2647.

Study-bootstrap endpoints in the script's console log can differ slightly from the older printed endpoints because that legacy summary consumes one random stream across a different list of requested comparisons. The archived component calculations use a separately fixed seed per contrast and reproduce the published component intervals. Study and component intervals must not be mixed.

## H3 replay and ranking verification

All 30 studies × 3 seeds × 9 policies completed: **810 saved replays**. The 30 fold records show zero training overlap with the evaluated component. The saved rows include seed, policy, study, recommendation, measurement ledger and loss bounds.

| Numerical rank | Policy | Mean loss, log2 MIC |
|---:|---|---:|
| 1 | knowledge_gradient | 0.9117 |
| 2 | greedy_mean | 0.9211 |
| 3 | pes_argmin_entropy | 1.0240 |
| 4 | target_contrast_weighted | 1.0661 |
| 5 | random | 1.1411 |
| 6 | censored_bald | 1.2059 |
| 6 | max_predictive_variance | 1.2059 |
| 8 | c_optimal_unweighted | 1.2096 |
| 9 | thompson | 1.2431 |

Ranks are by point estimate, with tied values sharing a rank. The proposed rule is fourth. Its paired difference from random is −0.0750, component interval [−0.3809, +0.1162]; the comparison does not establish superiority or equivalence. H3 uses its original 3,000 component-bootstrap draws (seed 97), while H2 uses 4,000. The independent summarizer reproduces all six plotted H2/H3 point estimates and component intervals at displayed precision; see `figure-crosscheck.json`.

The default remains greedy mean, with the proposed rule experimental. This rerun certifies the specified ranking/all-target-pool comparison, not every historical ranking table or the threshold-policy experiment.

## Calibration inventory

`inventory.json` audits the actual production checkout and lists all 15 current card files, artifact presence and SHA-256 where a single local artifact is declared. It is an inventory, not a claim that all 15 entries are separately trained or deployed models.

* **Installed measurement bundle:** the frozen split digests match its manifest. Independent covariance/residual calculations on 8,007 exact calibration readings reproduce slope 1.037794312, intercept −0.583928194 and predictive SD **2.354979353 log2 µM** to 1e−8. This is the base predictive scale; **1.918** is the separate within-study noise scale. Neither should be confused with the invalid historical in-training value near 0.6.
* **Ten local endpoint cards:** declare independent split-conformal residual calibration and train/calibration/test sequence-component separation. Their current training implementation is regression-tested for this separation. Existing endpoint binaries do not embed all historical calibration memberships; this audit does not reconstruct every training run or establish external coverage.
* **External programs and the proxy ensemble:** do not acquire a local independent-calibration claim. Missing local files or non-single-artifact cards are represented explicitly; they are not silently counted as calibrated models.

The new runtime guard rejects exact peptide or study overlap. Family-level separation is additionally checked by the fold/split protocol; the guard alone does not discover remote homology. Existing legacy models can still predict, but a new calibration requires refitting with recorded fitting identities. This avoids silently grandfathering unverifiable recalibration.

## Protected redraw list

Each compressed CSV contains observation ID, assigned region and component, without measurement values. All four pools contain 32,152 observations / 4,737 peptides from frozen development and zero frozen calibration/confirmation members. These are overlapping sensitivity partitions, not four independent confirmations.

| Seed | Similarity threshold | Development digest | Calibration digest |
|---:|---:|---|---|
| 11 | 0.8 | 61afd7ce4f415f04 | f33d17b7301de1a9 |
| 22 | 0.8 | 476733e28d129444 | 87e77fc0986688ea |
| 33 | 0.8 | 1965dddf2b9575eb | a3269521a64f11f8 |
| 20261015 | 0.7999 | 1761737b937b78c6 | 9170207f2afd6392 |

## Reproduction

From the repository root, with the documented Python environment and catalogue installed:

```sh
export AMPILOT_MEASURE_FOREST_JOBS=1 OMP_NUM_THREADS=1
python tools/measure_study_adaptation.py --dimensions 1,2,3 --supports 1,5 --seeds 1,2,3 --manifest h2-folds.json --results h2-rows.json
python tools/measure_acquisition_policies.py --kinds ranking --pools all --manifest h3-folds.json --results h3-rows.json
python tools/audit_methodology_receipts.py --output receipt-directory
python tools/summarize_methodology_receipts.py receipt-directory
```

Place the H2/H3 outputs together in `receipt-directory` before summarizing. The summarizer rejects duplicate or unmatched study/seed pairs, averages seeds before component resampling, and converts unused non-finite fields to JSON null (not zero). macOS runs here also required `DYLD_LIBRARY_PATH=/opt/homebrew/opt/expat/lib` for the existing Python installation.

## Review responsibility and remaining scope

The repository records corrections and their evidence. This automated review does not establish who approved the original analyses; no signed scientific approval is invented. Future release review should identify an analysis owner and a second reviewer, check isolation and paired identities, rerun the receipt summarizer, compare every public claim with its exact metric, and retain the reviewed commit and hashes.

The repository and four Wiki pages can be synchronized. Unavailable private slides, emails and old external copies cannot be certified by scanning this checkout. A new genuinely independent confirmation, external coverage of uncertainty intervals and validation of generated peptides still require appropriate new evidence.

## Coverage and acceptance record

The scoped inventory is the five issues listed above, their current model-card / API-source descriptions, and the linked Model, Results, Measurement and Notebook sections. It is not an audit of every claim across all historical distribution channels. No new plots are reconstructed from aggregate statistics.

| Analytical category | Observed defects remaining | Assessment |
|---|---|---|
| Source authority and confidence | 0 / 5 scoped issue records | Execution receipts and historical reports are distinguished. Endpoint binary training provenance remains only partially reconstructible. |
| Calculation accuracy | 0 / 3 scoped calculation groups | H2 paired comparisons, H3 ranking replay, and installed study-model scale have independent receipt-level calculations. Historical redraw effect sizes are outside this rerun. |
| Within-chart agreement | 0 / 2 affected figure groups | Two H2 and four H3 plotted point estimates/component intervals match saved replays at display precision; the new dimension table is also checked. |
| Complete source details | 0 / 5 scoped issue records | Commands, scope, memberships and artifacts are retained; private copies and historical human sign-off are unavailable. |
| Cross-artifact consistency | 0 / 5 scoped issue records | Corrected active descriptions; the withdrawn predecessor records remain explicitly historical. This is not a global certification of private materials. |
| Data-quality controls | 0 / 3 audited boundaries | Calibration overlap guard, evaluated-component exclusion and protected-redraw membership checks. Remote homology is not discovered by the exact-identity calibration guard. |
| Conclusion support | 0 / 5 scoped conclusions | Limited retrospective claims; no equivalence inference from a crossed-zero interval, universal optimum or new blind confirmation. |

| Presentation category | Observed defects remaining | Assessment |
|---|---|---|
| Analytical clarity | 0 / 5 scoped explanations | Outcome, interval unit, historical/current status and limitations stated together. |
| Visual and interaction consistency | 0 / 1 new table | Desktop browser rendering inspected; no new mobile interaction certification. |
| Usefulness and completeness | 0 / 5 scoped issue descriptions | Each issue has a repair or explicit evidence boundary. New independent confirmation, complete historical endpoint calibration reconstruction and signed review remain open evidence needs. |

Zero observed defects is not a claim that every historical experiment or unseen artifact has been verified. These overlapping categories must not be summed into an accuracy percentage. The current review is suitable for the stated retrospective claims, not for reinstating the withdrawn superiority or independence claims.

Validation: 905 scientific/API/documentation tests passed, six skipped; 23 Wiki tests and the production structure audit passed locally. Five skips concern unavailable legacy Markdown Wiki drafts, not the current HTML pages. Four independent receipt-summary regression tests also passed after the final bootstrap-setting alignment.

### Production identity reconciliation

The final deployment check found that the development and production study bundles have different binary hashes and fit timestamps, despite identical reported scales. Both are preserved explicitly: `inventory-development.json` records the reanalysis checkout; `inventory.json` records the **actual production asset**, fitted 2026-10-15T09:42:28Z. Independent recalculation against production also reproduces slope, intercept and SD exactly. This is a separate production check, not an assumption that the two files are identical.

`source-files.json` records the analysis checkout. `source-files-deployment.json` records release 541fa8f. The differing executable source is `service.py`: the deployment adds seven response-metadata lines, captured in `service-deployment-delta.patch`; the fitting, replay and summarization sources match. The model card also reconciles its timestamp and byte count to production (18,130,344 bytes); `model-card-deployment-delta.patch` preserves that metadata-only correction. `production-api.json` records the actual HTTP response from revision 541fa8f: r=1 prediction, r=3 planning and the greedy_mean baseline. No weights were overwritten to reconcile these identities.
