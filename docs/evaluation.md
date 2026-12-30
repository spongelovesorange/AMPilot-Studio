# How each model was evaluated

Every number a candidate carries comes from a model that was measured on a held-out
split before it was allowed to serve. This records what was measured, what passed,
and what was withheld for failing.

## What each candidate is judged on

A pooled MIC is the number a reviewer distrusts first, so the endpoints were split and
each split was measured rather than assumed. Every figure below is this deployment's own
held-out rank correlation — how well the model orders peptides it never saw:

| Endpoint | Model | Held-out ranking | was | R² in the fitted space | median fold error |
| --- | --- | ---: | ---: | ---: | ---: |
| MIC vs *S. epidermidis* | local baseline, 783 rows | **+0.523** | +0.432 | +0.254 | 2.58× |
| MIC vs Gram-negatives | local baseline, 4,919 rows | **+0.511** | +0.443 | +0.198 | 3.09× |
| MIC vs *E. coli* | local baseline, 4,395 rows | **+0.507** | +0.441 | +0.206 | 3.12× |
| MIC vs *K. pneumoniae* | local baseline, 543 rows | **+0.498** | +0.435 | +0.292 | 2.32× |
| MIC vs Gram-positives | local baseline, 4,628 rows | **+0.482** | — | +0.212 | 3.31× |
| MIC, pooled | local baseline, 5,601 rows | **+0.463** | +0.398 | +0.205 | 3.36× |
| MIC vs *S. aureus* | local baseline, 3,852 rows | **+0.439** | — | +0.178 | 3.03× |
| Hemolysis HC50 | local baseline, 569 rows + 333 bounds | **+0.434** | +0.229 | +0.138 | 2.55× |
| Hemolysis HC50 | HemoPI2 (external) | +0.423 | +0.423 | — | — |
| Hemolysis, % lysis | local baseline, 3,766 rows | **+0.402** | +0.346 | +0.151 | — |
| Mammalian cytotoxicity | local baseline, 273 rows | +0.392 | +0.467 | +0.040 | 2.52× |

Every model now clears the 0.25 ranking floor. The in-house HC50 model was the only one below
it, at +0.229, which is why HemoPI2 answered that endpoint by default rather than by
comparison. At +0.434 against HemoPI2's +0.423 it no longer is the weak one — but those two
figures come from different held-out sets (195 peptides against 213) and HemoPI2's own 95 %
interval, [0.306, 0.527], contains ours, so they are indistinguishable rather than a choice
already made. HemoPI2 stays the model of record until a paired comparison on the peptides both
were scored on says otherwise, and that comparison has not been run.

`R²` in each card stays the R² of the quantity the task reports, in the unit it reports — µM for
a concentration — because that is what it has always meant, what the gate in
`predictor_quality` was calibrated against, and what a reader comparing cards expects. The
fitted-space figure is reported beside it as `r2_in_fitted_space` rather than quietly replacing
a number a gate reads. For the log-fitted endpoints the two differ a great deal: HC50 is
−0.047 in µM and +0.198 in log space, and that is not a contradiction — squared error in µM is
dominated by the few large values, which is the whole reason for fitting in log space.

Regenerated on 2026-10-13 by `python tools/scripts/train_predictors.py`, after the hydrophobic
moment -- one of the fourteen features in `FEATURE_NAMES` -- was corrected to Eisenberg's
normalised consensus scale over an 11-residue window maximum, from Kyte-Doolittle over the
whole sequence. The correction moved every moment by roughly a factor of two and the retrain
moved the rankings in both directions by at most 0.043: up for HC50 (+0.195 to +0.229, its R²
crossing zero), percent lysis (+0.324 to +0.346), MIC vs *E. coli* (+0.428 to +0.441) and MIC
vs Gram-negatives (+0.429 to +0.443); down for *S. epidermidis* (+0.475 to +0.432),
*K. pneumoniae* (+0.462 to +0.435) and cytotoxicity (+0.502 to +0.467); unchanged for the
pooled MIC. No model crossed the 0.25 ranking floor in either direction, so which endpoints
may carry a threshold is unchanged.

**The correction did not make the models better, and that is the expected result.** A random
forest fits whatever feature it is given; a correctly scaled descriptor carries no more
information about MIC than an incorrectly scaled one when the two are near-monotone in each
other. The reason to fix it is that the number a researcher reads is now comparable with
published values and the published amphipathicity threshold now classifies the reference
peptides correctly -- poly-lysine scored 0.367 before, above the 0.20 threshold, so the
textbook non-amphipathic control would have been called an amphipathic helix. It is 0.031 now.
See `docs/measurement_provenance.md` §6.

The script is
byte-deterministic: two runs produce identical model files, so this table can be
reproduced from this repository rather than taken on trust. It moved for two reasons.
The models that were shipped predated the curated catalogue — `mic_regressor` was 11 MB
against 5.9 MB, trained on rows that included organism-name variants and human cell lines
this deployment has since separated — so the published figures described models the
repository no longer builds. And three sequence descriptors were corrected: the molecular
weight carried one extra water on every peptide, the net charge was a count of basic
residues rather than a charge at any pH, and the hydrophobic moment performed no angular
computation, which ranked poly-lysine above melittin. Retraining on the corrected
descriptors moved rank correlation up on four models and down on four, by at most 0.03,
with no direction: the numbers a researcher reads are now the peptide's, and the models
order candidates no differently.

None of them predicts a concentration well, so they order candidates and nothing more. That
is stated wherever a value is shown. R² is at or near zero for eight of the nine — between
−0.03 and +0.12 — and the ninth has to be named rather than covered by "throughout": the
**cytotoxicity model is at R² −0.14**, still worse than answering with the training mean for
every peptide. Its rank correlation is +0.392, above the 0.25 the screen requires, and it is
kept for that — but its IC50 is not a concentration and must not be read as one. Its training
set is also the smallest here, 273 rows. Both of those figures moved on 2026-10-14 when this
endpoint's fit was changed to log10 (R² from −0.99, ranking from +0.467); the ranking fell on
the partition the card reports and rose by +0.1125 averaged over 16 partitions that vary, which
is the comparison the recipe was chosen on. See inference 3 below.

Both figures come from `cytotoxicity_ic50_regressor_baseline.json`, which is the only place
they are recorded. They have moved twice: −0.785 before the descriptor corrections, −0.830
after them, −0.9899 after the hydrophobic-moment fix changed a model input and the regressors
were retrained again. Two docstrings and this paragraph were still quoting −0.830 one retrain
later, which is what `test_the_cytotoxicity_figures_match_the_model_card` now prevents.

For scale, this is where the field sits rather than where this deployment falls short. A
sequence-homology-controlled benchmark over 161 endpoint-specific evaluations reports that
frozen protein-language-model embeddings have the *largest* MIC regression errors while
classical models stay competitive, and that the signal for HC50 and selectivity is weaker
than for potency — which is the endpoint this deployment's own HC50 model fails on, at +0.195.
HemoPI2, the strongest published hemolysis predictor and the external model used here, scores
R² −0.025 and rank correlation +0.423 on this held-out data: the same band as everything else.
See `docs/measurement_provenance.md` for the full survey and for which published methods each
descriptor is or is not computing.

**The MIC label used to include human cell lines.** The catalogue's MIC list also carries
readings taken against "H. breast", "H. colon" and similar lines — cytotoxicity assays,
not growth inhibition — and the precomputed minimum took the smallest value without
asking which organism it came from. 86 sequences with no microbial reading at all were
being trained on as MIC, and another 78 took their label from a cell line. They are now
separated by `backend/amp/tools/organism_classes.py`, which also made the
cytotoxicity endpoint reproducible for the first time: its previous model arrived with
the transfer package, trained on rows this deployment no longer holds, so retraining
found nothing and the stale card survived while a cytotoxicity gate rested on it.

## Organism-specific MIC models

A pooled MIC label is "the lowest value anyone recorded against any organism", which is
not a question a clinician asks. The catalogue records which species each measurement was
made against, so a model can be trained per organism. Whether that is *better* was
measured rather than assumed: each specialised model and the pooled model were scored on
the same held-out split for that organism, and the difference put through a paired
bootstrap. **This table and the rule under it were re-measured on 2026-10-14, and the served
list changed.** The intervals it used to carry came from `_cluster_split`, which takes no seed
and returns the same partition on every call, so they were row bootstraps inside one draw. Every
figure below is now a paired comparison over **16 cluster-disjoint partitions that vary**, with
the frozen partition reported beside it.

| Target | Gain (95% CI) | Splits positive | Frozen partition | Sep 28 gain | Served |
| --- | --- | ---: | ---: | ---: | --- |
| *Staphylococcus aureus* | **+0.0766 [+0.0604, +0.0924]** | 16/16 | +0.0522 | +0.0438 | **yes — new** |
| Gram-positive bacteria | **+0.0545 [+0.0432, +0.0649]** | 16/16 | +0.0568 | +0.0187 | **yes — new** |
| *Klebsiella pneumoniae* | +0.0586 [+0.0226, +0.0927] | 14/16 | +0.1368 | +0.1245 | yes |
| *Escherichia coli* | +0.0431 [+0.0301, +0.0574] | 16/16 | +0.0534 | +0.0850 | yes |
| Gram-negative bacteria | +0.0371 [+0.0282, +0.0460] | 16/16 | +0.0092 | +0.0672 | yes |
| *Staphylococcus epidermidis* | +0.0290 [−0.0023, +0.0616] | 10/16 | +0.0411 | +0.1105 | yes — **exception, see below** |
| Fungi | +0.0365 [+0.0175, +0.0548] | 13/16 | +0.0231 | +0.0044 | no — too few splits positive |
| *Pseudomonas aeruginosa* | +0.0260 [+0.0091, +0.0444] | 12/16 | −0.0017 | −0.0207 | no — too few splits positive |
| *Acinetobacter baumannii* | **−0.0634 [−0.1043, −0.0238]** | 5/16 | −0.0475 | +0.0849 | no — **pooled is better** |

The rule is now two clauses: **the interval excludes zero AND at least 14 of the 16 splits are
positive.** The second is the lesson of the re-measurement. A bootstrap over 16 split-level
deltas estimates the uncertainty of the *mean* gain and is narrowed by averaging, so on a small
endpoint it can exclude zero while a single fresh split goes the other way as often as not —
which is exactly fungi (13/16) and *P. aeruginosa* (12/16). Both have mean intervals excluding
zero and neither is served.

**Two targets were being withheld from researchers on a draw.** *S. aureus* was refused on
+0.0438, 95% CI [−0.0014, +0.0814] — an interval that crossed zero by 0.0014. It is the largest
gain of the nine, positive on every split tried, with 6,418 rows; and rerun on the frozen
partition against today's models it qualifies there too. Gram-positive was refused on +0.0187
and measures +0.0568 on that same frozen partition, significant in 16 of 16 forest seeds. In
both cases the September number was a draw rather than a verdict. Anyone asking about the
most-studied Gram-positive pathogen in the catalogue was getting the pooled label.

**Two signs reversed.** *A. baumannii* was +0.0849 and this documentation named it one of the
two most worth revisiting; it is in fact the only one of the nine whose specialist is *worse*
than pooled. An independent replication agrees on the direction and could not confirm
significance — its interval crosses zero, the per-split sd is 0.141, and dropping one 19-row
similarity cluster flips the sign — so what is established is that the recommendation was
backwards, not that the specialist is reliably worse. *P. aeruginosa* moved the other way, from
−0.0207 to +0.0260; the "changed sides after curation" story told here was a property of one
partition. It is still not served, for the split-count clause.

***S. epidermidis* is served as a named exception.** Re-measured it is +0.0290 [−0.0023,
+0.0616], 10/16, and meets neither clause. It stays because an independent replication of the
same question measured it at +0.0620 [+0.0376, +0.0879] and placed *K. pneumoniae* below zero
instead; on evidence two implementations disagree about, withdrawing a model that is already
answering is the worse error. Its interval is published on its card, so the advantage is not
overstated. Both it and *K. pneumoniae* are the small endpoints — 1,304 and 904 rows, per-split
sd 0.068 and 0.076 against 0.019 for Gram-negative — and neither is as settled as the old table
implied.

The pooled arm has to be de-leaked or none of this means anything: every target's sequences are
also pooled rows, so one similarity clustering is built over all 9,335 pooled sequences and
shared by both arms, and for each target and split the pooled arm drops *every* pooled row whose
cluster is held out, not only the identical sequences. Leaving it unpruned is worth +0.17 to
+0.35 Spearman and reverses the sign of all nine gains — which is also how we know the September
table was not measured that way, since 8 of its 9 gains were positive. The gain follows the
*label*: replacing a specialist's organism-specific labels with pooled ones on its own rows
collapses it to the pooled model's score.

`tools/measure_organism_specialisation.py` regenerates every figure above and, with `--write`,
`backend/amp/data/model_cards/organism_model_decisions.json`. That file was written by hand
until 2026-10-14 and nothing updated it when the regressors were retrained, which is why it
described models that no longer existed. A model that was measured and turned down is still a
result, so the targets not served are kept there with the reason, and a run can say that the
model for the organism you asked about was tried rather than missing.

A specialised model is used only when the request names that organism or class, in
English or in Chinese; a genus alone, a sibling species, or an unstated target all fall
back to the pooled model. Where several apply — *P. aeruginosa* names a species model,
its Gram-negative class model and the pooled model — the screen takes whichever ranks
unseen peptides best and lists the others beside it, so a disagreement stays visible.

## HemoPI2 hemolysis predictions

The hemolysis endpoint uses **HemoPI2.0** (Rathore et al., *Commun Biol* **8**, 176 (2025)),
published by another group under the **GNU General Public License v3.0**. It is vendored
under `models/hemopi2/` and run as a **subprocess**: none of its code is imported into or
linked with AMPilot, and `models/hemopi2/NOTICE.md` records the licence, the citation and
the two local bug fixes its published scripts needed to run at all.

It is there because AMPilot's own HC50 baseline cannot order candidates. On 213 peptides
from the local catalogue that appear in neither of HemoPI2's published datasets — so the
program had seen none of them — it reaches a held-out rank correlation of **0.423**
(95% CI 0.31–0.53) against the baseline's **0.193**, which is what makes a stated
low-hemolysis requirement checkable again rather than `not_assessable`. Its absolute
accuracy is poor (R² about zero, median error 2.2-fold), so it is an ordering tool and
its µM values are never reported as assay results.

Each evaluation runs one subprocess for the whole batch and caches by sequence under
`<runtime>/cache/hemopi2`. The program shells out to a bare `python3` for its feature
step, so the adapter puts its own interpreter's directory first on `PATH`; without that
it fails under launchd, where `python3` resolves to an interpreter with no pandas.
`AMPILOT_HEMOPI2_ROOT`, `AMPILOT_HEMOPI2_PYTHON` and `AMPILOT_HEMOPI2_TIMEOUT_SEC`
override the defaults. If the program or its weights are absent the endpoint disappears
from the registry; nothing substitutes a value for it.

## The targets are fitted in linear micromolar, and that is most of the R-squared problem

Measured, not argued. Same rows, the same 80 %-identity transitive split, the same forest, over
**10 forest seeds** — only the target space differs. Mean ± sd, at `n_estimators=300,
min_samples_leaf=1`:

| endpoint | R² (µM, linear fit) | R² (µM, log10 fit) | R² (log space, log10 fit) | Spearman raw | Spearman log10 | median fold error |
|---|---:|---:|---:|---:|---:|---:|
| MIC pooled | 0.0011 ± 0.0060 | 0.0589 | **0.1735 ± 0.0035** | 0.3638 ± 0.0046 | **0.4246 ± 0.0027** | 6.01× → **3.34×** |
| MIC vs *E. coli* | −0.0696 ± 0.0118 | 0.0410 | **0.1637 ± 0.0059** | 0.4153 ± 0.0045 | **0.4445 ± 0.0052** | 4.29× → **3.15×** |
| HC50 | −0.0150 ± 0.0093 | −0.0765 | **0.1507 ± 0.0065** | 0.2274 ± 0.0129 | **0.3572 ± 0.0068** | 2.58× → **2.39×** |
| cytotoxicity IC50 | −0.6718 ± 0.1363 | 0.0353 | **0.1729 ± 0.0118** | 0.5341 ± 0.0098 | 0.5238 ± 0.0100 | 2.01× → 2.32× |

**The two R² columns this table used to carry were not the same quantity, and putting them side
by side turned a loss into a gain.** "R² raw" is the R² of a µM prediction; the bolded "R² log10"
is computed in log space, against a different denominator. The middle column above is the one
missing comparison — the log10 fit's R² scored back in **µM**, on this same deterministic split —
and read in one unit the transform *costs* R² on three of the four endpoints, HC50 included,
where it goes −0.0150 → −0.0765. Paired over 16 varying splits at the shipped forest the cost is
not marginal: MIC pooled **−0.1435 [−0.1742, −0.1127], 0 of 16 splits positive**, E. coli
**−0.1361 [−0.1492, −0.1231], 0 of 16**. log10 is still the right fit, for the reason it was
adopted — it is the ordering and the fitted-space fit that improve — but it is a trade and this
table presented it as free.

**The median fold error column is reproduced by its own control on the two MIC endpoints, so it
is not evidence of accuracy there.** Permuting every label and re-running the identical
log10-against-linear contrast — same clusters, same split, same forest seed, no learnable signal
left — still improves fold error, and improves it *more* than the real data does: MIC pooled
**−3.96× [−4.21, −3.73] (16/16)** against the real −1.87×, E. coli **−0.96×** against the real
−0.71×. Any constant predictor in log space collects this, because the inverse transform moves
the centre from the arithmetic to the geometric mean, and pooled MIC has median 4 µM against
mean 28.2 µM. So "6.01× → 3.34×" is a property of the back-transform. The HC50 and cytotoxicity
fold gains are real: for both, the permutation control moves the other way (+0.19×, +0.32×).

The Spearman columns do pass their control (the permuted contrast crosses zero on all four
endpoints), with one exception: **HC50's ranking gain does not clear its own control under the
shipped recipe.** Real +0.0384 [−0.0103, +0.0841] (13/16, crossing zero) against a permutation
control of +0.0270 [+0.0013, +0.0531]. It is significant only when the AAC features are *not*
also present (+0.0591 [+0.0276, +0.0901], 13/16), so on HC50 the two levers overlap and the
transform cannot be credited separately.

Read every ± in this table as **forest** variance and not split variance. `_cluster_split` takes
no seed: it orders similarity clusters by a stable hash and fills the test side from the front,
so it returns the same partition every time, which is what makes a shipped artifact
reproducible. A seed therefore varies the forest only, and the spread above is narrower than
the spread over splits — materially so. Measured on the HC50 regressor in its
censored-rows-discarded configuration: the shipped deterministic split gives Spearman 0.4124,
while the mean over 16 randomly drawn cluster-disjoint splits is 0.3660. The single partition
this repository trains on is a favourable draw by about +0.046, and no ± in this table would
have told you that. `tools/measure_censored_hc50.py` carries a `seeded_split` that does vary,
and every interval quoted in the censoring section below comes from it.

The raw-space baselines reproduce the shipped model cards closely — MIC pooled R² 0.0011 against
the card's 0.0086, HC50 Spearman 0.2274 against 0.2293 — which is what makes the comparison
worth anything. Every gain is many standard deviations wide.

### Why the linear space was always going to give R² ≈ 0

MIC over 9,335 rows: median **4 µM**, maximum **1000**, mean **28.2**. A 250-fold right-skewed
target fitted under squared error in linear space puts almost all of the loss on a handful of
large values, so the fit explains nearly none of the variance of the values anyone cares about.
Every published regressor for these endpoints works in log space: ConsAMPHemo states that "a
natural logarithmic transformation is applied during the data processing", and APEX regresses
log MIC. `predictor_training` does not — `y_train` is the raw label.

So the standing claim in this document, that these models order candidates and do not predict
concentrations, is **partly an artifact of the fitting space rather than a property of the
problem**. A median fold error of 3.3× is still not an assay, but it is a different statement
from 6.0×.

### Three consequences worth stating before any retrain

1. **Spearman improves too**, which is not automatic: rank correlation is invariant to a
   monotone transform of the *target*, but the loss changes, so the forest learns different
   splits. MIC pooled gains +0.061 (13 sd) and HC50 +0.130 (10 sd).
2. **HC50's 0.227 was a property of one partition, not of the model.** `screening._ranking_ability`
   requires Spearman ≥ 0.25 to let a model order candidates, and the in-house HC50 model was
   read as 0.227 on the deterministic split and therefore excluded, which is the whole reason
   HemoPI2 answers that endpoint. Over 16 varying splits the *linear* arm averages
   **0.3307 ± 0.0857** — already above the floor. The shipped partition happened to sit about
   0.20 low for this endpoint. The disqualification that set the model of record was a draw,
   and the inference drawn from it below should be read with that in mind.
3. **Cytotoxicity is not a trade-off, and the decision taken on this row was wrong.** Read on
   the deterministic split the Spearman looked flat-to-negative (0.534 → 0.524), and a follow-up
   measurement "paired over 12 seeds, negative in 12 of 12" was taken as settling it, so the
   endpoint kept its linear fit. Those 12 were forest seeds on that one partition. Re-measured
   at the shipped forest over 16 varying splits, log10 wins on all three metrics at once:
   Spearman **0.3685 ± 0.1608 → 0.5164 ± 0.1537, delta +0.1478 [+0.1118, +0.1814], 16 of 16
   splits positive**, R² in µM **+0.5555 [+0.2984, +0.8288]**, median fold error **−0.3876
   [−0.5450, −0.2134]** — and the permutation control runs the other way on fold error (+0.32×),
   so the gain is learned. This is the one audited lever whose *direction* reversed, and it is a
   landed decision: the cytotoxicity IC50 a researcher reads today comes from the linear fit.

This is a measurement, not a change: nothing has been retrained. The live server is already one
retrain behind its own model cards (see `measurement_provenance.md` §25), so a retrain here
would create a third generation. The transform, and whatever else survives auditing, belong in
**one** coordinated retrain and deploy.

## Why our numbers look worse than the published ones

Our best MIC rank correlation is **+0.443**. APEX reports **0.582** and ConsAMPHemo reports
R² **0.653** for hemolysis. Read side by side those three numbers say we are behind. They are
not comparable, and the reason is the split, not the model.

| figure | what it is | split | comparable to ours? |
|---|---|---|---|
| ours, +0.443 | Spearman, MIC vs Gram-negatives | 80 % identity, transitive union-find components, calibration set disjoint from test | — |
| APEX, 0.582 | Spearman, MIC | random | **no** |
| APEX, 0.404 | Spearman, MIC, prospectively on newly synthesised peptides | nothing shared with training by construction | **yes** |
| ConsAMPHemo, 0.653 | R², ln(HC50) | single 80/20 hold-out on 1 439 pooled DBAASP rows, no identity threshold | **no** |
| HemoPI2, +0.4226 | Spearman, HC50, measured here | 213 peptides absent from both of its published datasets | **yes** |

### What a random split does to a peptide dataset

AMP catalogues are built from families. A random 80/20 split of a pooled MIC table puts
near-identical peptides — single substitutions, truncations, the same peptide measured in two
labs — on both sides of the line. The model is then asked about sequences it has effectively
already seen, and the held-out figure measures memorisation as much as generalisation. This is
not a subtle effect in this field: AMPBench-MT, which re-ran 161 endpoint evaluations under
homology control, found the ranking of model families changes under it.

Our split assigns components by normalised Levenshtein identity ≥ 0.8 and unions them
transitively, so an entire family lands on one side. The calibration set is disjoint from the
test set as well, so the thresholds are not fitted on what they are scored against. Both
choices lower the number, and they are recorded in every model card as
`similarity_threshold: 0.8` and `calibration_disjoint_from_test: true`.

The field's usual practice is a 70 % CD-HIT cluster split. Ours is stricter.

### The one honest comparison

APEX's own prospective figure — **0.404**, on peptides synthesised after the model was
fixed — is the number to put beside our 0.443, because a prospective evaluation and a
homology-controlled holdout are asking the same question: how does this do on something it has
not seen? On that comparison our MIC baseline is not behind.

We do not claim it is ahead either. The two figures come from different datasets, different
organisms and different assay collections, and §12 of `measurement_provenance.md` records why
APEX cannot be run on our data to settle it: 94.2 % of our MIC catalogue overlaps its training
set, so any evaluation we ran would be scoring it on its own training data.

### What this means for anyone reading our results

- A rank correlation is only interpretable together with its split. Quote both or neither.
- Do not compare our figures to a published figure without checking how that one was split.
  Three of the five rows above cannot be lined up, and in every case the uncontrolled split is
  the higher number.
- Our absolute accuracy is poor and we say so: R² sits at or near zero for the hemolysis
  endpoints and at −0.99 for cytotoxicity, which is worse than answering with the training
  mean. These models order candidates; they do not predict concentrations.

## TC-SRF inference and validation

Inference reads `models/tc_srf_amp/prot_flow/data/peptides_pretrain/train.lengths.json`.
Its SHA-256 is pinned in `.env` and recorded with `source.sha256` in the saved inference
summary and application diagnostics. It contains 2,003,080 original record weights.
Each raw length is clipped before frequencies are merged; with `max_sequence_len=50`,
`max_len=48`, and the count at 48 is 370,890 (including raw lengths 49 and 50).
The original multinomial sampling API and random seeds are unchanged. Original training
calls still use FASTA. There is no fixed-length mode, synthesized training FASTA, or retraining.
Missing/invalid statistics fail explicitly.

Probability arrays matched the original algorithm exactly on both local NumPy 2.0.2 and
1.26.4. Within each version, 10,000 samples matched at the same seed. The Mac comparison
uses the supplied raw-length counts, since the original FASTA is not on this machine;
cross-version sample-by-sample identity is not promised.

Two real CPU runs, one candidate each, loaded EMA weights: 6.92 s / 2.66 GiB peak child
RSS and 18.00 s / 3.04 GiB. Outputs had 32 and 19 residues. The second output did not
meet all requested attribute bins. Local AMP-Select evaluation completed in 2.75 s;
these are computational outputs, not experimental activity or toxicity measurements.
Cancellation and timeout reaped the real generator subprocess; the shared heavy-job
queue and cancellation of a waiting job passed a focused test.

Load warnings were retained: the ESM pooler has two newly initialized parameters
(`esm.pooler.dense.bias/weight`); inspected encoder code uses `last_hidden_state`, not
the pooler output. Torch/Transformers emitted deprecation warnings. The original torch
2.1.0 wheel has an x86_64 WHEEL metadata tag although its installed binary is arm64 and
CPU inference succeeded; `pip check` reports that metadata inconsistency. No model
dependencies were silently upgraded to suppress it.

Deployment validation: 317 backend tests passed (one optional model test skipped),
58 frontend tests passed, typecheck/build passed. After the sampler changes, 51 focused
regression tests plus one heavy-queue test passed; the five sampler tests also passed
in the generator environment. Live account/API/SSE isolation, attachment/document export,
Trash, feedback, provider streaming/tool calls, desktop/mobile login gestures, theme
switching and all 40 universe elements were checked. Public HTTPS passed 31 API
checks and a complete 12-check browser rerun with no console errors; an initial
console error was not reproduced. SSE streamed a real tool call and answer in 4.16 s.
A public single-candidate generation/evaluation task completed in 17.8 s.
Mainland-China networking remains untested. Tests used an explicit public edge
resolver during the new domain DNS propagation; see the current-state note above.

## What an upgrade audit found, and what survived it

Six agents measured five upgrade levers on top of the log10 transform, each required to keep the
80 %-identity transitive split, to repeat over seeds, and never to choose anything by looking at
test. A seventh audited them adversarially. It rejected six claims and found two things nobody
was assigned.

### Adopt

Re-measured 2026-10-14 over **16 cluster-disjoint splits that vary**, paired per split. The
figures this table carried before were taken over 10 forest seeds on the single partition
`_cluster_split` always returns, and for three of the four levers that partition misplaced the
point estimate — twice to the wrong sign. Every interval below is a percentile bootstrap over
the 16 per-split paired deltas, with the sign count beside it.

| change | measured over 16 varying splits | endpoints |
|---|---|---|
| **log10 target** | pooled MIC Δρ **+0.0556** [+0.0444, +0.0692] (16/16); R² in **log space** +0.0641 [+0.0312, +0.0973], but R² in **µM −0.1435** [−0.1742, −0.1127] (0/16) — the transform costs µM R² and buys ordering. Fold error improves, and a label-permutation control improves it *more*, so the fold gain is the back-transform and not accuracy. HC50's Δρ +0.0384 [−0.0103, +0.0841] crosses zero and does not clear its own control | all concentration endpoints, not hemolysis percent. **Cytotoxicity is now measured the other way and its linear fit is wrong — see inference 3** |
| **lift the 5000-row cap** | pooled MIC rows 3000→5596, Δρ **+0.0256** [+0.0172, +0.0334] (15/16), Δfold −0.0608 [−0.0967, −0.0229]; hemolysis percent Δρ +0.0112 [+0.0014, +0.0207] (11/16); Gram-negative +0.0103 (15/16); *E. coli* **+0.0104** [+0.0055, +0.0157] (13/16). **ΔR² does not survive**: −0.0024 [−0.0089, +0.0053] pooled, and a reliable *loss* on Gram-negative, −0.0128 [−0.0200, −0.0058]. The fixed split gave the wrong sign on both *E. coli* and Gram-negative, calling the lever harmful where it helps | pooled MIC, hemolysis percent, *E. coli*, Gram-negative — the four where the cap binds |
| **+20-dim amino-acid composition** | pooled MIC Δρ **+0.0429** [+0.0335, +0.0516] (16/16), Δfold −0.1025 [−0.1324, −0.0705]; *E. coli* +0.0389 [+0.0316, +0.0470] (16/16); Gram-negative +0.0293 [+0.0209, +0.0370] (15/16). ΔR² in µM is **not** measurable (+0.0028, crossing zero); the R² gain is in the fitted space, +0.0393 (16/16). Both controls — noise, and the real columns permuted across peptides — reproduce nothing | the three MIC endpoints **only** |
| **`max_features='sqrt'`** | Δρ excludes zero on **3 of 8** endpoints, not 5 of 6: pooled MIC +0.0133 [+0.0085, +0.0178] (14/16), Gram-negative +0.0211 [+0.0141, +0.0292] (16/16), *E. coli* +0.0135 [+0.0089, +0.0183] (15/16). A coin flip on *K. pneumoniae* (+0.0016), *S. epidermidis* (+0.0107), hemolysis percent (+0.0042), HC50 and cytotoxicity. **Not a free ranking gain**: µM R² falls measurably on all five MIC endpoints, −0.019 to −0.051, every interval excluding zero (pooled 0.061 → 0.035) | kept where it ships; the three MIC endpoints are the only ones where it is distinguishable |

### The best gain-to-risk change is one integer, and it is a two-copies bug

`train_predictor_baselines` caps rows per task. Its default was raised to 50000, with a comment
above it reading *"The cap was discarding roughly half the usable MIC rows and a fifth of the
hemolysis readings. Training on everything the catalogue offers costs a couple of minutes once."*

`tools/scripts/train_predictors.py` is the only caller that ever runs a retrain, and it declared
`--max-rows-per-task` with its own default of **5000**, overriding the function on every run. The
fix changed the signature; the comment recorded it as done; the consequential copy stayed stale.
**Every shipped regressor has been trained on 5000 rows of the 9335 available.** The cap is
applied *before* `assign_similarity_components`, so it does not merely subsample — it changes
which similarity components exist, and therefore the split.

The CLI now reads the function's defaults through `inspect.signature`, and a test forbids any
restated default in that file.

### Rejected

- **Geometric-mean MIC labels** — the biggest number in the whole report (+0.044 ρ on
  singly-measured peptides) and it does not survive. Predicting the `min` definition the product
  actually reports, training on the geometric mean gives Δρ **+0.0001** (noise), R² **−0.2435**,
  fold error **+0.82** (10/10 worse). The gain was from swapping to an easier target, not a
  better model. **But the label confounding it exposed is real and belongs on the record:**
  `Spearman(number of readings, log10 min) = −0.3555`, and the median label drifts
  **11.0 → 8.0 → 3.7 → 1.9 µM** across reading-count buckets purely because someone ran the
  assay more times. That is 12.6 % of the rank variance explained by a column the model cannot
  see and which is identically zero for a newly designed peptide.
- **AAC on hemolysis percent and cytotoxicity** — sign-flips under a stricter identity threshold.
- **Swapping the estimator family** — XGBoost, LightGBM, CatBoost, TabPFN and torch are all
  absent, so modern gradient boosting and in-context tabular models remain genuinely untested;
  among the seven installed sklearn families none beat the forest.
- **"More data" as something actionable today** — the slope is real (×2.5 same-kind rows → +0.066
  ρ on cytotoxicity) but every remaining on-disk source measured zero or negative, and
  DBAASP/GRAMPA/APD/DRAMP/YADAMP/DADP/Hemolytik are already in the catalogue. Realising it needs
  an external download and an overlap check first.
- **Eleven of the twelve starred feature families** — fifteen families scored on test across six
  endpoints with the champion then picked, with no validation stage. Best-of-N on test.

### Two methodological catches worth keeping

**All five lever agents fitted on train + calibration while the live pipeline fits on train
alone.** That is why their absolute baselines were reproducible only to four decimals under the
wrong protocol. It matters beyond tidiness: folding the calibration partition into training
collapses the conformal residual this repository reports to researchers, from 0.830 to 0.302
log10 units for cytotoxicity (a 6.76× band becoming 2.00×) and from 1.018 to 0.400 for HC50
(10.42× → 2.51×). The uncertainty band would have narrowed for free. Every number above is the
re-run under the shipped protocol.

**Assay noise is not the bottleneck.** Over 39,347 (peptide, organism) cells, 12,082 have repeat
readings and 40,314 reading pairs: the median pair differs by **1.43×**, and within-cell variance
is 0.0313 against a total of 0.5419 — a ceiling of R² ≈ 0.84–0.94. The models sit near 0.21–0.26.
Put plainly: **a repeat of the same peptide against the same organism differs by 1.43×, while the
model's fold error is 3.1× — more than twice as far off as the assay's own reproducibility.**
So representation and data remain the right direction; the data is not too noisy to learn from.


## The recipe retrain, as it actually came out

Run on 2026-10-14 by `python tools/scripts/train_predictors.py`, adopting what survived the
audit. Measured against the cards it replaced:

| endpoint | ρ before | ρ after | Δ |
|---|---:|---:|---:|
| Hemolysis HC50 (in-house) | +0.229 | **+0.412** | **+0.183** |
| MIC vs *S. epidermidis* | +0.432 | **+0.523** | +0.091 |
| MIC vs Gram-negatives | +0.443 | **+0.511** | +0.068 |
| MIC vs *E. coli* | +0.441 | **+0.507** | +0.066 |
| MIC, pooled | +0.398 | **+0.463** | +0.065 |
| MIC vs *K. pneumoniae* | +0.435 | **+0.498** | +0.063 |
| Hemolysis, % lysis | +0.346 | **+0.403** | +0.057 |
| Mammalian cytotoxicity | +0.467 | +0.467 | ±0 — nothing adopted |

The % lysis row is the pair this upgrade produced, both figures from the same protocol. That
card was retrained on 2026-10-15 on 3,766 endpoint-isolated rows and now reads ρ **+0.402**,
R² **+0.151**; the +0.403 above was measured on a test set that still held cell-death
readings. The two are not a before-and-after of anything — different test sets — and the
paired measurement of what the endpoint filter cost is in
`tools/measure_endpoint_contamination.py`: Δρ **+0.0030** [−0.0045, +0.0100], 10/16, and MAE
**0.25 percentage points better**, [0.17, 0.33], 16/16.

### The forecast was wrong about cytotoxicity, and measuring at the shipped size is why

The audit forecast cytotoxicity as log10's biggest single win: R² from −0.83 to +0.26, ρ to
+0.567. It measured that on a 400-tree forest with `min_samples_leaf=2`. **This pipeline ships
80 trees and `min_samples_leaf=3`**, and at that size log10 is a large, consistent loss there:
paired over 12 seeds, ρ **0.4898 → 0.3385**, Δ **−0.1513 ± 0.0347, negative in 12 of 12 seeds**,
median fold error 1.98× → 2.71×. R² does improve, from −1.2458 to −0.0274.

So on that partition cytotoxicity is the one endpoint where the three metrics disagree about
direction, and with 273 training rows and 93 test rows the ranking is what the product uses it
for. That was the basis for keeping linear, and **it was wrong, because all twelve of those
seeds scored the same partition.**

Re-measured on 2026-10-14 over 16 cluster-disjoint splits that do vary, log10 wins on all three
metrics at once, every interval excluding zero: ρ **+0.1125 [+0.0649, +0.1599]** (13/16), R² in
µM **+0.3342 [+0.0738, +0.6366]**, median fold error **−0.2489 [−0.4125, −0.0844]**. No other
endpoint in the study moves all three the same way. The permutation control also runs the right
way here (+0.32× on fold error, i.e. log10 is *worse* under permuted labels), so the gain is
learned rather than an artefact of the back-transform — which is exactly what the same control
shows it to be on MIC.

The −0.1513 above is not a mistake and reproduces exactly on that partition, which is the point:
with 457 rows and a per-split ρ standard deviation near 0.15, one partition decides nothing.
**log10 ships**, and the visible cost is that the card — which reports that one partition —
now shows ρ 0.3917 where it showed 0.4668, and R² −0.138 where it showed −0.9899. The recipe
was chosen on which fit generalises to unseen peptides, which is the mean over splits, not on
the split the artifact happens to be scored against.

The audit's own warning was about the *fit protocol* (train versus train + calibration). The
same warning applies to the estimator size, and it is the stronger version of the lesson: **a
lever measured on a different model than the one that ships is a lever measured on a different
model.** Every figure in the table above is from the shipped configuration.

### What each endpoint got, and why they differ

| endpoint | target space | extra features | max_features |
|---|---|---|---|
| MIC (all five) | log10 | +20 amino-acid fractions | `sqrt` |
| Hemolysis HC50 | log10 | +20 amino-acid fractions | default — `sqrt` is not distinguishable here (−0.0087 over 16 varying splits; the fixed split read +0.0270 and would have adopted it) |
| Hemolysis % lysis | **linear** — a bounded 0–100 percentage | none — AAC measured worse | `sqrt` |
| Mammalian cytotoxicity | **linear** | none | default |

The recipe is recorded in each model card under `training_recipe`, because without it the
per-endpoint differences read as an oversight rather than four measurements. The artifact
records it too, and the inference path reads it from the artifact and never from the task
table — the `.joblib` files are gitignored and travel separately from the code, so an artifact
trained under one recipe must keep being served the way it was trained. A log-fitted MIC model
served without the inverse returns 1.5 where the answer is 32 µM, and that number looks
entirely plausible.

### Honest limits of this retrain

- **Hemolysis percent gained ranking only.** Mean MAE 22.38 → 22.4 percentage points. The
  percentage a researcher reads is no more accurate; only the candidate order improved.
- **Cytotoxicity is unchanged**, and it is the clearest case in the study for a different model
  class. TabPFN on 273 rows is the most likely remaining win and could not be tested: XGBoost,
  LightGBM, CatBoost, TabPFN and torch are all absent from this environment.
- **R² in µM got worse for two endpoints** while everything else improved: HC50 +0.005 → −0.047
  and cytotoxicity unchanged at −0.990. For HC50 that is the expected cost of fitting in log
  space, paid against a +0.183 ranking gain and a fold error of 2.34×.
- **The paired-bootstrap evidence for the organism models is now three retrains stale**, and
  the gap widened rather than closed — all four served models moved again, and so did the
  pooled model each was compared against. `organism_model_decisions.json` records the new
  drift; the re-measurement still needs its leakage rule settled.
- **Nothing is deployed.** These artifacts are in the development worktree. Production is still
  on the Sep 30 generation.


## The right-censored haemolysis peptides now train the HC50 regressor, as bounds

513 catalogue peptides have a 50 %-haemolysis reading that is a **bound**: the assay reached its
highest tested dose without 50 % lysis, so the record reads ">200 µM" and the `hc50` column is
NULL. They never reached training. Their bounds have median 200 µM against the 55 µM median of
the rows that do train, so they are systematically the *safe* peptides, and a model fitted
without them is fitted on the haemolytic half.

Measured over **16 cluster-disjoint splits that actually vary** (`tools/measure_censored_hc50.py`,
`seeded_split`), five configurations, paired per split, against discarding them:

| configuration | Spearman vs discard | R² vs discard | median fold error vs discard |
|---|---|---|---|
| bound as the fitted value | +0.0330 [+0.0100, +0.0567] | +0.0889 [+0.0490, +0.1298] | +0.022 [−0.073, +0.100] |
| **bound as a bound (Buckley–James)** | **+0.0262 [+0.0065, +0.0474]** | **+0.0787 [+0.0312, +0.1271]** | +0.051 [−0.029, +0.128] |
| one constant for every censored row | +0.0404 [+0.0170, +0.0655] | +0.1110 [+0.0823, +0.1414] | +0.080 [−0.028, +0.166] |
| bound × k, k tuned inside train | +0.0421 [+0.0128, +0.0732] | −0.1720 [−0.3745, +0.0086] | **+0.235 [+0.084, +0.365]** |

Every form of including them beats excluding them, and the interval excludes zero for all four.
**Buckley–James is the one that ships** — initialise each censored row at its own bound, then
replace it with max(bound, the model's own prediction) and refit (Buckley & James, *Biometrika*
66:429–436, 1979). It is not the best-scoring row. It is the only one that never records a
concentration the experiment did not establish, and its deficit against the forms that do is
inside noise (−0.0068 Spearman against bound-as-value, 95 % CI [−0.0134, +0.0005]). `bound × k`
is rejected on measurement, not taste: it takes the best one-sided numbers and is the only
configuration that *significantly* worsens median fold error.

### What the controls refuse to let us claim

Two controls decide what this change is allowed to say, and they overturned the reading it was
first given. Replace every censored row's bound with **one constant**, or **shuffle** the bounds
among the censored rows, and the directional improvement survives intact — in fact it gets
*bigger*:

| | bound satisfaction on censored holdout | gain over discarding |
|---|---|---|
| discard (previous behaviour) | 8.0 % | — |
| bound as a bound (Buckley–James) | 21.8 % | +0.1368 [+0.1193, +0.1537] |
| one constant for all of them | 20.7 % | +0.1270 [+0.1113, +0.1432] |
| **bounds shuffled among them** | **23.1 %** | **+0.1516 [+0.1335, +0.1699]** |

(Every figure in the two tables above is a mean over the 16 varying splits. The model card
reports the same quantities for the **one** deterministic partition the shipped artifact was
trained on, so its `bound_satisfaction_rate` is a single draw and will not equal 21.8 %.)

So the fact that today's model under-predicts these peptides' safety 92 % of the time is real,
and "including the bounds roughly halves it" is **not evidence that the bound values carry
information**: a shuffle does it better. Bound satisfaction is a level statistic, and anything
that shifts predictions upward improves it — which is why `bound × k`, a pure upward shift,
wins it outright at 46.3 % while carrying the worst R² of any configuration.

On the only target that is a genuine measured concentration — the uncensored held-out rows —
the per-row bound values do not beat a single constant: −0.0142 Spearman, 95 % CI
[−0.0354, +0.0073], 6 of 16 splits positive. The bounds *do* predict **each other** (ranking the
held-out bounds, +0.1129 [+0.0795, +0.1481] over the constant, 16 of 16), but ranking bounds is
partly ranking which dose an experimenter stopped at, and whether that choice was independent
of the peptide's true HC50 cannot be tested from these data (Tsiatis, *PNAS* 72:20–22, 1975).

The claim is therefore exactly one sentence long: **including these rows as bounds beats
excluding them.** No ranking gain is attributed to the bound values, and the model card carries
that refusal in a `not_claimed` field so a reader of the gain cannot mistake its source.

### What it does to individual predictions

Every prediction moves up, which is the point and also the cost. Against the previous
discard-trained artifact, on reference peptides (µM):

| peptide | discard | bounds | literature |
|---|---|---|---|
| melittin | 51.25 | 68.72 | ~1–3, strongly haemolytic |
| pexiganan | 43.69 | 69.42 | ~100–200, safe |
| buforin-II | 80.05 | 163.06 | safe |
| magainin-2 | 218.80 | 241.38 | ~120–200, safe |
| LL-37 | 37.25 | 41.28 | ~30–60 |

The safe peptides move toward their literature values and melittin, already wrong by more than
an order of magnitude at 51 µM, moves further wrong at 69 µM. That is the shape of the trade:
this endpoint's in-house regressor has never been able to call a strongly haemolytic peptide,
which is exactly why HemoPI2 — 1.312 µM for melittin — is the model of record and this one is
not served as a concentration. Over the 16 splits the net on measured rows is positive on
Spearman and R² and not significantly worse on fold error, as tabulated above.

### Also measured, and not shipped

A classifier at the field's fixed 100 µM threshold (HemoPI, Chaudhary 2016; HemoPI2, Rathore
2025 — both binarise there) using the 458 censored rows whose bound is ≥ 100 µM as unambiguous
negatives: held-out ROC-AUC **0.6866 ± 0.0370** with them against 0.6700 ± 0.0342 without,
a paired gain of +0.0165 [+0.0031, +0.0302], scored only on measured peptides
(`tools/measure_hemolysis_classifier.py`). The gain is real and the model is not competitive:
HemoPI2 reports 0.921 AUROC on the same binary question at the same threshold, and HemoPI2 is
already the model of record for this endpoint. A second, weaker answer to a question already
answered is not an improvement, so it is recorded here and not served.

Three further things the measurement says, which bear on how much weight the above can take:

- **74 catalogue peptides are censored on a different endpoint** — "50 % cell death" (56),
  LC50 (14), IC50 (7), LD50 (3), EC50 (3). The number looks like a haemolysis bound and is not
  one: these are different endpoints on different cells. They are excluded, and
  `tests/science/test_a_bound_never_becomes_a_value.py` holds that line. 513 + 74 = 587, which
  is where the "587 censored safe peptides" this change was first scoped around came from —
  that count mixed the endpoints, and only 513 of them are haemolysis bounds.
- **Where a peptide carries both a bound and a directly measured 50 % value, the two usually
  disagree**: 17 of 20 such peptides have a bound above every measured value for the same
  peptide, median 2.50×, worst 46.8× (a bound of >70 µM against a measured 1.5 µM). n = 20 is
  far too small to lean on, and the readings come from different studies and different red-cell
  sources, so this is a statement about pooling heterogeneous assays rather than about any one
  bound being wrong. It is the reason the bounds are used only as bounds.
- **No published antimicrobial-peptide haemolysis model does censored regression.** HemoPI,
  HemoPI2 and HAPPENN all binarise at 100 µM; AmpLyze keeps numeric HC50 only. The comparison
  above is against this repository's own discarding baseline, not against a published method.
