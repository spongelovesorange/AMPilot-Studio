# Every number a candidate carries, and where it comes from

A reviewer's first question about a designed peptide is not "what is the number" but "who
computed it, by which published method, and how far can it be trusted". This file answers
that for every quantity AMPilot reports, and records which of them currently rest on an
in-house approximation rather than on a citable method.

It is an audit, not a claim of quality: where the honest entry is "invented here, no
published basis", that is what it says.

## 1. The four classes a number can be in

The metric registry (`backend/amp/evaluation/registry.py`) assigns every one of its 138
entries an `evidence_type`. The counts are the shape of the whole system:

| Class | Count | What it means |
| --- | ---: | --- |
| `CALCULATED_EXACT` | 83 | Counting. Residue counts, composition fractions, length. No method choice exists. |
| `CALCULATED_METHOD_DEPENDENT` | 41 | Computed, but the value depends on a published scale, pKa set or window. Two implementations can both be right and disagree. |
| `PREDICTED` | 6 | A model's output: AMP probability, Gram-negative probability, hemolysis risk, general toxicity risk, plus two meta-signals (model applicability, model disagreement). |
| `HEURISTIC` | 4 | Rules of thumb: protease motif map, oxidation watch, deamidation watch, manufacturability risk. |
| `DATABASE_REPORTED` | 2 | Nearest known AMP and novelty status, from the local catalogue. |
| `UNKNOWN` | 2 | Salt-retention evidence and wetlab evidence gaps: review artefacts, not measurements. |

Separately from the registry, a saved evaluation carries the **trained regressors' outputs**.
A real evaluation of one candidate contains six:

| Model | What it returns |
| --- | --- |
| `mic_random_forest_baseline` | predicted MIC, µM |
| `mic_gram_negative_random_forest_baseline` | predicted MIC, µM |
| `hc50_random_forest_baseline` | HC50 µM, plus a bounded risk derived from it |
| `hemopi2_hc50_external` | HC50 µM, from HemoPI2 |
| `hemolysis_percent_random_forest_baseline` | percent lysis at 25, 50 and 100 µM |
| `cytotoxicity_ic50_random_forest_baseline` | IC50 µM, plus a bounded risk derived from it |

Six further **rule proxies are excluded from every evaluation** and recorded as excluded:
`amp_classifier_proxy`, `functional_label_proxy`, `species_mic_proxy`,
`hemolysis_hc50_proxy`, `cytotoxicity_proxy`, `stability_half_life_proxy` — each with the
reason "Rule proxy, not a validated biological endpoint." A rule that invents a biological
endpoint is worse than a missing one, and this is the right call. The descriptors in §3 are
the same kind of thing and are **not** excluded, which is the inconsistency this audit found.

## 2. The trained regressors, measured

Held-out figures from the model cards in `backend/amp/data/model_cards/`. Spearman is how
well the model orders peptides it never saw; R² is whether the value itself means anything.

| Model | R² | Spearman | Train rows |
| --- | ---: | ---: | ---: |
| cytotoxicity IC50 | −0.138 | 0.392 | 273 |
| HemoPI2 HC50 (external) | −0.025 | 0.423 | 1540 |
| HC50, local | 0.098 | 0.433 | 569 |
| hemolysis percent | 0.151 | 0.402 | 3766 |
| MIC, *E. coli* | 0.053 | 0.507 | 4395 |
| MIC, Gram-negatives | 0.058 | 0.511 | 4919 |
| MIC, *K. pneumoniae* | 0.092 | 0.498 | 543 |
| MIC, pooled | 0.048 | 0.463 | 5601 |
| MIC, *S. epidermidis* | 0.037 | 0.523 | 783 |
| MIC, *S. aureus* | 0.116 | 0.439 | 3852 |
| MIC, Gram-positives | 0.032 | 0.482 | 4628 |

Three things have to be said about this table rather than left to be noticed.

**R² is not "at or near zero throughout".** It is at or near zero for eight of the nine. The
cytotoxicity model is at **−0.990**, which is substantially worse than predicting the mean of
the training set for every peptide. It can still order candidates — Spearman 0.467, mid-field
among the nine — but a reader who takes its IC50 as a concentration is reading a number with no
information in it. `docs/evaluation.md` understates this and is corrected to match.

**HemoPI2, the strongest published hemolysis predictor, scores like the local models here.**
R² −0.025, Spearman 0.423, against the local MIC models' 0.463–0.523. HemoPI2 reports AUC
0.888–0.921 for *classification* on its own benchmark and beats HAPPENN, PeptideBERT and
Plisson et al. (all ≈0.74) there. On this deployment's held-out peptides, as a *regressor*, it
lands where everything else lands. That is the single most useful fact for deciding whether to
adopt another external model: authority in the literature did not transfer into accuracy on
this data, and the only way to know for the next one is to run it on peptides with measured
values here.

**The in-house HC50 model is no longer the weak one, and that has not changed which model
answers the endpoint.** It ranked 0.195 when this paragraph was first written, below the 0.25
floor, which is why HemoPI2 answers HC50. After fitting in log10, adding amino-acid composition
and adopting the right-censored bounds it ranks **0.433**, against HemoPI2's 0.423. Those two
numbers must not be read as a ranking of the two models: they come from different held-out sets
(195 peptides against 213), and HemoPI2's own 95 % interval, [0.306, 0.527], contains ours
comfortably. On the evidence that exists they are indistinguishable. **HemoPI2 remains the model
of record** — a published, externally validated program is the right default when nothing
distinguishes it from a local baseline, and switching on an unpaired comparison is the mistake
this document exists to prevent. The paired comparison on the peptides both models were scored
on has not been run; until it is, no claim is made in either direction.

## 3. The method-dependent descriptors, audited against their published definitions

These are shown to the researcher as peptide properties. Several are named after a published
index while computing something else. The `method_id` column is what the registry currently
declares.

| Descriptor | `method_id` | Published definition | Verdict |
| --- | --- | --- | --- |
| Aliphatic index | `ikai_1980_aliphatic_index` | Ikai (1980): A% + 2.9·V% + 3.9·(I%+L%) | **Correct**, and now named after Ikai. |
| Instability index | — | Guruprasad (1990), dipeptide instability weights | **Correct**, corrected earlier from a composition proxy. |
| Net charge, pI, charge curve | `biopython_bjellqvist_pka` | Bjellqvist pKa set over ionisable side chains and free termini | **Correct** — Biopython's `ProteinAnalysis`/`IsoelectricPoint`. The id and the `canonical_implementations` note now name the same pKa set. |
| Average MW, m/z | `residue_mass_sum_less_water_per_bond` | Sum of residue masses less one water per bond | **Correct**, and *not* a proxy. Renamed, because "proxy" tells a reader to distrust an exact number. |
| GRAVY | `kyte_doolittle_gravy` | Kyte–Doolittle mean hydropathy | **Correct.** |
| Extinction coefficient | `pace_1995_molar_coefficients` | ExPASy ProtParam, using the Pace et al. (1995) molar coefficients: Trp 5500, Tyr 1490, cystine 125 M⁻¹cm⁻¹ | **Correct.** The code uses those three coefficients exactly, and reports the reduced and cystine-assumed forms separately. |
| **Hydrophobic moment α / β** | `kyte_doolittle_moment_whole_sequence` | Eisenberg (1982/1984): vector sum of the **consensus-scale** hydrophobicities around the helical wheel at 100° (180° for β), taken over a **sliding window** (commonly 11 residues) with the maximum reported; ⟨μH⟩ ≳ 0.20 suggests an amphipathic helix | **Wrong on two counts.** The vector sum and the 100° angle are right — that was fixed after an earlier version ranked poly-lysine above melittin. But it uses the **Kyte–Doolittle** scale, whose range (−4.5…+4.5) is nothing like the consensus scale's (−1.76…+0.73), so the value cannot be compared with any published ⟨μH⟩ or with the 0.20 threshold. And it averages over the **whole sequence** instead of taking a window maximum, so an amphipathic segment inside a longer peptide is diluted away. |
| **Boman-like index** | `local_composition_binding_heuristic` | Boman (2003): sum of the Radzicka–Wolfenden cyclohexane→water transfer free energies of the side chains, divided by residue count, in kcal/mol; >2.48 indicates high protein-binding potential, <1 a strong antimicrobial with few side effects | **No published basis.** The code is `0.5 + 2.0·charged + 1.2·aromatic − 0.8·hydrophobic` with constants chosen here. It shares the name and the units of nothing. The published thresholds do not apply to it, and the name invites exactly that mistake. |
| **Solubility descriptor** | `local_solubility_heuristic` | CamSol (Sormanni & Vendruscolo) and Protein-Sol are the standards | **No published basis; the sign error is fixed.** It was `0.75 − abs(mean hydropathy)/10 + abs(charge)/20`, which penalised a strongly *hydrophilic* peptide as hard as a hydrophobic one: poly-N at hydropathy −3.5 scored 0.42 while poly-A at +1.8 scored 0.59. The absolute value is gone from the hydropathy term and kept on charge, where it belongs. Still a heuristic, and declared as one. |
| **Aggregation descriptor** | `local_aggregation_heuristic` | AGGRESCAN, TANGO, Waltz, Zyggregator (sequence); Aggrescan3D/CamSol (structure) | **No published basis.** `0.7·(aliphatic fraction) + 0.3·(longest aliphatic run / length)`. Kept as a rule of thumb and renamed to say so. |

## 4. Fixed: the hemolysis dose series could fall as the dose rose

`_hemolysis_curve` (`backend/amp/tools/predictors.py`) asks the percent-lysis regressor for a
value at 25, 50 and 100 µM by passing the concentration as two more features (`log10(c)` and
`c`) and clipping the answer to [0, 100]. Nothing constrains the three values to rise.

Measured over every saved evaluation: **194 of 316 candidates (61%)** carry a series in which
percent lysis *falls* as concentration rises. The worst is AMP-c093c0-014 at
62.36 % → 48.33 % → 52.25 % for 25 → 50 → 100 µM: a 14-point drop for a doubling of dose.

Percent lysis cannot decrease with concentration. It is not a modelling judgement to defend
and a wet-lab reader sees it at a glance.

The reported series is now the isotonic projection of the model's own three points — pool
adjacent violators, which is the exact least-squares non-decreasing fit and needs no
dependency. A running maximum would also be monotone and would be the wrong choice: it keeps
the highest point and lifts everything after it, so that candidate would read 62.36 % at both
25 and 50 µM. The projection moves both, which is what "this model could not order these
doses" actually looks like, and it leaves an already-monotone series untouched.

It is not repaired quietly. When the projection has to move anything, the prediction carries
`dose_response_was_not_monotonic` with the raw percentages, the size of the largest move and a
line saying the dose response is unresolved for that peptide. Repairing it silently would
launder the one thing a reader needs to know, however plausible the fitted numbers look.

## 5. What the field uses, and what is adoptable here

Surveyed because "more authoritative" is only worth doing if the authority is runnable
offline, licensed compatibly with this repository's Apache-2.0, and citable.

| Need | Field standard | Adoptable here |
| --- | --- | --- |
| MIC against named pathogens | **APEX** (de la Fuente-Nunez lab; *Nat. Biomed. Eng.* 2024). 11 ESKAPEE/WHO pathogens incl. *K. pneumoniae*, *P. aeruginosa*, *A. baumannii*, MRSA, VRE. µM, ≤50 aa, 8-model ensemble. Held-out R² 0.520, Pearson 0.706, Spearman 0.582; prospectively on measured peptides Pearson 0.448, **Spearman 0.404**. | **Yes.** MIT licence. Weights are ~100–200 MB (one file alone is 35.9 MB), so they must be fetched like the existing regressors, not committed — the 11 MiB push cap forbids it. Does not cover *S. epidermidis*. Note the prospective Spearman sits inside this deployment's current range. |
| Peptide descriptors | **modlAMP** (Müller et al., *Bioinformatics* 2017, 33:2753). `GlobalDescriptor` gives boman_index, aliphatic_index, instability_index, charge, isoelectric_point, aromaticity, hydrophobic_ratio, MW; `PeptideDescriptor.calculate_moment` gives the hydrophobic moment with window, angle and 40+ scales including Eisenberg. | **Yes.** BSD-3-Clause, compatible with Apache-2.0. Needs numpy/scipy/scikit-learn/pandas, all present. This replaces the Boman and hydrophobic-moment implementations above with the published ones and gives a second opinion on charge and pI. |
| Peptide descriptors (alternative) | **peptides.py** — pure Python, same descriptor set, port of the R `Peptides` package. | **No.** GPL-3.0. This repository is Apache-2.0; importing it would impose GPL-3 on the distributed work. |
| Hemolysis | **HemoPI2** (*Commun. Biol.* 2025). AUC 0.888 RF / 0.921 hybrid, against HAPPENN 0.736, PeptideBERT 0.739, Plisson et al. 0.740. | **Already in use.** Nothing better was found. |
| General peptide toxicity | **ToxinPred 3.0** (Raghava group). Binary toxic/non-toxic, accuracy 0.827, MCC 0.654 on 5518+5518 peptides. | Possible **addition**, not a replacement: it is a classifier, not an IC50 regressor. There is no authoritative mammalian-IC50 regressor to replace the local one with. |
| Aggregation | AGGRESCAN (sequence, experimentally grounded, benchmark accuracy ≈0.80 against TANGO 0.65 and Waltz 0.75); Aggrescan3D/4D for structures | **No.** Sequence AGGRESCAN is web-only; Aggrescan3D standalone is MIT but needs a 3-D structure and is Python 2.7. A 12–24-residue designed peptide has no structure here. |
| Solubility | CamSol 3.0, CamSol-PTM, Protein-Sol | **No.** Web servers under academic licence; not distributable offline. |
| Peptide half-life | **PlifePred** (blood), **HLP** (intestine-like), both Raghava group with public repositories | Possible addition. The existing `stability_half_life_proxy` is already excluded, which is correct; these are what would replace it if half-life is wanted. |
| AMP / non-AMP classification | Macrel, amPEPpy, AMPScanner v2, ampir, AI4AMP, AMPlify; the global-microbiome survey (*Cell* 2024) required agreement across six of them | Relevant only if a classification step is added. AMPilot generates with a local model and does not classify. |

### Benchmarks worth citing, and the caveat that goes with them

- **AMPBench-MT** (arXiv 2607.25518): 161 endpoint-specific evaluations under a
  sequence-homology-controlled split. Two findings bear directly on the choices above —
  frozen protein-language-model embeddings had the **largest** errors for MIC regression while
  classical machine learning stayed competitive, and the signal for **HC50 and selectivity is
  weaker than for potency**. The local HC50 model failing its gate at Spearman 0.195 is
  consistent with the endpoint, not only with the model.
- **Tabular in-context learning** (arXiv 2608.30337): 330 interpretable descriptors with
  TabPFN reach mAP-5 77.8 % against a previous best of 72.1 %, beating multimodal
  structure-conditioned models, and ten physicochemical scalars recover 91 % of that. More
  evidence that descriptors plus classical models are the right shape for this problem.
- **PathoMIC** (arXiv 2608.26228): 74,751 reported MIC measurements over 424 pathogen
  species — the largest unified MIC resource, and the obvious retraining set. Its own result
  is that gains for entirely unseen species remain modest.
- **Negative-data bias** (Sidorczuk et al., 2022): AMP prediction benchmarks are biased by how
  negative sets are drawn. Any accuracy or AUC quoted for an AMP classifier, ours or anyone
  else's, has to be read with this.

## 6. What this audit says to do, in order

**Done.**

1. The hemolysis dose series is projected onto a non-decreasing curve and says when it had to
   be, with the raw points. §4.
2. `docs/evaluation.md` names the cytotoxicity model's R² instead of covering it with
   "at or near zero throughout", and puts it beside the homology-controlled benchmark's
   finding that HC50 and selectivity carry less signal than potency. (The figure written here
   then was −0.830; the regressors were retrained again in `4123b5c` and it is −0.99. §19.)
3. The solubility heuristic no longer reads a hydrophilic peptide as the less soluble one.
4. No `method_id` says `proxy` or `aegis_` any more. Five name the publication they implement
   (Ikai, Bjellqvist via Biopython, Kyte-Doolittle, Pace et al., and the exact residue-mass
   sum); four name themselves local heuristics and are declared as such in
   `canonical_implementations`. `tests/science/test_a_method_id_names_the_method.py` holds
   both directions: a verified method may not be called a proxy, and a heuristic may not
   borrow a published index's name.

**Left, in order.**

5. **The hydrophobic moment is still Kyte-Doolittle over the whole sequence.** Its name now
   says so, which stops it being read as Eisenberg's, but the fix is to compute Eisenberg's:
   consensus scale, window maximum. modlAMP's `PeptideDescriptor.calculate_moment` is the
   adoptable implementation and would also give the published Boman index, replacing the
   composition heuristic. That is a new dependency (BSD-3, compatible) and it changes numbers
   researchers have already seen, so it is a decision rather than a correction.
6. **Then evaluate APEX**, by running it on peptides with measured MIC values here and putting
   its numbers beside the current models'. HemoPI2's result in §2 is the reason to measure
   rather than assume.

## 7. What a 21-agent sweep found, and what survived checking

A fan-out audited ten metric domains against the literature, each with an independent refuter
whose only job was to break the audit's findings and check every citation it gave.

**The sweep is about one-third trustworthy, and that number is the first finding.** Of 201
claims, the refuters overturned 72 and flagged 60 citations or measurements as unverifiable.
Several were invented *code* facts: that the extinction coefficient is "byte-for-byte
Biopython's `molar_extinction_coefficient`" where there is no Biopython call at all; that
`Bio.Align.PairwiseAligner` is "already imported throughout this codebase" where it is
imported nowhere; that 733 candidate sequences were recovered from the live store where the
reproducible count is 8. One load-bearing unit error: HemoPI2's MAE of 0.786 was called
"about 2.2-fold" and used to argue parity with the local models, but the target is
pHC50 = −log10(HC50), so 0.786 is 6.1-fold. Nothing from that sweep is recorded here unless
it was verified first-hand against the code.

### Verified first-hand

**Fourteen charge metrics are declared and nothing computes them.** `net_charge_ph_` appears
exactly twice in the tree, both times in `registry.py:93` and `:130` — the definitions
themselves. No producer, no consumer, no test. One of them, `net_charge_ph_7_4`, is declared
`display_priority="core"`. What is actually produced is a differently-named 21-point
`charge_curve`.

**Twelve ML feature families were declared, nothing computed them, and the registry
advertised their total in every saved evaluation. Fixed.** `ml_feature_family_aac`, `_dpc`,
`_tpc`, `_ctd`, `_pseaac`, `_autocorrelation`, `_qso`, `_conjoint_triad`, `_kidera`,
`_atchley`, `_z_scale`, `_vhse` had zero implementation outside the registry — and
`profile_registry_summary()` summed their nominal sizes into
`ML_FEATURE_BANK_V1.expanded_feature_slots: 9838`, which travelled into **55 saved
evaluations**. The software told a reader it had a 9,838-slot descriptor bank and computed
none of it. The only consumer of the number was a test asserting it was at least 9,000, so
the claim had a guard holding it up rather than one checking it.

What the models actually consume is the 14-scalar list at
`backend/amp/tools/predictor_training.py:41`: length, molecular_weight, net_charge,
isoelectric_point, hydrophobicity, **hydrophobic_moment**, amphiphilicity_index,
aromatic_ratio and the rest. The registry now declares that list, imported from
`FEATURE_NAMES` rather than restated, as `MODEL_INPUT_V1` — so the declaration and the models
cannot come apart again. `expanded_feature_slots` and `registered_family_count` are gone, and
a test refuses to let any profile count capacity instead of things produced.

That list raises the priority of §6 item 5. The hydrophobic moment is not only displayed —
it is a *model input*. Its defect (Kyte-Doolittle scale, whole-sequence mean rather than
Eisenberg's consensus scale over a window maximum) therefore propagates into every MIC, HC50
and IC50 prediction this software reports, not just into the descriptor table. Replacing it
means retraining and re-evaluating the nine regressors, which is why it is a decision and
not a correction.

**The researcher-facing charge cannot represent an amidated peptide.**
`backend/studio/research.py:399` calls `ProteinAnalysis(seq).charge_at_pH(environment_ph)`
with no terminus argument and hardcodes the assumption "Unmodified linear peptide with free N
and C termini". `candidate_evidence_dossier.py` does model both caps and has tests for it, but
that is not the path that produces `summary['charge']` and `summary['pi']`. Most synthetic AMPs
are C-terminally amidated, which removes a negative charge.

**A second, uncited pKa table. Fixed.** `candidate_evidence_dossier.py` carried
`{K 10.5, R 12.5, H 6.0, D 3.9, E 4.1, C 8.3, Y 10.1}` — side chains only, no termini, no
source, matching none of Bjellqvist, EMBOSS, CRC 96th or Thurlkill. It powered every
*positional* charge descriptor: centroid, dispersion, asymmetry, linear moment, the sliding
profile and the two terminal windows. So a candidate's charge centroid and its net charge were
titrated from different tables and the record gave a reader no way to tell.

Biopython returns only a total, so a separate per-residue implementation is justified; a
separate pKa set was not. The values are now read out of the installed Biopython — the same
module object `ProteinAnalysis.charge_at_pH` titrates — rather than retyped. The test is
arithmetic rather than a comparison of two tables: the per-residue values plus the terminal
contributions must rebuild `charge_at_pH` to 1e-9, on eight peptides including ones that
trigger Biopython's residue-specific N- and C-terminal overrides, at every pH from 2 to 12
that the charge curve plots. Two implementations that agree to 1e-9 across that range are on
one table, and nothing else makes that true. Measured: for melittin the side chains sum to
4.9924 and the whole peptide is 4.5499, the −0.4425 difference being exactly the free termini
(Nterm 7.5 gives +0.5573 at pH 7.4, Cterm 3.55 gives −0.9999).

**The registry is a parallel vocabulary, and that is the finding — not that the quantities
are missing.** Measured over all of them: 106 of the 138 declared metric_ids appear nowhere
outside `registry.py`. But most of those *quantities are produced*, under different key names
— a real saved candidate carries 438 distinct keys, in which `aa_count_*` is `residue_counts`,
`group_count_*` is `group_composition`, `net_charge_ph_*` is `charge_curve` plus
`key_charge_points`, `molecular_weight_average` is `estimated_molecular_weight`, `mz_z1` is
`theoretical_mz` and `repeat_motif_scan` is `repeated_motifs`. So "106 metrics do not exist"
would be as wrong as the sweep's own overclaims. What is true is narrower and still serious:
a declaration carries no link to the thing produced, so nothing can check that a declared
metric exists, which is how 9,838 phantom feature slots survived. Of ten metric_ids sampled,
six appear nowhere outside `registry.py` (`molecular_weight_average`, `molecular_formula`,
`mz_z1`, `net_charge_ph_7_4`, `repeat_motif_scan`, `protease_rule_map`) and four do
(`charge_density`, `aliphatic_index`, `boman_like_index`, `hydrophobic_moment_alpha`). So the
stronger claim the sweep made — that no metric_id is ever used as a key — is false, and the
weaker one matters more: a declared metric is not evidence that the quantity exists, and the
138 entries `metric_catalog_rows()` returns cannot be read as 138 measurements. §1's table
counts declarations, not production.

### Open, not yet verified

The sweep's substantive claim about the pKa set itself — that Bjellqvist is the field outlier
for short cationic peptides, that ExPASy's own documentation disclaims it for small and highly
basic proteins, and that it is systematically the lowest of four sets by 0.4–0.8 charge units
at pH 7.4 — is plausible, specific and was upheld by its refuter, but the benchmark figures it
rests on have not been checked against the primary sources here. It is the next thing to
verify, not the next thing to act on.

## 8. Net charge: what the field reports, and what we were reporting

The pKa question was put to four independent verifiers against primary sources. One result
changed the plan, and it was not the one the question was about.

### The field reports two different quantities and calls both "net charge"

Pulled from the records themselves, not from a review:

| Source | melittin | magainin-2 | Rule |
| --- | ---: | ---: | --- |
| APD (AP00146 / AP00144) | **6** | **3** | integer only, no pI — and **not reproducible from any formula**: His is +1 in histatin-5 (AP00505, reported 12, which needs all seven) and 0 in magainin-2 and buforin II. Hand-annotated. |
| DRAMP (03002 / 02271) | **5** | **4** | (K+R+H) − (D+E), His always +1, and the record says "C-terminal Modification: Not included yet", so melittin's natural amide is dropped |
| DBAASP (DBAASPR_360) | — | **3.00** | documented: "the sum of charges of charged amino acid residues (K, R, D, E) ... at neutral pH" — His excluded. Its *pI*, though, goes through pepcalc, which **does** include His: one record, two rules. |
| Mason et al., *AAC* 2006;50:3305 Table 1 | — | **+4** at neutral, **+5** at pH 5.5 | integer "nominal charge"; the difference is the His switch, and the table notes the peptides "are all C-terminally amidated, contributing one extra positive charge" |
| *AAC* doi:10.1128/AAC.00342-11 Table 2 | **6.0** | — | fractional Henderson-Hasselbalch, CRC pKa — the `.1` on its other entries is a single His at pH 7 |
| **this deployment, before** | **4.550** | **2.585** | Bjellqvist Henderson-Hasselbalch at pH 7.4, **unlabelled** |

Our number matched nothing a reviewer had seen. Both quantities are now reported, each with
its rule beside it: `formal_charge` with `FORMAL_CHARGE_RULE`, and the existing fractional
value with `charge_method` naming its pKa set. `formal_charge` reproduces APD's 6 for melittin
(with the amide) and APD's and DBAASP's 3 for magainin-2 exactly. It is signed, because
anionic AMPs exist.

**Never report a pI of 14.00.** DBAASP's Melittin-AMD shows it and so does the *AAC* table
above: it is pepcalc's bisection upper bound for a peptide with no acidic group, an algorithm
artefact rather than a measurement.

### Bjellqvist is the wrong set for this peptide class, and changing it is not a correction

Verified verbatim on ExPASy's own Compute pI/Mw page: the set "w[as] defined by examining
polypeptide migration between pH 4.5 to 7.3 in an immobilised pH gradient gel environment",
that "[p]rediction of protein pI for highly basic proteins is yet to be studied and it is
possible that current Compute pI/Mw predictions may not be adequate", and that "pI predictions
for small proteins can be problematic". All three apply to a 12–24-residue cationic peptide,
and the calibration window does not contain its pI. Biopython hardcodes this set with no
option, and this deployment inherited the default rather than choosing it. (Two corrections to
the sweep that raised this: R `Peptides` defaults to **EMBOSS** for `pI` and Lehninger only for
`charge`, not Lehninger for both; and Biopython applies residue-specific terminal pKa for only
seven N-terminal and two C-terminal residues, everything else falling back to Nterm 7.5 /
Cterm 3.55 — on a short peptide the termini are a large share of the titratable groups.)

But the fractional charge is a **model input**. Measured over the 25,585-sequence shipped
catalogue, swapping the set moves net charge by a median of 0.44 and up to 1.94, and pI by a
median of 0.57, and that propagates:

| What it crosses | Crossings |
| --- | --- |
| `charge_optimum` ACTIVITY_OPTIMUM | 481 / 25,585 (1.9 %) |
| `charge_optimum` HEMOLYSIS_CLIFF_CHARGE | 122 / 25,585 (0.5 %) |
| screening `min_net_charge` (worst at ≥ +3) | 719 / 25,585 (2.8 %) |
| screening `max_predicted_mic_um` (≤ 16 µM) | 149 / 2,000 (7.5 %) |
| screening `min_predicted_hc50_um` (≥ 100 µM) | 147 / 2,000 (7.4 %) |
| **MIC predictions that change at all** | **1,886 / 2,000** |

The nine regressors were trained on Bjellqvist charges, so feeding them another set at
inference would hand them a feature distribution they never saw — worse than a questionable
but consistent set. Changing it therefore means retraining, and it belongs in the same retrain
as §6 item 5, the hydrophobic moment, which is a model input for the same reason. One retrain,
both corrections, with the held-out figures regenerated.

## 9. The hydrophobic moment, the retrain, and a pI that was a search ceiling

### The moment is Eisenberg's now, through the implementation the field publishes with

modlAMP (Müller et al., *Bioinformatics* 2017;33:2753, BSD-3-Clause, pinned 4.3.3) computes it:
`PeptideDescriptor.calculate_moment`, Eisenberg's normalised consensus scale, maximum over an
11-residue window, 100° for a helix and 180° for a strand. All three parameters were wrong
here — Kyte-Doolittle, whole-sequence mean, and a "beta moment at 160 degrees" that is neither
periodicity — and all three change the number.

| Peptide | before | after |
| --- | ---: | ---: |
| melittin | 1.229 | 0.574 |
| magainin-2 | 1.456 | 0.689 |
| pexiganan | 1.893 | 0.794 |
| **poly-lysine** (non-amphipathic control) | **0.367** | **0.031** |

The published threshold — ⟨μH⟩ ≳ 0.20 suggests an amphipathic helix — now separates the three
real AMPs from the control. Before, poly-lysine at 0.367 cleared it: the textbook negative
control would have been called an amphipathic helix. Ordering was already right; magnitude was
not, and the threshold is about magnitude.

**A model input changed by a factor of two and 1,923 tests passed.** Nothing asserted any
moment value. `tests/science/test_the_hydrophobic_moment_is_eisenbergs.py` now does, including
the threshold test and the poly-lysine control.

### The retrain, and why it did not make the models better

`hydrophobic_moment` is one of the fourteen `FEATURE_NAMES`, so the nine regressors were
retrained. Rankings moved in both directions by at most 0.043 — up for HC50, percent lysis,
MIC vs *E. coli* and MIC vs Gram-negatives; down for *S. epidermidis*, *K. pneumoniae* and
cytotoxicity; unchanged for the pooled MIC. No model crossed the 0.25 ranking floor, so which
endpoints may carry a threshold is unchanged. A random forest fits whatever feature it is
given; a correctly scaled descriptor carries no more information about MIC than a wrongly
scaled one when the two are near-monotone. The reason to fix it is the reported number and the
threshold, not the model. `docs/evaluation.md` carries the new table.

**What the retrain exposed.** `organism_model_decisions.json` gates which target-specific
models may serve, by a paired bootstrap on each target's own held-out split, served only where
the 95 % interval of the gain over pooled excludes zero. Nothing regenerates it — it is read by
`screening.py` and written by no script — so it still carries the pre-retrain measurements, and
K. pneumoniae's recorded gain was 0.1245 with a CI of [0.0092, 0.2466], barely excluding zero.
Meanwhile the screen chose between models by current held-out ranking alone, and the retrain
flipped that pair: K. pneumoniae fell to 0.4352 while Gram-negative rose to 0.4429, so a
request naming *K. pneumoniae* began being answered by a Gram-negative-pooled label. Two rules
answering one question, and the ad-hoc one was overriding the gated one. The gated decision now
wins — a model trained on the organism in the question outranks its class model, and ranking
decides only between models of equal specificity, which is what it was added for. **The stale
decisions file is still a real gap**: its evidence cannot be regenerated with the models it
gates.

### 18.9 % of catalogue pIs were Biopython's search ceiling

`IsoelectricPoint.pi` is declared `def pi(self, pH=7.775, min_=4.05, max_=12)` — bisection over
a fixed interval. A peptide still net positive at pH 12 converges on the ceiling, and 12.00
comes back looking like a measurement. The same artefact as pepcalc's 14.00 from §8, and not
an edge case: **4,706 of the 24,843 computable sequences in the shipped catalogue — 18.9 %, one
in five — report exactly 12.00.** Melittin and buforin II both do, each carrying arginine
(pKa 12.0) and no acidic residue at all.

`isoelectric_point_reading` now returns no value at either bound, with the reason attached, so
`pi` is `None` and `pi_note` says the peptide is still positive at pH 12 rather than offering a
number to compare against another peptide's real pI. `claim_review.py` reads `pi`, so this had
to be fixed at the reporting site and not only in the helper.

### Validated against published records

| Peptide | our formal charge | published | ⟨μH⟩ | amphipathic by the 0.20 threshold |
| --- | ---: | ---: | ---: | --- |
| melittin | +6 | 6 (APD AP00146) | 0.574 | yes |
| magainin-2 | +3 | 3 (APD AP00144, DBAASP 3.00) | 0.689 | yes |
| pexiganan | +10 | 10 (APD AP00952) | 0.794 | yes |
| buforin II | +6 | 6 (APD AP00308) | 0.807 | yes |
| poly-lysine | +12 | — (control) | 0.031 | no |

Four of four match the published integer exactly, and the threshold classifies all five
correctly.


## 10. Which sequences can actually be computed — and a crash I introduced

Asked whether every sequence now computes cleanly, so I swept the classes instead of
answering. Two of them did not, and the first was mine.

**A residue outside the twenty crashed the whole prediction.** modlAMP raises `KeyError` on any
residue its scale has no value for, so switching the moment to
`PeptideDescriptor.calculate_moment` in §9 turned `AKKAXKKAAKKA` into
`KeyError: 'X'` inside `predict_candidate` — no predictions at all for that candidate. X is
ordinary: UniProt sequences carry it, B and Z are ambiguity codes, U is selenocysteine, and
`normalize_sequence` passes all of them through. The previous implementation had scored an
unknown residue as 0 via `.get(aa, {}).get("hydrophobicity", 0.0)` and never crashed. **I
introduced this in this session and the question found it.**

The moment is now computed here over modlAMP's scale rather than by calling its descriptor
object — the scale is still read from the package and still cited, and
`test_it_matches_modlamp_on_every_standard_sequence` pins the arithmetic to the reference at
1e-6 in both directions, so it cannot drift. An unknown residue contributes 0, which is what
the scale having no value for it means.

**A one-residue peptide had a hydrophobic moment of 1.500 — above melittin's 0.574.** A moment
needs one full period of its angle: 3.6 residues at 100°, so four; two at 180°. Below that
there is no angular information and the result is just the magnitude of whatever
hydrophobicity is present, which would have ranked a 1-mer as the most amphipathic peptide in
a batch. It returns `None` now, and the three call sites that did `round(...)` on it were
fixed along with the stale text beside one of them, which still described Kyte-Doolittle over
the whole sequence.

### The sweep, after both fixes

| Class | formal | H–H | ⟨μH⟩ | pI | predictions |
| --- | ---: | ---: | ---: | ---: | --- |
| ordinary 12-mer | +6 | 5.593 | 0.636 | 10.70 | 11 rows |
| 8 aa | +4 | 3.547 | 0.570 | 10.48 | 11 rows |
| 5 aa | +2 | 1.552 | 0.335 | 10.00 | 11 rows |
| 3 aa | +2 | 1.552 | **none** — under one period | 10.00 | 11 rows |
| single residue | +1 | 0.555 | **none** | 8.75 | 11 rows |
| empty | 0 | 0.000 | none | **none** | 0 rows |
| 60 aa | +30 | 29.533 | 0.648 | 11.46 | 11 rows |
| 100 aa (past the model domain) | +50 | 49.483 | 0.648 | 11.69 | 11 rows |
| contains X | +6 | 5.593 | 0.588 | 10.70 | 11 rows |
| contains B/Z | +5 | 4.595 | 0.506 | 10.60 | 11 rows |
| contains U | +6 | 5.593 | 0.588 | 10.70 | 11 rows |
| lowercase | +6 | 5.593 | 0.636 | 10.70 | 11 rows |
| whitespace and newlines | +6 | 5.593 | 0.636 | 10.70 | 11 rows |
| two cysteines | +5 | 4.546 | 0.477 | 9.90 | 11 rows |
| all cysteine | 0 | −0.737 | 0.006 | 5.45 | 11 rows |
| nothing titratable | 0 | −0.392 | 0.013 | 5.57 | 11 rows |
| all acidic | −12 | −12.433 | 0.015 | **none** — below the floor | 11 rows |

Nothing crashes, and every value that is not computable says so instead of returning a number.

**Still not computable, and they say so rather than guessing:** a pI outside Biopython's
[4.05, 12] bisection range (§9), a moment under one period of its angle, and anything about a
C-terminally amidated peptide — `formal_charge` takes the flag and reproduces APD's melittin
with it, but no structured input carries it, so every candidate is computed as the free acid
and the order sheet is the one place that says so. That input is the remaining gap.

**Computed but not flagged here:** a 100-residue peptide is outside every model card's
`valid_sequence_length` of [5, 80] and the descriptors still compute. `_out_of_domain` marks
the predictions; the descriptor table does not repeat it.


## 11. Every value enumerated, not sampled

Told three times that every metric on every sequence has to use the field's most credible
method. The earlier sweeps covered ten *domains*, which is not the same thing, so this is the
enumeration: walk a real saved candidate and classify every leaf.

**A candidate carries 1,079 leaf values, 443 of them numeric.** The registry declares 138, so
it undercounts by a factor of three and cannot be the basis of a coverage claim. Of the 443:

| Declared evidence class | Count |
| --- | ---: |
| `CALCULATED_EXACT` | 185 |
| `CALCULATED_METHOD_DEPENDENT` | 127 |
| deterministic profile | 49 |
| rule-computed | 12 |
| heuristic | 1 |
| **no class in the path** | **69** |

Of those 69, most are bookkeeping that needs no evidence class — `model_count`,
`configured_output_count`, the registry's own self-description. Two groups were real, and one
of them was serious.

### A 0-1 score that looked like a probability and named nothing

The interface showed **"general toxicity 0.91 — Higher concern"**. Traced: it is
`cytotoxicity_ic50_random_forest_baseline`, 273 training rows, held-out R² **−0.830**, bounded
as `1 − min(IC50, 250)/250` from an IC50 of 22.5 µM. Three problems at once — the name says
general toxicity while the quantity is a mammalian cytotoxicity IC50; the registry declares
the field as `configured_model_adapter` while `external_model_summary.configured` is 0; and
0.91 was displayed with `evidence_type: PREDICTED` and nothing else.

That last part is the one that mattered. **HemoPI2 — published, peer reviewed — reaches the
same function and came out looking identical to a 273-row in-house regressor.** Eight of the
nine predictions here are this repository's own random forests with no citable paper and one is
published; the summary gave a reader no way to tell which they were looking at.

Every summary score now carries the model that produced it, its held-out rank correlation and
R², whether it clears the 0.25 ranking floor, and whether the method is published. Resolved
from the model cards by task, because the record the summary reads carries
`model_id: "AMP-Select pipeline"` — the pipeline, not the model — and no metrics at all. Where
no card matches, the correlation is `None` rather than a guess: the solubility score is a local
heuristic and attributing it to the nearest regressor by a loose word match would be worse than
saying nothing.

Measured after the change:

| Summary score | model named | held-out ρ | R² | published |
| --- | --- | ---: | ---: | --- |
| cytotoxicity | `cytotoxicity_ic50_random_forest_baseline` | 0.467 | **−0.990** | no |
| hemolysis | `hemopi2_hc50_external` | 0.423 | −0.025 | **yes** |
| HC50, in-house | `hc50_random_forest_baseline` | 0.229 | — | no — below the floor |
| solubility | none — local heuristic | `None` | — | no |

### The other group: exact values with no class in their path

`chemistry_dependent.exact_formula` (five elemental counts), `monoisotopic_mass` (1646.94295)
and `average_mass` (1648.0418) sit outside the evidence-class buckets, as do the five
`structure_propensity` values. The structure propensities turned out honest on inspection —
their `method` field reads "Residue-class fractions and simple amphipathic pattern signals",
the keys are `*_associated_fraction` rather than a claimed helix content, and the moment among
them goes through the one corrected function rather than a third implementation. The masses
and the formula are exact computations in a section named `chemistry_dependent`; they need
the class attached, which is the remaining item here.


## 12. Can APEX be validated here? No — and not for lack of data

The adoption of APEX was gated on one question: run it on our own peptides with measured MIC
and put the numbers beside ours. Four lanes assessed it, each with an independent checker.
The answer is that the comparison cannot be made, and the reason is worth stating precisely.

**We have the peptides.** 9,430 distinct sequences carry at least one measured MIC; 9,202 fall
inside APEX's input domain (≤50 residues, standard alphabet). Volume is not the problem.

**APEX predicts eleven named strains, not species.** Matching strictly by strain, our coverage
per strain runs 0–415 peptides and the union of all eleven is 745 — and the three zero counts
the first pass reported (E. coli AIC221, AIC222, MRSA ATCC BAA-1556) hold only under the
training filters: the catalogue does carry 221, 220 and 263 rows mentioning those strains,
which the `wet=1 ∧ uncensored ∧ 0.05–1000 µM` window removes. The checker was right to make
the filter explicit; the direction stands.

**The overlap is what kills it.** 8,671 of the 9,202 (94.2 %) trace to DBAASP. Reproducing
APEX's own inclusion rule — DBAASP source, median MIC ≤ 30 µM, ≤ 50 residues — gives 5,872
candidates where APEX reports using 5,093, i.e. 86.7 % of the same pool. Peptides satisfying
both "tested on one of APEX's eleven strains" and "not traceable to DBAASP" number **18**, of
which 3 also fall outside APEX's MIC rule. A rank correlation on 18 peptides means nothing,
and those 18 may be in DBAASP anyway — our source mask proves only that *we* did not take them
from it.

**And it cannot be resolved from the outside.** APEX's training sequences are not published;
the paper's data-availability statement is "available from the corresponding author on
reasonable request", and the repository ships only weights, architecture and `aaindex1.csv`.
The two honest routes are to ask the authors for the 5,093 DBAASP sequences and 988 in-house
peptides and diff by exact sequence plus an identity threshold, or to validate prospectively
on peptides measured here after APEX's snapshot.

**A third mismatch, independent of overlap.** Our MIC is a pooled minimum across laboratories,
media and strains — the catalogue's own limitation field says so — and 7,743 of our *E. coli*
readings record no strain at all. APEX outputs single-laboratory strain-specific values.
Scoring a strain-specific prediction against a pooled minimum mixes model error with
methodology.

**If APEX is adopted anyway, three silent failure modes have to be wrapped.** Its own code:
`utils.onehot_encoding` skips a residue outside the twenty rather than erroring
(`if a_seq[j] not in word2idx: continue`), so an X-containing sequence is silently truncated;
the weight paths are relative to the working directory
(`glob.glob('./APEX_pathogen_models/APEX_*')`), so from another cwd the glob returns nothing
and the ensemble loop never executes; and peptides over 50 residues are silently dropped from
the output, so any caller aligning the result CSV to its input list by position gets the wrong
MIC on the wrong peptide. The download itself would be 230.4 MB over 17 files, 230.3 MB of it
the eight weights — none committable under the 11 MiB push cap.

**So the honest statement for the wiki.** Adopting APEX would make the MIC prediction *citable*
— Nature Biomedical Engineering 2024, which eight of our nine predictions are not — without
making it *independently validated here*. We would be quoting its reported R² 0.520 /
Spearman 0.582 on its authors' 198 held-out in-house peptides, and its prospective Spearman
0.404 on 69 synthesised peptides. That is a real improvement in provenance and it is not the
same thing as a validation, and the difference belongs in the text rather than in a footnote.

### Corrected along the way

The checkers overturned several of the assessment's own numbers, and one of mine. `wet` is a
three-way field (`['no','yes','unclear']`) and every count above uses `wet=1` only; 1,297
censored readings are discarded by the `cen` filter and they are disproportionately the
APEX-relevant ones; `train_predictors.py --max-rows-per-task` defaults to **5,000**, so the
MIC models never see more than 5,000 of the 9,430 available rows regardless. And the claim
that our percent-hemolysis concentrations are the three densest in our own corpus is false:
the ranking is 100 µM (601), 50 µM (414), 200 µM (172), 25 µM (152) — we report 25 and not
200, and 200 is denser.

Two published HC50 regressors the earlier survey missed were also named — ConsAMPHemo
(*Protein Science* 2025;34(7):e70087) among them — so HemoPI2 may not be the only option after
all. Both are unverified here and are the next thing to check, not to adopt.

## 13. One rule, two copies, and a genus abbreviation that was not human

`HUMAN_CELL_LINE` separates cytotoxicity readings out of the MIC label set. It existed **twice**
— in `organism_classes.py` and again in `predictor_training.py` — and the two had already
diverged: the training copy had no `^o\.\s`, no `^m\.\s(skin|cells)` and neither
hepatocarcinoma nor pheochromocytoma. The copy deciding the training labels was the less
complete one.

Both led with bare initial branches — `^h\.\s`, `^j\.\s`, `^o\.\s` — which is what made
them wrong rather than merely divergent. A genus abbreviation beginning with H, J or O says
nothing about being human. Measured over the whole shipped catalogue: **15 of the 17 branches
matched nothing at all**, and the only two that matched anything matched exclusively microbial
growth-inhibition readings — H. parasuis (6), H. sativum (2), H. somni, H. ducreyi, H. annosum,
H. pulchellus, H. in, H. spp and O. cayaporum.

What the prefixes were for is the tissue abbreviations the import used to carry, "H. breast"
and "H. colon". None survives in the current catalogue, so they are matched by tissue word
now, with *H. sapiens* by name, and the named-tumour branches kept for a future import.

**Measured impact, not estimated.** I first wrote that this contaminated about 5 % of the
cytotoxicity model's 273 labels. That was wrong: the cytotoxicity model reads a separate
committed file, `data/cell_line_cytotoxicity.json`, and never drew from the catalogue. The
regex's only live effect was removing fourteen microbial readings from the MIC pool. Returning
them added three sequences to the pooled MIC model — 2,988 to 2,991 — and moved its held-out
ranking from 0.3978 to 0.3982. Everything else is unchanged. The lasting value is the single
definition, held by an identity assertion rather than an equality one, because an equal-looking
second regex is exactly the thing that drifts.


## 14. The first prediction with a paper behind it

The goal, stated plainly by the user: a predicted metric should trace to a named model and a
publication, not to one of our random forests. Eight of nine did not. Here is the first one
that does, and the honest inventory of what can and cannot follow.

### Macrel, adopted

> **Correction, recorded in §17.** The table below said the AMP probability was Macrel's "now".
> It was not. The adapter was written, carded and tested, and nothing called it: the column read
> "Not computed" for every candidate until §17 wired it in. The adoption was real; the claim
> that it had reached a researcher was not.

**Santos-Júnior CD, Pan S, Zhao X-M, Coelho LP. "Macrel: antimicrobial peptide screening in
genomes and metagenomes." PeerJ 2020;8:e10555, doi:10.7717/peerj.10555.** MIT, pip-installable,
pinned at `macrel==1.6.1`, runs offline, invoked as a subprocess. It was one of the six
classifiers the global-microbiome survey (*Cell* 2024) required agreement from, so it is a tool
the field uses rather than one that merely exists.

It gives two endpoints:

| | before | now |
| --- | --- | --- |
| AMP probability | `amp_classifier_proxy`, **excluded from every evaluation** as "Rule proxy, not a validated biological endpoint" | Macrel, published |
| hemolysis | HemoPI2 (published) + an in-house HC50 regressor withheld below the ranking floor | a second published opinion beside HemoPI2 |

So the AMP probability went from a number nobody was allowed to see to one with a paper behind
it. Checked against peptides a reviewer knows — a sanity check, not a held-out evaluation, and
the model card says so:

| Peptide | AMP probability | called AMP | hemolysis probability |
| --- | ---: | --- | ---: |
| melittin | 0.812 | yes | **0.990** |
| magainin-2 | 0.950 | yes | 0.911 |
| pexiganan | 0.960 | yes | 0.980 |
| buforin II | 0.743 | yes | 0.772 |
| poly-lysine (control) | 0.455 | **no** | 0.614 |
| poly-alanine (control) | 0.485 | **no** | 0.337 |

Melittin at 0.990 hemolytic is the one call a reader can check without a database.

**Its card carries no metrics of our own and must not.** We did not split its training data and
have no held-out figure for it; quoting the authors' as if it were ours is the error this audit
exists to prevent. A test asserts `metrics == {}`.

**Two of its behaviours are handled rather than inherited.** `--keep-negatives` is mandatory:
by default Macrel prints only the sequences it predicts *are* antimicrobial, so a batch of
sixteen candidates returns eleven rows — of six reference sequences the two controls were
absent from the default output entirely. And a sequence it does not answer for is reported as
missing, never defaulted, with the non-standard residues it refused to send named in the
receipt.

**One honest gap, recorded rather than papered over.** Matching results by sequence instead of
by row order has no failing test behind it. Measured on 1.6.1 with the flag, every
standard-alphabet sequence comes back — a 3-mer and a 60-mer included — in input order, so
positional pairing is behaviourally identical today. The sequence-keyed matching protects
against the program changing, not against anything observed. A contrived test forcing a
reorder would test the mock.

**A test flaw worth naming.** The first mutation run reported two false greens: removing
`--keep-negatives` and pairing by row order both passed every test. The adapter's on-disk cache
was answering, so the subprocess never ran. A cached test tests the cache. An autouse fixture
points the cache at `tmp_path` now and the suite's runtime went from 0.5 s to 2.6 s, which is
what running the program actually costs.

### What can and cannot follow

| Endpoint | Published option | Verdict |
| --- | --- | --- |
| AMP probability | **Macrel** (PeerJ 2020, MIT) | **adopted** |
| Hemolysis | HemoPI2 (*Commun Biol* 2025, GPL-3 by subprocess) + Macrel | **both published**; ConsAMPHemo (*Protein Sci* 2025;34:e70087) still unverified |
| MIC per pathogen | APEX (*Nat Biomed Eng* 2024, MIT) | citable but **not validatable here** — §12 |
| General toxicity | ToxinPred 3.0 | **GPL-3, and that is not a blocker**: this repository already runs HemoPI2 under GPL-3 by subprocess, which is not linking. The earlier verdict of "not adoptable" was wrong, and it is the next one to adopt — it would replace a score that is currently a cytotoxicity IC50 wearing the label "general toxicity" |
| Mammalian cytotoxicity IC50 | none | no authoritative IC50 regressor exists; only binary classifiers |
| Percent hemolysis at a concentration | none found | and our three concentrations are not the densest in our own corpus: 100 µM (601), 50 (414), 200 (172), 25 (152) — we report 25, not 200 |

The licence distinction is the part that changes the plan: **`import` of a GPL-3 library is
linking and is incompatible with this repository's Apache-2.0; invoking a GPL-3 program as a
subprocess is not.** `peptides.py` was correctly rejected on the first ground. HemoPI2 has
always been used on the second. ToxinPred 3.0 and anything else from that group is therefore
open, which widens what "use the field's method" can reach.


## 15. ToxinPred 3.0 evaluated and rejected, with the reason

The GPL-3 subprocess route from §14 opened ToxinPred 3.0 for the one endpoint that had no
published option: a "general toxicity" score that is currently a mammalian cytotoxicity IC50
wearing the wrong name. It was installed, made to run, and tested against peptides whose
answers are known. **It is not usable for this peptide class**, and the evidence is checkable
without a database.

Getting it to run took a dedicated interpreter: its pickled Extra Trees model was built by
scikit-learn < 1.3, whose tree node array has no `missing_go_to_left` field, so neither this
deployment's 1.6.1 nor the generator venv's 1.5.1 can unpickle it. A Python 3.10 environment
with `scikit-learn==1.2.2` and `numpy<2` loads it. That is the HemoPI2 pattern and it worked.

Then the panel, at its default threshold and ML model:

| Peptide | ToxinPred 3.0 | What is known |
| --- | ---: | --- |
| melittin | 0.82 Toxin | correct — it is the cytolytic bee-venom peptide |
| **magainin-2** | **1.00 Toxin** | **wrong way round** — magainin-2 is known for *low* haemolysis and scores above melittin |
| **nisin** | **0.70 Toxin** | **wrong** — nisin is a GRAS food preservative (E234), in cheese worldwide |
| LL-37 | 0.265 Non-Toxin | plausible |
| indolicidin | 0.725 Toxin | plausible, it is haemolytic |
| insulin B chain | 0.195 Non-Toxin | correct |
| **poly-lysine** | **1.00 Toxin, PPV 1.00** | saturated — Macrel calls it non-AMP at 0.455 and its Eisenberg moment is 0.031 |
| poly-arginine | 0.425 Toxin | 0.575 away from poly-lysine, which is chemically its near-twin |
| **poly-glutamate** | **0.45 Toxin** | an anionic homopolymer with no membrane activity |
| poly-A / poly-G / poly-S | 0.145–0.175 Non-Toxin | correct |

**Verdict: not adopted.** Taking it would replace a questionable in-house number with a
published number that calls a food preservative a toxin, ranks magainin-2 above melittin, and
gives a poly-lysine control a probability of 1.00 with a positive predictive value of 1.00. A
citation does not make a number right, and this is the case that shows the difference.

The dedicated environment (322 MB) and the package were removed. **The evaluation is the
deliverable**: "we tested it and here is why not" is a stronger thing to put on a wiki than
silence, and the method — run the candidate model on peptides a reviewer already knows, before
adopting it — is what let Macrel in and kept this out.

### What this leaves for the two toxicity endpoints

General toxicity and mammalian cytotoxicity IC50 have **no adoptable published method**, now
for a measured reason rather than an assumed one. The in-house regressor stays, with
its R² of −0.99 attached to every display (§11), and it no longer claims to be something else.
The registry metric was `general_toxicity_risk` with `method_id: configured_model_adapter` —
both halves wrong, since no external toxicity model is configured and the producer is our own
273-row IC50 regressor. It is `mammalian_cytotoxicity_risk` via
`local_cytotoxicity_ic50_regressor` now, and the interface column that read "Toxicity review"
reads "Mammalian cytotoxicity · local IC50 model, held-out R² −0.14". Both directions are
tested, including the Vue template, because the column header is what a researcher actually
reads.

## 16. Why the hemolysis concentrations stay at 25, 50 and 100 µM

They are not the three densest in our own corpus and that was worth checking. Over the 6,286
percent-lysis training rows, which carry 2,642 distinct concentrations: 100 µM has 597 rows
(9.5 %), 50 µM has 409 (6.5 %), **200 µM has 171 (2.7 %)** and 25 µM has 151 (2.4 %). So 200 µM
is better supported than 25 µM and is not reported.

That stays. A therapeutic AMP's MIC is typically 2–32 µM, so whether a peptide lyses red cells
at 25 µM is a question about its working concentration, while 200 µM is far above any dose
anyone would give. Swapping in the denser but decision-irrelevant point would be worse science
dressed as better provenance.

What was missing is the support travelling with the number. Each prediction now carries
`training_rows_at_concentration` — 151, 409, 597 against a total of 6,286 — so a reader
comparing the three points can see they are not equally supported. A test recomputes all four
counts from the rows the trainer assembles, so a re-import that moves them fails rather than
silently invalidating the note.

The totals above were 6,497 / 2,751 / 600 / 411 / 171 / 152 until 2026-10-15. They came down
when the endpoint filter described in §33 removed 211 cell-death readings this task had been
training on as haemolysis.

---

## 17. Macrel was adopted and wired to nothing

Section 14 recorded Macrel's adoption. It was wrong about the consequence.

`EXTERNAL_MODEL_NAMES` never named the Macrel card, so `predict_candidate` never called the
adapter, so no record carrying an AMP probability ever reached the evaluation summary. The AMP
probability a researcher read was **"Not computed"**, for every candidate, with Macrel
installed and its own tests green. Those tests tested the adapter, and the adapter worked.

This is the third time in this audit that *the instrument was verified instead of the result*.
The lesson is not "test more", it is: a prediction is done when it is on the screen a
researcher reads, not when the program that produces it returns a number.

Two further defects sat behind it, invisible until a value finally arrived.

**`research.py` excluded it as a rule proxy.** The filter was
`"proxy" in model_name or not output.get("train_size")`, and everything it dropped was labelled
"Rule proxy, not a validated biological endpoint". A program published by another group has no
training-set size *of ours*, because we did not train it. HemoPI2 escaped only by accident —
its card records the authors' 1 540 rows, read from their paper. Macrel's card deliberately
records none, because quoting the authors' own figure as if it were ours is the thing
§14 forbids. So the one model whose card was honest was the one the filter dropped.

The rule is now named, `why_a_model_output_is_not_evidence`, and gives its two judgements two
different reasons: a rule proxy is a formula with constants chosen here, and a local model with
no recorded training set has no artifact behind its number. A published program is neither.

**`_attribution_for` credited the number to the wrong model.** It resolved the producing model
by word overlap between the record's task text and every model card's task, and skipped any
card without a `spearman`. Macrel's card has none, so it was invisible to the search, and
Macrel's 0.95 was attributed to **HemoPI2** on the single shared word "hemolysis" — carrying
HemoPI2's rank correlation +0.4226 and R² −0.0253 with it.

A correct number under another model's name and another model's statistics is worse than a
bare number. Identity now comes off the record, which carried it all along in `model_id`; the
task search survives only as the fallback it was written for, where `model_id` names the
pipeline rather than a model. A model with no held-out figure of ours reports that absence and
why, and never borrows one.

What a predicted AMP probability now carries, end to end:

| field | value |
|---|---|
| `display_value` | 0.95 (magainin-2) |
| `model_name` | `macrel_amp_classifier_external` |
| `published_method` | `true` |
| `citation` | Santos-Júnior CD, Pan S, Zhao X-M, Coelho LP. *Macrel: antimicrobial peptide screening in genomes and metagenomes.* PeerJ 2020;8:e10555; doi:10.7717/peerj.10555 |
| `program_license` | MIT |
| `held_out_rank_correlation` | `null`, with `held_out_note` saying the split is the authors' own |

Two model cards also described the same thing two ways — HemoPI2 nests citation and licence
under `external_program`, Macrel carries them at the top level — and reading one shape made a
published model look unpublished. One accessor, `external_program_facts`, reads both, and a
parametrised test holds every external card to it.

---

## 18. The β hydrophobic moment was the α moment × 0.65

`hydrophobic_moment_beta_proxy` shipped `estimate_hydrophobic_moment(seq) * 0.65`. Eisenberg's
moment at the 180° strand spacing — the actual quantity — was already implemented one module
away and already used for the α angle.

Measured over nine reference peptides:

| peptide | α (100°) | shipped β | real β (180°) | error | real β/α |
|---|---|---|---|---|---|
| melittin | 0.5739 | 0.3730 | 0.3200 | +0.0530 | 0.558 |
| magainin-2 | 0.6888 | 0.4477 | 0.2527 | **+0.1950** | 0.367 |
| LL-37 | 0.9690 | 0.6298 | 0.8045 | **−0.1747** | 0.830 |
| indolicidin | 0.4452 | 0.2894 | 0.1991 | +0.0903 | 0.447 |
| pexiganan | 0.7936 | 0.5158 | 0.4473 | +0.0685 | 0.564 |
| buforin II | 0.8074 | 0.5248 | 0.5718 | −0.0470 | 0.708 |
| poly-K (10 aa) | 0.1259 | 0.0818 | **0.0000** | +0.0818 | 0.000 |
| poly-A (10 aa) | 0.0520 | 0.0338 | **0.0000** | +0.0338 | 0.000 |
| VKLFPVKLFP (10 aa) | 0.2048 | 0.1331 | **0.0000** | +0.1331 | 0.000 |

The real ratio spans 0.000–0.830 (mean 0.386) and the shipped number asserted 0.650 for every
peptide. Two consequences:

- **It could not rank.** A constant multiple preserves the α ordering exactly, so the "β"
  moment was a restatement of α, not a second structural view. The real one genuinely differs:
  at 180° melittin (0.320) sits above magainin-2 (0.253), while the scaling put magainin-2
  (0.448) above melittin (0.373).
- **It gave amphipathicity to sequences that have none.** All three controls got a nonzero
  value where the true moment is zero. This is the same defect as calling poly-lysine an
  amphipathic helix — fixed for the α angle in `4123b5c`, and missed here because the β path
  never went through the same implementation.

> **Correction.** The sentence that stood here said "a homopolymer has no periodicity at 180°,
> so its β moment is exactly zero". That is wrong, and the test written beside it passed on an
> accident. At 180° the direction alternates with each residue, so a constant scale value sums
> to **zero over an even-length window and to one residue's worth over an odd-length one**.
> `MOMENT_WINDOW` is 11, which is odd, so poly-K is 0.0000 at length 10 and
> **|h_K| / 11 = 1.5 / 11 = 0.1364** at every length from 11 up. The three controls in the
> table are all ten residues long, which is why they read zero — parity, not a property of
> homopolymers. The defect in the 0.65 scaling is unchanged (0.0818 against a true 0.0000 for a
> length-10 poly-K), but the general claim was overstated.
> `test_the_beta_moment_of_a_homopolymer_is_a_parity_question_not_a_zero` now derives the rule
> and checks it against the code at every length from 6 to 15.

Both metrics now take their method text from `MOMENT_METHOD`, so the description cannot drift
from the computation, and the registry declares them as Eisenberg's published method rather
than as a local heuristic.

---

## 19. Nine `method_id`s that named something other than the method

A `method_id` is a provenance claim. `test_a_method_id_names_the_method.py` banned `proxy` and
the `aegis_` prefix for naming no method. A third form outlived both: **`*_adapter`**.

| metric | said | runs | why it mattered |
|---|---|---|---|
| `molecular_weight_average` | `residue_mass_sum_less_water_per_bond` | element-formula sum | the named method exists nowhere in the backend |
| `monoisotopic_mass` | `mass_adapter` | element-formula sum | names a plumbing layer |
| `molecular_formula` | `formula_adapter` | per-residue element formulas | names a plumbing layer |
| `mz_z1`, `mz_z2` | `residue_mass_sum_less_water_per_bond` | **monoisotopic** mass + proton | 1.7 Da apart on a 3 kDa peptide — at z=1, finding your peak or not |
| `hydrophobic_moment_alpha/beta` | `kyte_doolittle_moment_whole_sequence`, declared a heuristic | Eisenberg, consensus scale, 11-residue window | tells a reader to distrust a number that deserves trust |
| `amp_probability` | `configured_model_adapter` | Macrel | hides the one peer-reviewed model in the stack |
| `hemolysis_risk` | `configured_model_adapter` | local HC50 regressor | hides that it is local |

The ban now covers `*_adapter`, which is the single check that would have caught all five of
those at once.

**`gram_negative_probability` is removed.** It was declared a core `WETLAB_CORE_V1` metric with
method `configured_model_adapter`, and nothing produced it or read it: `target_specific_score`,
the only field the summary could have filled it from, is never written anywhere in the backend.
A catalogue entry for a quantity nothing computes is the 9 838 phantom feature slots of §11,
one row wide. The gram-negative evidence that does exist is
`mic_gram_negative_random_forest_baseline`, declared through the MIC metrics.

### The average-mass table mixed two IUPAC editions

Carbon read 12.011 — the abridged 2021 value — beside H, N, O and S from the earlier table that
ExPASy ProtParam and the peptide-synthesis houses report against. That one digit was the whole
of a systematic disagreement with Biopython's independent implementation:

| peptide | carbons | ours (before) | Biopython | drift |
|---|---|---|---|---|
| poly-K | 60 | 1299.7561 | 1299.7383 | +0.0178 |
| magainin-2 | 114 | 2466.9318 | 2466.8972 | +0.0346 |
| melittin | 131 | 2847.4867 | 2847.4471 | +0.0396 |
| LL-37 | 205 | 4493.3248 | 4493.2629 | **+0.0619** |

With carbon at 12.0107 the table is one edition throughout and the agreement is within
±0.0004 Da on every peptide. **The monoisotopic masses were exact all along** — within 1e-5 Da
of Biopython — so no MS target was ever wrong. What the mismatch cost was a researcher checking
our sheet against ProtParam, finding a disagreement in the fourth digit, and having no way to
tell which number to trust. Both element tables now carry their source.

---

## 20. One quantity, two numbers, on screen: the HC50 column

The comparison table found its HC50 by taking the first prediction in the array whose value
carried an `hc50_uM`. That is the in-house baseline, because it is emitted earlier.
Every ordering decision in the product uses `endpoint_readings`, which picks per endpoint by
organism specificity and then by measured ranking ability — and therefore picks HemoPI2. When
this defect was found, HemoPI2 was the only hemolysis model here that ordered unseen peptides
better than chance: +0.4226 against the local baseline's +0.2293, which is below the 0.25 the
screen requires. That is no longer the gap — the local baseline now ranks +0.433 after log10,
amino-acid composition and the censored bounds — but the selection rule and the conclusion
below are unchanged, because the rule was never "prefer the external model", it was "prefer the
one measured to order better", and the two are now indistinguishable (§2).

For melittin the two disagreed **68-fold** when the defect was found, and **52-fold** today:

| | HC50 when found | HC50 now | source |
|---|---|---|---|
| on screen | 89.4 µM | 68.7 µM | `hc50_random_forest_baseline`, picked by array position |
| in the ranking | 1.3 µM | 1.3 µM | `hemopi2_hc50_external`, picked by ranking ability |

The safe-looking number was the one on screen, for the textbook cytolytic peptide. The column
now shows the reading the screen ranks on and names its model, and the array-order picker is
deleted rather than left behind.

`summarize_predictions` is deleted for the same reason. It had no caller anywhere in the
repository, and it computed `selectivity_index` as hc50/mic over whichever models won a
dict-overwrite race — **41.8 for melittin**, reading as a 41-fold safety margin, where the
gated path gives 0.603: below 1, correctly saying it lyses red cells before it inhibits growth.
The hemolysis model's own limitation text forbids exactly that conversion. Dead code that
computes a wrong headline is a landmine, not a harmless leftover.

Review signals were also trimmed to `label`/`status`/`display_value` on the way into the
comparison table, which stripped precisely the fields that answer "where is this from".
They now carry `model_name`, `published_method`, `citation` and the held-out figures.

---

## 21. The remaining published HC50 regressors, checked

§14 left two named but unverified. There are four, and none is adoptable. Each was checked for
the three things that decide it: an evaluation comparable to ours, an offline inference path,
and a licence.

**ConsAMPHemo** — Xie P, Yao L, Guan J, Chiang Y-C. *Protein Science* 2025;34(7):e70087;
doi:10.1002/pro.70087. Reports R² 0.653 and PCC 0.809 for ln(HC50) regression. Rejected on
three independent grounds:

1. **No licence.** The GitHub API returns 404 for `/license` on `Cpillar/ConsAMPHemo` and the
   repository metadata reports `license: null`. No licence granted means all rights reserved.
   This repository is Apache-2.0, and an iGEM project that ships a hard dependency on
   unlicensed code cannot answer "under what licence do you use it".
2. **No homology control on the regression split.** The paper: *"After training the regression
   model using 80% of the data from S_reg, the remaining data from S_reg is used as the test
   set."* CD-HIT is applied only to S3, a classification benchmark. So 0.653 is a single
   hold-out on 1 439 pooled DBAASP rows with no identity threshold — the same trap as APEX's
   0.582 (§12), and not comparable to our 80 %-identity transitive holdout.
3. **No inference path.** The README documents `train.py` and `evaluate.py` only. The XGBoost
   regressor weights are present (`Dataset/regression/model/XGB_model_Hemo.joblib`, 660 KB),
   but using them means reimplementing AAC, DPC, CKSAAGP, PAAC and PHYC exactly as the authors
   computed them, guessing the CKSAAGP gap and the PseAAC λ and weight. Guessing any of those
   feeds the model garbage silently. That is a reimplementation, not an adapter.

**AmpLyze** — arXiv 2507.08162. PCC 0.756, MSE 0.987, ProtT5/ESM2 residue embeddings with
cross-attention. No code repository, weights or web server named in the paper, and no split
description at all. Not checkable, so not adoptable.

**HemPepPred** — *Foods* 2025;14(23):4143. R² 0.57, R 0.76. Two blockers: the training data is
*HemoPI2's own collection* (3 147 DBAASP + 560 Hemolytik rows), so it is not an independent
second opinion on the endpoint HemoPI2 already answers here; and it is distributed as a web
server (`hem.cqudfbp.net`) with no code release found, which fails the offline requirement.
Its feature family is also the one AMPBench-MT (§7) finds worst for peptide regression.

**BERT-HemoPep60** — surfaced during the same search; transformer with domain adaptation, not
yet checked. It is the next one in line, not a candidate for adoption.

So **HemoPI2 stays** as the HC50 model of record. It is not better than these in reported R² —
it is worse, at −0.03 — but its figure is one *we measured ourselves* on 213 peptides it had
never seen, and a rank correlation measured on unseen peptides is the only number here that
means what it says. A reported R² from an uncontrolled split is not a better number; it is a
differently-obtained one.


---

## 22. The stability endpoint: a gap, now declared as one

The stability field read **"Not computed"** for every candidate. That is not a transient
failure, and it took a sweep of all twenty evaluation-summary fields to see which ones were
empty and why:

| field | status | why |
|---|---|---|
| `amp_probability_label` | filled, §17 | Macrel |
| `hemolysis_review`, `general_toxicity_review`, `solubility_review` | filled | local regressors, figures attached |
| `salt_context` / `salt_robustness` | **declared gap** | needs paired salt-condition assay evidence, never inferred from sequence |
| `gram_negative_activity` | **empty** | nothing writes `target_specific_score`; the gram-negative evidence that exists is the organism-conditioned MIC model |
| `stability` / `stability_review` | **was "Not computed"** | see below |

`collect_labelled_rows("half_life_regressor")` returns **0 rows**. This corpus carries no
measured peptide half-life at all, against 9 335 MIC rows, 6 497 percent-lysis rows, 992 HC50
and 457 cytotoxicity. So `half_life_random_forest_baseline` has never trained and has no model
card — while being listed in `TRAINED_MODEL_NAMES`, which is a claim that the model exists.

"Not computed" and "there is no model for this" look the same on screen and mean different
things: the first invites waiting for the next run. Stability now names its gap the way salt
context always has, the phantom name is out of the trained list and declared in
`UNTRAINABLE_FOR_LACK_OF_DATA`, and the training configuration stays where a model that could
be trained once data arrives belongs.

### The published half-life methods, checked

**PlifePred** — Mathur D, Prakash S, Anand P, et al. *PLoS ONE* 2018;13(6):e0196829. SVM on
261 peptide blood half-lives, r = 0.743 using 45 PaDEL descriptors. Rejected: web server only,
no standalone release found, and the 45 PaDEL descriptors would have to be reproduced through a
Java toolchain — the ConsAMPHemo reimplementation problem again.

**Cavaco M, Valle J, Flores I, Andreu D, Castanho MARB.** *Estimating peptide half-life in
serum from tunable, sequence-related physicochemical properties.* Clin Transl Sci
2021;14(4):1349–58; doi:10.1111/cts.12985; open access, PMC8301568. This one is a genuine
candidate and worth recording why it was not taken, because the published equation is complete:

```
ln(t½ / min) = 2.226 + 0.053·NPresidues% − 1.515·W[0,1] + 1.290·Y[0,1] − 1.052·pI[0,1]
```

A formula with all its coefficients in the paper raises none of the licence or weight-file
problems — Ikai (1980), Guruprasad (1990) and Pace (1995) are all adopted here on exactly that
basis. It was still rejected, on two grounds:

1. **Two of its four inputs are underspecified in the paper.** `NPresidues%` is "percentage of
   nonpolar residues" with no residue set named, and the pI is attributed to an unnamed online
   calculator. The nonpolar set is not a detail: at 0.053 per percentage point, the common
   conventions differ by enough residues to move ln t½ by over 1, which is a threefold change
   in the predicted half-life. Implementing it means choosing those two definitions myself, and
   the output would then be my number wearing Cavaco's citation — the precise defect §17 and
   §19 exist to remove.
2. **Its honest fit is R² 0.392**, on 129 peptides, with no train/test split, no
   cross-validation and no identity control described. The external R² of 0.76 is on 16
   peptides built from a single template, so they are near-identical to one another; by the
   standard set out in `docs/evaluation.md`, that is not a figure to line up against anything.

There is a further reason it would be weak for this class even if implemented faithfully:
three of the four terms are dummy variables, and for cationic AMPs `pI[0,1]` is 1 almost
always. The model collapses towards `ln t½ ≈ 1.174 + 0.053·NP% − 1.515·W` for our peptides —
a very coarse instrument for the one class we care about.

**PEPlife2** (*Med Sci* 2025;6(2):26) is a half-life database, not a predictor. It is the
right place to look if this gap is ever to be closed with our own model, which is the honest
route for this endpoint: **the blocker here is data, not method.**


---

## 23. The measurement that picks the organism model is two retrains old

`organism_model_decisions.json` is the evidence behind which organism-specific MIC model
answers a request. Per target it records the paired-bootstrap gain of that target's own model
over the pooled one on the target's own held-out split, and a target is **served only where the
95 % interval excluded zero**. Four of nine qualified.

The file is written by hand. **There is no generator**, so nothing rewrites it when the
regressors are retrained — and they have been twice since it was measured on 2026-09-28: the
descriptor corrections (`9ac0339`, 09-30) and the hydrophobic-moment fix (`4123b5c`, 10-13),
which changed a model input and so required a retrain.

The result is one model card asserting two incompatible things. K. pneumoniae's card:

```
metrics.spearman                              0.4352   <- the current artifact
pooled_comparison.measured_gain               0.1245
pooled_comparison.gain_ci95         [0.009, 0.247]     <- measured when it scored 0.5149
```

Measured drift across the four served models, each against the card its own training run wrote:

| target | ρ when the gain was measured | ρ now | moved | gain CI lower bound |
|---|---:|---:|---:|---:|
| Gram-negative | 0.3905 | 0.4429 | **+0.052** | +0.038 |
| *Escherichia coli* | 0.4165 | 0.4413 | +0.025 | +0.055 |
| *Staphylococcus epidermidis* | 0.4787 | 0.4323 | **−0.046** | **+0.006** |
| *Klebsiella pneumoniae* | 0.5149 | 0.4352 | **−0.080** | **+0.009** |

The two decisions whose intervals *barely* excluded zero are exactly the two whose models have
since got worse, by factors of eight and five times their own lower bounds — while the pooled
model they were compared against improved to +0.3982. **Their gains cannot be assumed to still
exclude zero.** The other two improved, so those two decisions are the safer ones.

### Why this was not simply recomputed

The stored `method` does not record how the pooled model's training set was kept clear of each
target's held-out split. The pooled model is trained on all MIC rows including that organism's,
so without a rule the comparison can favour pooled through leakage or favour the specialist
through a smaller split — and a re-measurement under a *different* leakage rule would not be
comparable to the numbers above. Choosing it silently is how an unreproducible figure got here
in the first place.

So nothing is re-decided here. What changed is that the age is declared and cannot drift
unnoticed:

- the file carries a `provenance` block with the measurement date, the commit, the fact that it
  has no generator, the retrains since, and the measured drift per served model;
- every served card's `pooled_comparison` now carries
  `measured_on_an_earlier_model_of_this_target`, with both rank correlations, so a researcher
  reads the gain as the reason the model was adopted rather than as current evidence;
- a test recomputes the drift from the cards, and a retrain that moves a model without
  regenerating the file turns it red. That mutation was checked.

**What to do:** settle the leakage rule, write the generator beside the training run so the
file is rewritten whenever the models are, and record the rule in `method`. The two narrow
decisions should be re-measured first; `docs/evaluation.md` already notes that K. pneumoniae
and A. baumannii are the two worth revisiting on sample size alone.


---

## 24. The integer charge and the fractional charge read the same record now

`build_method_dependent_metrics` has computed the charge curve from the candidate's recorded
termini since the curve was written: an amidated C terminus removes the carboxylate and is
worth about +1, which is a design decision most natural AMPs make, and
`net_charge_at_ph_7_4` has honoured it. `evaluate_candidates` then **overwrote** the saved
`whole_peptide_charge_at_selected_ph` with `ProteinAnalysis(seq).charge_at_pH(ph)`, which
cannot express a terminus at all — so the record-blind number was the one that reached the
payload.

Beside it, `formal_charge(seq)` was called with no `c_terminal_amide` argument, while
`FORMAL_CHARGE_RULE` has advertised its "+1 for a C-terminal amide" term the whole time. The
keyword existed, was tested, and was never passed anything but its default outside the tests.

Why nothing caught it, measured on five reference peptides at pH 7.4:

| | `ProteinAnalysis` | record-aware, free acid | record-aware, amide |
|---|---:|---:|---:|
| melittin | 4.5499 | 4.5499 | 5.5497 |
| magainin-2 | 2.5852 | 2.5852 | 3.5850 |
| LL-37 | 5.5465 | 5.5465 | 6.5464 |
| poly-K | 9.5324 | 9.5324 | 10.5323 |
| DDDEEKK | −3.4440 | −3.4440 | −2.4441 |

The two implementations agree to **0.0000** on every peptide while the C terminus is a free
acid, which every candidate currently is. They diverge by exactly +1.0 the moment one is not.
Melittin is the case that matters: the APD record prints **6** for it, and it prints 6 because
melittin is amidated. The free-acid count is 5, and 5 is what a run reported.

Both now read `candidate_chemistry`, so there is one answer rather than one following the
record and one assuming. `whole_peptide_charge_at_ph` lost its leading underscore, since it is
now used across a module boundary, and `c_terminus_is_an_amide` holds the test — deliberately
not `!= "free_c_terminus"`, because an ester, or the "unspecified" a candidate with no stated
chemistry defaults to, is not an amide and must not collect the charge. "deamidation", the
Asn/Gln side-chain liability flag, is covered by a test for the same reason.

### What is still missing, named precisely

**No chemistry can reach a candidate from an upload.** `studio.candidates.sequence_rows`
returns `(candidate_id, sequence)` pairs — a two-tuple contract shared by every caller — so a
`c_terminus` column on an uploaded row is dropped before a candidate dict exists. Verified
end to end: the same sequence uploaded with and without `c_terminus: "amidated"` produces an
identical charge and formal charge.

So this repair is correct, tested where it can be tested, and dead until an input exists.
Reverting it does not turn the suite red, and no test written against current behaviour can
make it — the two implementations agree on every reachable input. That surviving mutation is
recorded in the test file's docstring rather than covered by an integration test that
monkeypatches a terminus into the candidate dict and thereby proves only that the monkeypatch
works. `test_a_terminus_cannot_yet_reach_the_charge_from_an_upload` asserts the unreachability,
so whoever opens that path is told the suite owes an end-to-end case.

Giving termini a structured input is an interface change across a shared contract, and it is
the user's call, not a 5 a.m. one. It is the single highest-value thing left on this endpoint:
C-terminal amidation is the most common modification in AMP design, it is worth +1 charge, and
right now a researcher cannot state it.


---

## 25. The asset fetch would have rolled the regressors back

Reading a CI log for a different failure surfaced this, and it is the most dangerous thing in
this audit.

`ops/fetch_assets.py` classified any file whose SHA-256 did not match `ops/assets.json` as
**"corrupt"**, and `main()` downloaded over anything not "ok". After a retrain that is the
normal state of this repository: the eight regressors on disk are the ones the model cards
describe and the server serves, and the manifest records the hashes of the archive published
*before* them. Measured — all eight differ:

```
$ python ops/fetch_assets.py --check
On disk:
  models       8 files: 8 differs
  explorer     5 files: 5 ok
```

So `python ops/fetch_assets.py models` would have replaced the live regressors with older
ones — **silently**, because the replacements verify against the manifest, leaving no error to
notice. Afterwards the deployment would serve models that no document in this repository
describes, while every card kept quoting the retrained figures. The paths in are not obscure:

- `README.md` gives the bare command, twice;
- `tests/conftest.py` prints `run: python ops/fetch_assets.py models` in its skip message, so a
  developer following a test's own advice would trigger it;
- `ops/link_zenodo.py` runs it with **no group argument at all**, so every group.

A file that differs may be newer, not damaged, and the word "corrupt" is what licensed the
overwrite. The state is now `differs`, the download refuses and names both ways out
(`--record` to bring the manifest up to disk before re-uploading, `--force` to take the
published archive), and a `--record` mode exists so eight hashes are not edited by hand.

`--record` has **not** been run. Which side is authoritative is a decision about what the
Zenodo archive is, and that record is the user's. See the subsection below: the manifest
describes the *production* models, the published archive is a generation older than that,
and the development worktree is a generation newer.

### Two bounds on the download

`urllib.request.urlopen` has no default timeout: it waits forever. One CI run spent **329s** in
this step out of a 600s job budget and was killed with pytest 23 seconds in. The socket now has
a deadline (`AMPILOT_ASSET_TIMEOUT_SEC`, 120s), and because that bounds each read rather than
the whole transfer, the CI step is wrapped in `timeout 180` as well.

### A mutation check that performed the damage it was testing for

The first attempt at mutation-checking the refusal deleted the guard and re-ran the subprocess
tests — which made the real script start downloading 40 MB over the live regressors. It was
killed in flight; all eight files verified unchanged afterwards. **A check that has to perform
the damage to detect it is not a check.** The guard is now mutation-checked in process with
`fetch` replaced by a recorder, so "would it have downloaded?" is answered without a network
call, and the restoring `finally` asserts the file came back byte-identical.


### The live server is a retrain behind, and §25 had the direction wrong

Running the suite in the production worktree, which the push workflow does before pushing,
refused the push — and the reason was not the guard. `backend/amp/data/trained_models/` is
gitignored, because 40 MB cannot be pushed to iGEM's GitLab. **So a merge never moves the
models.** Each worktree has its own copy, and they are not the same copy:

There are **three** generations of these eight files, not two:

| | eight regressors | matches `ops/assets.json` |
|---|---|---|
| the Zenodo archive | **Sep 29** — the original training (record last modified 2026-09-29) | **no** |
| production (the live server) | **Oct 14** — the censored-bounds and log10-cytotoxicity retrain | **yes, all 8** |
| development | **Oct 14** — the same artifacts, byte-identical to production | **yes, all 8** |
| the committed model cards | describe the Oct 14 artifacts | — |

The skew this section was written about is closed: production and development now hold the same
eight files and `ops/assets.json` records them. What remains open is the archive — it is still
the Sep 29 generation, which is why CI downloads it, correctly reports a checksum mismatch and
skips the model tests. The state the table recorded on Oct 13 — production on the Sep 30
`9ac0339` descriptor retrain, development on the Oct 13 `4123b5c` moment-fix retrain, all eight
files differing — is what a retrain that is committed but not deployed looks like, and the
reason for the check below.

So the manifest describes the **production** models. Whenever it has been updated after a
retrain and the archive has not been re-uploaded, CI downloads the published archive and
correctly reports a checksum mismatch — the guard refusing a stale download, working as
designed. Measured on the green pipeline: that step took **9.2s** and still mismatched, so the
truncated-download theory was wrong too; Zenodo simply holds older files.

Both facts hold at once, and they are different facts:

- **Zenodo is two retrains behind the cards and one behind production.** `ops/assets.json` and
  the published archive disagree.
- **Production is one retrain behind the cards.** `ops/assets.json` and production agree.

This makes the refusal in `fetch_assets.py` more valuable than first described: a `--force`
on this manifest would install the **Sep 29** models, two generations back, over whatever is
there.

The consequence is worse than a stale manifest. `4123b5c` changed the hydrophobic moment,
which is a **model input**, and retrained the regressors on it. The live server runs the
corrected descriptor code and feeds it to models trained on the uncorrected moment: a
train/serve skew. Measured on four reference peptides, with the live models against the
retrained ones:

| | live (Sep 30) | retrained (Oct 13) | ratio |
|---|---:|---:|---:|
| melittin, MIC vs *E. coli* | 12.20 µM | **2.18 µM** | 0.18× |
| pexiganan, MIC vs Gram-negative | 24.81 µM | **7.10 µM** | 0.29× |
| pexiganan, pooled MIC | 22.89 µM | **6.83 µM** | 0.30× |
| magainin-2, MIC vs *E. coli* | 31.23 µM | **13.62 µM** | 0.44× |
| magainin-2, pooled MIC | 19.55 µM | **9.71 µM** | 0.50× |
| LL-37, MIC vs Gram-negative | 7.25 µM | 5.62 µM | 0.77× |

Every in-house endpoint moves; HemoPI2 and Macrel do not, since they do not read our features.
The retrained figures are also the more plausible ones — melittin and pexiganan both have
low-micromolar measured MICs — which is what training on corrected descriptors should do.

Copying eight files from one worktree to the other is a production deploy and was refused as
one, correctly. It is left for the user:

```bash
cp -p AMPilot-dev/backend/amp/data/trained_models/*.joblib \
      AMPilot/backend/amp/data/trained_models/
launchctl kickstart -k gui/$(id -u)/org.ampilot.app
```

The pre-deploy copies are backed up. They are **not** the published archive — that is a
generation older still — so the backup is the only copy of the Sep 30 models once they are
replaced. After the copy, `ops/fetch_assets.py --record models` brings the
manifest up to the deployed artifacts and the archive can be re-uploaded to match.

**What would have caught this earlier:** a model card records the metrics its artifact
produced, and nothing checks that the artifact on disk is that artifact. `model_artifact_sha256`
already exists as a field in the prediction output contract and is empty in every card. Filling
it, and asserting it, is the guard — and it is the one piece of this that should not be written
before the deploy decision, because recording the hash is a statement about which artifact is
the real one.


---

## 26. A published integer threshold was compared against a pH-dependent fraction

Found by an eight-agent audit of the metric layer, and the strongest thing it produced.

`amp/design/charge_optimum.py` encodes Jiang et al., *Biopolymers* 90:369–383 (2008): on the
26-residue amphipathic framework V13K, adding one positive charge on the polar face from **+8
to +9** raised haemolytic activity more than **32-fold** (HC50 from 250 µg/mL to below
7.8 µg/mL), while antibacterial activity peaks around **+4 to +5**. Those are **integer design
charges**. `ACTIVITY_OPTIMUM = (4, 5)` and `HEMOLYSIS_CLIFF_CHARGE = 9` are integers.

What was fed to them was `summary["charge"]` — the Bjellqvist Henderson-Hasselbalch **fraction
at a researcher-selectable pH**. Measured:

| peptide | formal charge | fraction at pH 7.4 | fraction at pH 5.5 | finding at 7.4 | finding at 5.5 |
|---|---:|---:|---:|---|---|
| **pexiganan (MSI-78)** | **+9** | **8.535** | 9.001 | **past optimum only** | past the cliff |
| histatin-5 | +5 | 4.800 | **10.376** | *nothing* | past the cliff |
| melittin | +5 | 4.550 | 5.001 | nothing | past optimum only |
| magainin-2 | +3 | 2.585 | 3.834 | nothing | nothing |

**Pexiganan reached clinical trials and its formal charge is exactly the published cliff
value.** The 32-fold haemolysis warning did not fire for it. And histatin-5 — seven histidines,
the one residue the two conventions disagree about, since the integer convention counts H as 0
and Bjellqvist titrates it — moves **5.6 charge units** between two pH values a researcher may
legitimately choose, flipping a safety warning from absent to past-the-cliff.

This repository already says the two quantities are not comparable. `FORMAL_CHARGE_RULE` in
`sequence_utils.py` states the convention, §8 above is about exactly this, and `formal_charge`
exists and is computed for every candidate. `screening_rows` simply never carried it.

An earlier bug in the same block had read `charge_ph` **as** the charge, putting 7.4 into a
test at +9 so the finding never fired at all. Fixing that left the unit error behind it in
place — the kind of near-miss that makes a second pass worth running.

### The fix, and why it is not just "use the integer"

The screen now prefers the integer and records which convention it compared, because requiring
the integer outright would have introduced the same defect one layer down: the fixture from the
live run this check was written for carries `charge: 10.5423` and **no** formal charge, as does
every evaluation saved before the integer reached the summary row. Requiring it would have
stopped the warning firing on all of them, silently. So the fallback stays, and every finding
names its basis:

- `charge_basis: "formal_integer"` — "(K+R) − (D+E), histidine 0 — the convention the published
  series is stated in"
- `charge_basis: "henderson_hasselbalch_fraction"` — "…NOT the quantity the published thresholds
  are stated in: it moved pexiganan across the cliff between pH 7.4 (8.53) and pH 5.5 (9.00),
  and histatin-5 by 5.6 units"

Five mutation checks hold it, including one that is only caught end to end: comparing against
the fraction again, and dropping the integer from the screening row, both survived the unit
tests. They needed a `screen_candidates` run on a payload carrying pexiganan's real pair of
numbers (integer 9, fraction 8.535) — the integer fires the cliff, the fraction does not.


---

## 27. The "exact formula" ignored the amide, and the registry claimed a correction it skips

Two masses live in one dossier and they are two different molecular states:

- `calculated_method_dependent` carries the **reduced linear** mass — sequence only, by design,
  since that section declares that termini, cyclization and modifications are not interpreted
  as chemistry.
- `chemistry_dependent` carries the **locked** state, and exists for no other purpose.

**The locked one was not locking the C terminus.** An amidated pexiganan returned a formula
byte-identical to the free acid's:

| | formula | monoisotopic |
|---|---|---|
| free acid | `C122H209N31O23` | 2476.6138 |
| amidated, **before** | `C122H209N31O23` | 2476.6138 |
| amidated, after | `C122H210N32O22` | **2475.6297** |

Amidation replaces the hydroxyl with NH₂: −O, +N, +H, a net **−0.98401 Da** — which is both the
published shift and the signature amidation is recognised by on a spectrum. It is the commonest
modification in AMP design, and the one number a wet-lab team would set an MS target from was
the wrong molecule's.

### And the registry claimed the disulfide correction for the mass that skips it

The implementation note added in `27540ff` read "per-residue element formulas summed, plus one
H2O for the free termini **and minus 2H per declared disulfide**". The displayed mass does not
subtract it — deliberately, because that section is sequence-only. Measured on a 36-residue
3-disulfide defensin:

| | monoisotopic | m/z at z=1 |
|---|---|---|
| displayed (reduced) | 3931.7759 | 3932.7831 |
| bonded form | **3925.7289** | 3926.7362 |
| error | **+6.047 Da** | +6.047/z |

The calculation is right for what that section is; the sentence describing it was wrong, and a
reader who recomputed from the note would not reproduce the number. The note now names both
states, and `declared_chemistry_not_applied_to_this_mass` sits beside the number carrying the
declared disulfide count, whether an amide is declared, both shifts in Da, and where the
corrected mass is — so the omission is visible where the mass is read rather than in a doc.

Four mutation checks hold it: the amide no longer changing the formula, the locked section no
longer passing it, dropping the amide's hydrogen (which would make the shift −1.99 Da), and one
hydrogen per disulfide instead of two.

### Where this came from

An eight-agent audit of all 139 registry definitions and 349 produced leaf values, run with an
adversarial critic whose job was to refute the other seven. It confirmed eleven mismatches and
refuted six citation claims, and rejected none outright. The three with consequences for a
number a researcher reads were §26 (the charge convention), and the two above. The rest are
label and vocabulary drift, documented in the sections they belong to.

The audit also caught two of my own errors from the previous session — the β-moment homopolymer
claim in §18 and the per-scale moments — which are corrected in place.


---

## 28. Generation had been dead for eight days, and reported itself available

Asked whether a freshly generated AMP can actually be computed, the honest answer was that I
had never tried: every check so far had been on reference peptides and hand-built candidate
dicts. Driving the real path — design brief, `prepare_candidates`, `evaluate_candidates` —
produced **zero candidates** and `external_generator_failed`.

The cause, from the subprocess's own stderr:

```
File ".../models/tc_srf_amp/prot_flow/scripts/run_strict_nl_prompt_benchmark.py", line 10
    import torch
ModuleNotFoundError: No module named 'torch'
```

`_python_bin()` chose the interpreter by looking for a `.venv` in two places under
`models/tc_srf_amp/`, **neither of which has ever existed**, then fell back to
`sys.executable` — the application venv, which has no torch and should not have: torch alone
is larger than everything in `requirements.txt` together.

The environment was there the whole time. `ops/generator-installed.lock` pins 122 packages
including torch and ml_collections, and **`<repo>/.venv-generator/bin/python`** (Python 3.10)
satisfies them. It was simply not on the search path. Pointed at it, the generator runs in
**12.3 seconds** and returns records.

**Production's last successful generation was 2026-10-06**, 55 of them, and nothing in the
eight days since. The launchd environment sets `DYLD_LIBRARY_PATH`, `AEGIS_RUNTIME_ROOT` and
six other variables, and does not set `AEGIS_TC_SRF_PYTHON`.

### The half that made it invisible

`tc_srf_configured()` computed availability as `workdir.exists() and checkpoint.exists() and
script.exists()` — files on disk — and never asked whether the chosen interpreter could import
what the script imports. So it reported `enabled: true` and `auto_local_available: true`
throughout. `python_exists` was satisfied by `sys.executable`, which always exists.

**A readiness surface that says available for something that cannot run is worse than one that
says nothing**, and this is the same shape as §17: a declaration with no link to the thing it
declares. Availability now includes the imports, reports `generator_imports` and
`missing_generator_imports`, and the batch-level message was already honest — it said "the
local generator did not run… relaxing them would not help", which is how the failure was
traceable at all.

### What a generated candidate gets, measured

`AMP-948475-001`, 23 residues, through generation and the full evaluation:

| section | leaf values | numeric | empty |
|---|---:|---:|---:|
| `calculated_exact` | 313 | 217 | 0 |
| `calculated_method_dependent` | 306 | 133 | 2 |
| `chemistry_dependent` | 33 | 14 | 0 |
| `heuristic_risk_signals` | 23 | 3 | 0 |
| `rule_based_cleavage_map` | 55 | 17 | 0 |
| `structure_propensity` | 9 | 5 | 0 |
| `database_neighborhood` | 6 | 0 | 0 |
| `model_outputs` | 283 | 26 | 44 |
| **total** | **1028** | **415** | **46** |

Forty-four of the forty-six empties are per-model fields that are legitimately absent —
`calibrated_value` and `ood_score` on models that produce neither — and the other two are the
ESM2 embedding summary. Every review signal a researcher reads is filled except
`gram_negative_activity`, which §19 removed from the registry because nothing produces it.

The summary row carries 21 numbers, including the ones repaired earlier in this audit:
`formal_charge` 3 beside `net_charge_at_ph_7_4` 2.5112, `predicted_hc50_um` 172.107 with its
model named, `hydrophobic_moment_alpha_proxy` 0.7378 on Eisenberg's scale, and
`amp_probability_label` 0.505 attributed to `macrel_amp_classifier_external`.

The sequence itself is deliberately not in the payload: it stays in the local file rather than
travelling to the model, which the batch note states.


## 29. A right-censored haemolysis reading is a bound, and stays one

`predicted_hc50_um` is produced by HemoPI2, which remains the model of record. The in-house
`hc50_random_forest_baseline` beside it changed on 2026-10-13: it now also trains on the 513
catalogue peptides whose 50 %-haemolysis reading is right-censored — the assay reached its
highest tested dose without 50 % lysis, so the catalogue's `hc50` column is NULL and until now
they were discarded.

How the bound reaches the fit, and what is deliberately not allowed to:

- It is read **only** from the catalogue's structured `cen` field, by
  `predictor_training.censored_bound_rows`. `_concentration_label` is unchanged and still
  refuses to read ">200 uM" out of free text as 200; `tests/science/test_scientific_regressions.py`
  continues to hold it to that. Adopting bounds did not loosen the parser.
- The row carries `censor_lower_bound` and `label: None`. There is no code path in which a
  censored row has a label.
- `fit_respecting_bounds` initialises each censored row at its own bound and then replaces it
  with max(bound, the model's own prediction), refitting until the mean move falls below 0.002
  log₁₀ units — a factor of 1.005, against the median 1.43× by which this catalogue's own
  repeat measurements of one peptide against one organism disagree. The function returns its
  imputed targets so that "nothing was trained below its own bound" is checkable from outside,
  and the training loop asserts it on every run.
- Censored rows are kept out of `r2`, `mae`, `rmse` and `spearman`, and out of the conformal
  calibration set: a bound has no value to score against. `train_size` and `test_size` continue
  to count measured rows only. The censored holdout is reported separately, under
  `metrics.censoring`, as a bound-satisfaction rate and a median shortfall.
- `metrics.censoring.not_claimed` records what the controls refused: against one constant for
  every censored row, and against bounds shuffled among them, no gain is distinguishable from
  zero, so the per-row bound **values** are not claimed to carry ordering information. See
  docs/evaluation.md and `tools/measure_censored_hc50.py`.

Scope: `censored_bounds` is declared by `hc50_regressor` alone, and `censored_bound_rows`
returns an empty list for every other task. The 74 peptides censored on "50 % cell death",
LC50, IC50, LD50 or EC50 are a different endpoint on different cells and are not adopted.

## 30. The synthesis order form, against the peptide-chemistry literature

The order form AMPilot generates when a researcher is about to buy peptides was audited on
2026-10-14 against the Fmoc-SPPS, purification and counter-ion literature. It gave every peptide
the same eight answers, six of the eight fields cited nothing, and the quantitative claims that
did appear had no source. Every field now names its basis — a citation with a DOI, or an explicit
declaration that the figure is arithmetic or an industry convention. A declaration counts;
silence does not, and `tests/science/test_synthesis_order.py` enforces it.

**What the numbers turned out to be.**

| what the form said | what it is |
|---|---|
| "TFA can be 10–45 % of a lyophilised TFA-salt peptide" | GenScript's service page. Vendor documentation, not a measurement, and the 45 % end has no independent corroboration this audit could find. The peer-reviewed measurement is 33.3 ± 0.8 % (Erckes et al. 2025) |
| "a salt exchange typically costs 20–30 % more" | LifeTein's FAQ, verbatim. A price list |
| `TYPICAL_NET_PEPTIDE_CONTENT = 0.6` | The conservative end of 0.60–0.75 mg/mg measured across five cationic AMPs (Sikora et al. 2018), by a relative A214 method whose own authors say it cannot give an absolute content |
| `SOLID_PHASE_LENGTH_LIMIT = 50` | Where routine custom quotes stop, not a measured cliff. Automated fast-flow synthesis has assembled 164-residue chains over 327 consecutive reactions (Hartrampf et al., *Science* 368:980–987, 2020) |

**One claim was wrong in both halves and is deleted.** The form said "what makes a sequence
difficult is largely what makes an antimicrobial peptide work: stretches of hydrophobic residues
aggregate on the resin". On-resin aggregation tracks **composition, not order** — shuffling a
sequence leaves it essentially unchanged (58.0 ± 3.5 % against 57.7 ± 3.3 %, with 19 of 20
shuffled aggregating peptides still aggregating) — and Phe, Tyr and Arg are among the residues
that *reduce* it most. The cationic amphipathic character that makes an AMP work is, if anything,
protective. It was a good sentence, and the kind that survives because it reads well.

**What the sequence already said, and the form did not.** `amp/bench/synthesis_risk.py` computes
from the one-letter sequence: Asp-X aspartimide sites with the number of deprotection cycles each
will sit through, racemisation at Cys or His (which fires at **one** residue — the count of four
in this module was the threshold for disulfide *folding*), the cleavage cocktail those residues
require, the number of possible disulfide pairings, and whether A280 can check the vial at all.
On a real AMPilot batch, **11 of 16 generated candidates have no Trp and no Tyr**, so for most of
our own output absorbance cannot confirm what arrived.

No aspartimide *rate* is predicted. The same motif varies about two-fold with flanking sequence
and about five-fold with the neighbour's protecting group, and the protecting group is the
vendor's choice rather than a property of the sequence. Position, evidence group and exposure are
reportable; a percentage is not.

**The finding that is specific to a tool which designs antimicrobial peptides.** Counter-ion mass
is not a common-mode error across a batch. It scales with basic sites, so the most cationic
candidate carries the least peptide per milligram: weigh the batch by gross mass and that
candidate is dosed lowest, its MIC reads lowest, and it wins the comparison partly on counter-ion
mass. Across four reference AMPs the theoretical peptide fraction spans **17.7 %** (pexiganan
0.685 against melittin 0.806); on a real generated batch, 12.6 %. AMP design rewards net charge
and this repository's own models and charge-optimum module do exactly that — **so the bias points
the same way as the prediction and will not look like an artefact. It will look like the model
was right.** The form now asks for a measured net peptide content per candidate and says why.

**The documents the form asks for see some of the Asp by-products and not others.** The QC row
promises that a mass spectrum says whether this is the sequence you designed and the HPLC trace
says what the purity is purity of. For an Asp-containing peptide that promise is partial, and an
earlier version of this section — and of the module — said it failed completely: *"neither the
HPLC purity figure nor the mass spectrum rules them out: it is isobaric."* That was wrong, and
wrong in the direction that costs a researcher something, because it replaced a request a vendor
can act on with a warning nobody can act on.

Cisse & Aucagne (*Chem Sci* 16(32):14496–14508, 2025, DOI 10.1039/d5sc03824c) separate the cases.
The aspartimide itself has lost a water and sits at **M−18**; the piperidides formed when
piperidine opens the ring sit at **M+67**. Both are visible to a mass spectrum, and both are
worth naming in the order. Only the ring-opened α- and β-aspartyl peptides and their D-epimers
are **isobaric with the target** — the source counts exactly three — and those are the ones no
document catches. In the authors' earlier SUMO-2 synthesis the M−18 by-product reached about
15 % and *"could not be separated by HPLC"*, which is why the purity percentage alone is not the
document to rely on even for the by-product that does shift the mass. A batch can pass 95 % and
match its expected mass while carrying the isobaric fraction.

The two mass shifts are **calculated** in `backend/amp/bench/synthesis_risk.py` from the
formulae, not quoted: −H₂O for the imide and +piperidine−H₂O for the piperidides, on a
monoisotopic table kept separate from the average-weight table the salt arithmetic uses. They
come out at −18.0106 and +67.0786 Da, reproducing the +67.0786 the vendor literature reports.
The form now tells the researcher to ask whether the LC-MS shows either peak. And it is not only a yield
loss — for Asp-Gly thrombospondin fragments the aspartimide-containing sequence was reported to
be *more active* than the linear one (Cebrián, Domingo & Reig, *J Pept Res* 62:238–244, 2003,
DOI 10.1046/j.1399-3011.2003.00093.x), so an assay can return a real number that belongs to the
by-product. The form now says this, and flags one further conflict: the Dmb/Hmb backbone
protection that fixes Asp-Gly is reported to react with tryptophan already in the sequence, and
antimicrobial peptides are frequently Trp-rich, so a vendor applying the standard fix blind would
damage the peptide while solving the problem it was asked about.

**What was removed for lack of a source.** An earlier draft of the aspartimide table had four
tiers and included Gln, on a report that only vendor documentation supported it. Kong et al. do
not name Gln and no verified source was found, so it is gone. A warning on a researcher's order
form that nothing stands behind is worse than no warning. Also deliberately absent, for the same
reason: N-terminal Gln cyclising to pyroglutamate, Met and Trp oxidation, and Asn/Gln
deamidation — all textbook, none with a rate this audit could source.

## 31. The plate the order form plans for cannot read a third of what it is asked to measure

Asked whether the chemical-synthesis flow matched the literature, the honest answer was that the
**numbers** had been checked and the **steps** had not. Checking the steps found a seam running
through the whole flow, and three factual errors sitting on it.

### The seam

This pipeline's MIC models are trained and reported in **µM** — `TASKS['mic_regressor']` carries
`label: 'mic_uM'`. The synthesis order form and the assay plate are in **µg/mL**. Nothing
converted between them, in either direction.

It is not a theoretical gap. Of the researcher-submitted measurements actually in this
deployment:

| runtime | rows | right-censored | at |
|---|---|---|---|
| dev | 18 | **6 (33 %)** | `>128`, `>256` µg/mL |
| production | 2 | **1** | `>100` µM (HC50) |

128 and 256 µg/mL are this repository's **own two defaults** — `synthesis_order.py` and
`material_and_approval.py`. Researchers planned plates at the top well the tool suggested, and a
third of their readings came back as bounds: records that say only that the answer is somewhere
above where the plate stopped. The same repository had, in the same week, taught its HC50
regressor to survive 513 right-censored training labels (§29). It was manufacturing upstream the
record it had just paid to handle downstream.

`tools/measure_plate_bracketing.py` measures what a fixed top well actually reaches, against the
9431 labelled MIC rows already in the corpus:

| MW (Da) | 128 µg/mL | reaches | 256 µg/mL | reaches |
|---|---|---|---|---|
| 1500 | 85.3 µM | 90.4 % | 170.7 µM | 97.0 % |
| 2500 | 51.2 µM | 85.7 % | 102.4 µM | 93.4 % |
| 3500 | 36.6 µM | 82.3 % | 73.1 µM | 89.2 % |
| 4500 | 28.4 µM | 79.6 % | 56.9 µM | 86.3 % |

**The conclusion is not to raise the constant.** A fixed top well in µg/mL is a different molar
ceiling for every peptide, because molarity divides by mass — ten points of coverage decided by
nothing but length. No constant is right for both ends, so the check belongs per candidate,
against that candidate's own mass. The panel now states the top well in both units for each
candidate, and says what it means: *a predicted MIC above this cannot be read.*

The conversion has one definition, in `translation_risk.py`, which already owned the other
direction. It takes the **free base** mass: the salt mass is what a balance reads, and dividing
by it understates molarity by the counter-ion fraction — about 15 % as an acetate, 25 % as a TFA
salt. While fixing this the inverse was briefly added to a second module, which is the exact
failure §25 is about; both directions now live in one place.

### The step that was missing

Between the vial arriving and the first plate there was no guidance at all, while the equation
*actual peptide = gross weight × net content × purity* was **stated four times in the order form
and solved none**. A researcher who weighs the gross figure and dissolves it to the nominal
concentration is dosing low by the counter-ion and the purity together — about a quarter for an
acetate salt at 95 % — which reads as a weak peptide rather than as a dilution error.

The panel now does the arithmetic per candidate: weigh the whole vial (sub-milligram weighing is
where the stated content stops describing what is in the tube), the peptide actually present, the
volume to dissolve it in, **the expected A280 and the dilution that makes it readable**, and the
top well in both units.

That confirmation step had a function named after it — `how_to_check_what_arrived` — which
returned an extinction coefficient and a boolean. The panel printed *ε 5500* and the researcher
had no reading to compare against. An ε is not a check; A = εcl is. The dilution offered lands
nearest the geometric middle of the readable window rather than merely inside it, because the
smallest dilution that fits reads 0.99 against a ceiling of 1.0 and one pipetting slip is
outside. The window itself (0.1–1.0) is **declared, not cited**, with the reason given.

The case that matters more is the peptide with no reading at all. A Lys/Arg/Leu-rich
antimicrobial peptide has no Trp or Tyr, and absorbance cannot confirm its stock at any dilution
— so the concentration rests entirely on the balance and the vendor's stated net peptide content,
the one figure this same form spends three fields saying not to take on trust. The panel now says
that, and names quantitative amino-acid analysis as the alternative.

### The order quantity

It covered one antibacterial plate, while its own cost line named the haemolysis re-order as the
usual reason researchers reorder. It now sizes per assay arm. The haemolysis top well is
**measured, not assumed**: every one of the 513 right-censored HC50 records carries the
concentration its assay stopped at, so the bound *is* that plate's top well. Median **200 µg/mL**
(p75 334, p90 500) — higher than the antibacterial default, so that arm costs more per plate, not
less. Cytotoxicity is **named but deliberately not sized**: the IC50 corpus carries no censored
bounds, so there is no measured value to size it from, and the form says so rather than choosing
a plausible number.

Two quantity figures had also been sitting **seven lines apart in one saved report and thirty-fold
apart** — 0.23 mg (what the wells consume, by the CLSI M07 arithmetic) and 6.7 mg (what has to be
weighed and dissolved) — with nothing saying they answer different questions. Both are right. The
form now says which one binds and why: you cannot accurately weigh a fraction of a milligram, and
you cannot pipette a stock you did not make.

### Three factual errors, two of them ours

1. **Aspartimide detectability** — corrected in §30 above.
2. **The inoculum threshold was ten-fold low and backwards.** The assay card read *"significant
   above 5 × 10⁴ cells/mL — which the standard inoculum already exceeds."* Loffredo *et al.*
   (*PNAS* 118(21):e2014364118, DOI 10.1073/pnas.2014364118) put the effect **above** the standard
   inoculum of 5 × 10⁵, and report that **below** it the active concentrations stay essentially
   constant in the micromolar range. The old text pointed a researcher at reducing their inoculum,
   where the source says there is nothing to gain; the instruction is not to drift above it. The
   three references carrying the whole assay section were title-and-year strings with no authors,
   volume or DOI, and are now citations a methods paragraph can use.
3. **A C-terminal cysteine was answered with the wrong remedy.** The flag was named
   `c_terminal_residue_needs_a_different_resin`, nothing read it, and its comment named
   2-chlorotrityl resin as "the standard answer". The racemisation is **reported on trityl resin**
   — Hibino, Miki & Nishiuchi observed it for C-terminal Cys esterified to Trt resin under
   repeated 20 % piperidine/DMF — and the literature attributes the improvement to the **sulfur
   protecting group**, with Behrendt, White & Offer (*J Pept Sci* 22:4–27, 2016,
   DOI 10.1002/psc.2836) reporting MBom as the most effective of those compared, down to 0.4 %
   D-Cys. A remedy embedded in a key's own name is how the wrong one gets recommended. The key is
   renamed for the problem and the marker now reaches the screen.

### What the interface was doing to the text

The saved report called `synthesis_order` without `sequences=`, so the document a researcher
forwards to a vendor lost **every row computed from the sequences** — the Asp-X positions, the
racemisation sites, the cleavage cocktail — which is precisely the content a vendor will not raise
unprompted. One shared accessor now serves both readers.

The order-form strings carry Markdown emphasis because their first consumer was that report. The
design panel renders them through Vue interpolation, which does not interpret Markdown, so
**eighteen pairs of literal asterisks** reached the screen — inside the sentences a researcher
copies into a message to a vendor. One English position string was interpolated into both language
branches, so the Chinese form read *天冬氨酰亚胺：Asp-G at position 10。* Both were found by driving
the interface **in Chinese**; the English pass immediately before had seen almost none of it,
because the English text uses emphasis less. Severity was computed in the backend, bound as a CSS
class, and had no rule, so an Asp-Gly and an Asp-Ser looked identical; and `background: var(--lift)`
used a box-shadow value as a colour, so unmarked residues had no background at all.

## 32. Both halves of the unit seam, and the five values nobody could write down

§31 closed the forward half of the uM/µg·mL seam by stating the plate in both units. This
section records what came of following the same seam in both directions, and of asking what the
order form promises that it cannot deliver.

Four changes were investigated by independent agents and then **adversarially verified**. All
four plans came back refuted, and all four ideas were sound — the failures were mechanical, and
three of them would have shipped damage:

| what the plan said | what it would have done |
|---|---|
| `TYPICAL_PURITY` is at `synthesis_order.py:43` | line 43 is `TYPICAL_NET_PEPTIDE_CONTENT = 0.6`; the acceptance checklist would have printed **"≥ 60 %"** as the HPLC purity bar |
| researcher-facing text naming a "predicted 20 µM" | **no candidate in the database has that prediction** — a fabricated number inside shipped text |
| "a stable sort by segment index" | cannot reorder rows sharing a segment; the three rows it existed to move share one with six others, so it was a no-op |
| `headroom_dilutions` rendered as this plate's headroom | it is a policy input fixed at 1; **132 of 1042 candidates** have a real headroom of 2–4 |

Line numbers were wrong by 16, 76 and 79 across three plans, each landing an edit inside an
unrelated function. The facts the agents verified were sound and were used; the edits were
written from scratch after re-opening every file.

### The plate, checked against the prediction it will measure

Of the 1042 evaluated candidates carrying both a predicted MIC and a mass, **371 (35.6 %)** sit
above the 128 µg/mL default top well and **701 (67.3 %)** above 64 µg/mL — one dilution below
it. Median predicted MIC: 97.7 µg/mL.

One thread priced an order at a 128 µg/mL top well for three candidates the researcher chose
themselves, whose predicted MICs are **165.1, 139.8 and 235.6 µg/mL**. All three plates would
have returned "> 128" — a bound rather than a number, for every peptide paid for.

The recommendation **doubles the researcher's own top well** rather than snapping to a power of
two: the commonest censored bounds in the catalogue are 100, 128, 400, 200, 300, 256, 512 and
500 µg/mL, so a 2ⁿ grid would replace their dilution series with ours. The measured ceiling —
**p90 = 512 µg/mL**, from the 359 right-censored *bacterial* MIC bounds reported in µg/mL (the
65 fungal ones run higher and are excluded) — is **reported, never enforced**: past it the note
says the candidate is probably weak, rather than refusing the plate.

### A refusal that could have been a conversion

Across every measurement ever submitted to this deployment, **17 readings arrive beside a
prediction and all 17 were refused**: *"converting needs the peptide's actual molecular form."*
Not one comparison was ever shown.

The refusal was the right fix for a real incident — a live table had read *"MIC =64 µg/mL ·
9.69× from the predicted value"* by dividing µg/mL by µM — and the comment recording it says the
true reading is *"about 26 µM, so the real gap was roughly fourfold."* It was right about the
wrong number and wrong about the molecular form: the **measurement** does not carry it, but the
**candidate** does. Given that mass the same row now reads **25.527 µM and 3.86×** — the number
the comment itself said was correct, computed instead of described.

Censored readings are no longer silent either. A bound gives no ratio but it gives a floor:
*"> 128 µg/mL · 45.333 µM · at least 11.61× vs prediction (a floor)."* 17 refusals became 8
comparisons, 6 floors and 3 refusals — the 3 being haemolysis percentages, a different quantity
no mass would rescue. **ppm is deliberately not converted**: it equals µg/mL only at a density
of exactly 1.000 g/mL.

### Five acceptance values, and a bar for each

The form demanded HPLC purity, chiral purity, a measured net peptide content, a quantified
residual counter-ion and a mass spectrum — and gave no number to check any answer against. The
bars were written out **nine times across two files**; `< 1.0 % D-isomer` alone appeared eight
times. `ACCEPTANCE_BARS` is now the one definition, and the guard tests the **wiring**: it edits
the bar in the table and asserts the markers, the vendor-notes row and `acceptance_bar` all move
with it. Counting string literals could not tell the real definition from a comment about the
consolidation, and failed on its own docstring.

**No storage was built.** A certificate value belongs to a batch of powder, not to a candidate —
resynthesise the same sequence and the net content differs — and the measurements table has no
column for a lot. What ships is the printable half: a checklist on the card and a table in the
report with an empty column for the vendor's answer.

### What "are you sure it is done" found

Asked whether all of this was finished, the honest check found two things that were not.

**The per-arm quantity was built and left unreachable.** `organisms`, `haemolysis` and
`cytotoxicity` were passed nowhere outside the module and its tests: the tool schema exposes
`candidate_count`, `top_concentration_ug_per_ml`, `replicates`, `length` and `cysteines`, and
nothing else. Every real order therefore got the single-arm figure. Worse, the arm was labelled
*"Antibacterial MIC"* without saying it covered **one organism** — so a researcher planning a
three-strain panel read it, ordered 6.7 mg, and was short by a factor of three on the arm the
figure does cover, with nothing in the uncovered list to tell them.

This repository models one target organism per piece of research, so the default is right for
what the rest of the system assumes and wrong for the panel a real screen runs. The arm now
states the count even when it is one, and the uncovered list prices a further strain
(**+6.8 mg per candidate**) beside the haemolysis arm it already priced. The same shape as §28, where the generator
reported itself available while no interpreter could run it: a capability whose non-default
path no caller ever takes is a capability the researcher does not have.

**The tool description named none of the new outputs.** It is the mechanism by which the agent
relays anything, and it still described the form as it was before the plate check, the stock
arithmetic and the acceptance checklist existed. A researcher who is not told the plate cannot
reach their candidate orders and runs it anyway. It now names all three and says the quantity
covers one organism and no haemolysis arm.

Four CJK/Latin spacing collisions were also found by scanning the rendered panel — "按acetate",
"得10×", "稀释5×后" — all at interpolation seams where a Chinese label meets a value. The saved
report runs every string through `space_cjk_and_latin`; the panel has no such pass, so the same
sentence was spaced in the document and unspaced on screen. A template guard now fails on a
Chinese label that runs straight into the next interpolation.

### The form in the order the decisions happen

It ran purity, salt form, net content, termini, QC, quantity, lead time, format — and only then
the rows computed from the sequences, which are the only content a vendor will not raise
unprompted. Someone filling it top to bottom committed to a purity grade before learning there
was an Asp-Gly in their peptide, and met the termini row fourth although it gates the mass, the
charge, the resin and every unit conversion downstream. Three segments now — *what molecule is
this* / *what goes on the order* / *the day it arrives* — with no empty fourth segment, because
the panel omits an empty group while the report would print its heading, and the two surfaces
disagreeing is the defect being fixed.

Two rows also pointed at their neighbours **by position**, and both were wrong before any
reordering: the purity row said *"the termini row below says what to ask the vendor to look
for"* — it says nothing about LC-MS — and another said *"the row above"*, which was a storage
instruction. Both now name the row.

---

## 33. The haemolysis model was trained on 211 readings of cell death

The catalogue files everything a peptide does to a mammalian cell at a stated concentration in
one `hem` bucket. The endpoint survives only in the reading's label: `"47% 溶血"` is red cells
lysed, `"50% 细胞死亡"` is half of an unnamed cell line dead, `"LC50"` is the dose that killed
half of something. Nothing else in the record distinguishes them — no target cell, no assay, no
readout.

Three paths read that bucket, and they disagreed about it:

| path | endpoint isolated? | how |
| --- | --- | --- |
| `censored_bound_rows` | yes | its own tuple `("溶血", "HC50", "HD50")` |
| `tools/measure_censored_hc50.py` | yes | its own copy of the same tuple |
| `hemolysis_percent_rows` | **no** | kept every reading with a percentage and a dose |

So the model whose number a researcher reads as a haemolysis percentage was trained on **211
cell-death readings over 180 peptides** — 3.2 % of its 6,497 rows — and those rows were in the
held-out set its model card's metrics were computed on. The vocabulary that would have caught
it existed **twice**, which is exactly why the third reader could be written without it. It now
has one home, `backend/amp/measure/endpoints.py`, and a test asserts that every module reading
the bucket imports it.

### The complete vocabulary, and what each phrase is

Nine phrases cover all 12,075 readings in the shipped catalogue. `unknown_phrases` fails the
test and the audit tool on a tenth, because a reading whose endpoint nobody has decided must be
excluded and counted, not kept because the number beside it looks like a percentage.

| phrase | readings | measures | the number is |
| --- | ---: | --- | --- |
| 溶血 | 10,765 | haemolysis | percent lysed at a dose |
| 细胞死亡 | 618 | cell death | percent dead at a dose |
| LC50 | 163 | lethality | dose for half |
| MHC | 160 | haemolysis | **lowest** dose with any lysis |
| HC50 | 140 | haemolysis | dose for half |
| EC50 | 95 | unnamed effect | dose for half |
| LD50 | 63 | lethality | dose for half |
| IC50 | 46 | inhibition | dose for half |
| HD50 | 25 | haemolysis | dose for half |

`MHC`, `LC50`, `LD50`, `IC50` and `EC50` were already excluded, by the null `pct` the catalogue
gives a reading with no stated percentage. They are now excluded **by name**, which is a reason
rather than a side effect. `HC50` and `HD50` stay in the percent task: an interpolated
half-lysis dose states 50 % at that dose by the definition of the endpoint, and every such
reading in the catalogue carries `pct == 50`. Each row now records which readout it came from —
6,202 direct plate reads, 84 interpolated half-doses — so a model trained on both can be
measured without them.

The copy this replaced also tested `"50" in label`, which admitted six readings at 50.1–50.9 %
lysis as the half-lysis endpoint. None of the six is censored, so the censored channel's
selection is **unchanged**: 2,666 readings before and after.

### What it cost, measured two ways

Both over 16 cluster-disjoint splits that vary, paired, by
`tools/measure_endpoint_contamination.py`.

**Training effect** — the same held-out haemolysis rows, one model trained on the contamination
and one without it:

| | Δ (clean − contaminated) | 95 % CI | splits |
| --- | ---: | --- | ---: |
| Spearman | +0.0030 | [−0.0045, +0.0100] | 10/16 |
| MAE (percentage points) | **−0.25** | [−0.33, −0.17] | 16/16 |

The ranking gain is **not distinguishable from zero** and is not claimed. The percentage a
researcher reads is 0.25 points closer to the measurement, consistently, on an MAE of 22.

**Evaluation effect** — one clean model, scored on haemolysis rows only and on the test set the
old path reported:

| | Δ (haemolysis-only − mixed) | 95 % CI | splits |
| --- | ---: | --- | ---: |
| Spearman | +0.0151 | [+0.0120, +0.0184] | 16/16 |
| MAE (percentage points) | −0.14 | [−0.18, −0.09] | 16/16 |

So the published figures were **pessimistic**, not inflated: the cell-death rows in the test
set cost the model 0.015 of rank correlation it had earned. That is the opposite of the usual
contamination story and it is what the measurement says.

### What changed in the shipped artifacts

A full retrain reproduced **nine of the ten models byte for byte**, which is the check that the
change touched one endpoint and nothing else. The percent card moved:

| | before | after |
| --- | ---: | ---: |
| train / calibration / test rows | 3,880 / 1,293 / 1,324 | 3,766 / 1,256 / 1,264 |
| Spearman | 0.4027 | 0.4020 |
| R² | 0.1555 | 0.1514 |
| MAE | 22.248 | 22.256 |

**Those two columns are not a before-and-after of model quality.** They are computed on
different test sets — the right-hand one no longer contains readings of another endpoint — and
a difference between two test sets is not a performance change. The comparable numbers are the
paired ones above. The card now carries an `endpoint_isolation` block naming the vocabulary,
the readout split and what was excluded, so the next reader does not have to find this section
to know the filter is there.

### What was checked and left alone

`explorer_catalog.get_record` passes each reading's own label through to the researcher as the
`endpoint` of a toxicity row, so a cell-death reading appears under its own name rather than
as haemolysis; `amp_catalog_audit` counts the bucket without interpreting it. Neither needed
the filter, and the test that requires every reader to import the vocabulary names both as the
two exceptions, so a future change that makes either of them classify a reading will fail it.
