# Measurement, adaptation and decision

*Last measured 2026-10-15. Every number on this page is produced by a script named beside it,
on the catalogue whose payload digest is `87f9c8c4…`, and can be recomputed.*

A database says this peptide is good. A researcher in a different laboratory, with a
different strain, a different medium and a different inoculum, asks whether that still holds
— and if they can afford three more measurements, which three.

That is the question this package is about. It is not the question the shipped regressors
answer, and the gap between the two is the reason for all of it.

---

## 1. What is claimed, and what is not

Three claims, each with its own control, and none of them standing in for another.

| | claim | status |
|---|---|---|
| **H1** | Keeping the reading beats keeping one number per peptide, on an unseen study | **holds**; the censored channel pays in proportion to how much censoring there is — §6, §6.1 |
| **H2** | A few reference readings are worth more than one offset correction | **holds**, 30/30 studies |
| **H3** | From the same posterior, choosing the measurement for the decision wins | **does not hold** — §8 |

And a list of things that are **not** claimed anywhere in this work:

- **No distribution-free guarantee for a designed peptide.** A sequence a generator produced
  is not exchangeable with a catalogue of measured ones, and no amount of calibration data
  makes it so. Where conformal selection appears in this repository it is on a static panel
  with a stated sampling protocol, and it is a reproduction of
  [Jin & Candès (JMLR 2023)](https://jmlr.org/papers/v24/22-1176.html), not a new algorithm.
- **No new mathematics.** The expected reduction in a target contrast's variance is
  c-optimal design (Han 2007; Roy & Pradhan 2019 for the Bayesian interval-censored case).
  Censored information gain has direct precedents in C-BALD (ECML-PKDD 2025) and COBALT (UAI
  2026). A measurement set that differs from a decision set is the transductive setting of
  [Fiez et al. (NeurIPS 2019)](https://papers.neurips.cc/paper_files/paper/2019/hash/8ba6c657b03fc7c8dd4dff8e45defcd2-Abstract.html).
  What is here is the application of all of it to the channels an AMP catalogue records, and
  the controls that say whether it earns its place.
- **One external panel, and it is one study.** The APEXgo panel (§6.1) is 130 peptides
  measured by one group in one laboratory against 11 strains. Eleven strains is eleven
  prediction tasks and one study; counting them as eleven independent replications is the
  error its own notes name.
- **No latent-mean result from historical records.** A single recorded reading is not the
  mean of what that peptide does to that organism, and for a right-censored reading the true
  value is not identifiable at all. Every replay result is on a target declared in advance
  and identifiable from the record: log2 MIC truncated at the study's own top tested dose.
- **No claim about a species or a chemistry outside the training support.** The study model
  estimates a laboratory's departure along two molecular directions. It does not extrapolate
  to a target nobody has measured.

---

## 2. What the catalogue actually holds

`amp.measure.observations`, audited by `tools/measure_observation_coverage.py`.

The shipped regressors ask the catalogue for one number per peptide: the lowest MIC against
any organism, every censored reading discarded. That is 9,335 labels out of 101,823 readings.

The observation table keeps the reading — and the four channels are what a likelihood has to
handle, because they are what the catalogue records:

| channel | readings | what it establishes |
|---|---:|---|
| exact | 60,584 | the value is *v* |
| right-censored | 1,248 | no inhibition at the top dose: the value is above *v* |
| interval | 752 | a reported range, "0.4–0.7 µM" |
| left-censored | 33 | inhibition already at the lowest dose: below *v* |

62,617 MIC readings over 9,474 peptides, 3,349 organism|strain targets, 756 organisms — 6.7×
the rows the labels hold. The per-peptide minimum over the table's exact and interval rows
reproduces all 9,335 shipped labels, peptide for peptide and value for value, so the table is
a refinement and the method is measured against the same data as the models it replaces. A
science test holds that.

Three refusals, each one a thing the table will not do:

- **A reported MIC of 8 µM is stored as 8**, not as the (4, 8] a two-fold dilution series
  would imply. The catalogue does not record the protocol. `dilution_interval` is a declared
  ablation, never the default.
- **A study is a peptide's single literature citation or nothing.** 1,182 of 9,474 peptides
  qualify, in 332 groups, 59 of them with six or more peptides. A peptide citing three papers
  cannot have its readings divided among them, and guessing would manufacture the structure
  the study model exists to estimate.
- **The 12,068 "wet-lab status unclear" peptides are opt-in.** They are not junk and not one
  bad source, but 25 % of their readings are censored against 2 % of the measured half, and a
  censored channel estimated mostly from them is estimated from a reporting convention.

### The endpoint that was not isolated

The percent-haemolysis task trained on 211 cell-death readings over 180 peptides until
2026-10-15. The whole of it is §33 of [measurement_provenance.md](measurement_provenance.md);
the short version is that the vocabulary deciding which endpoint a reading measures existed
in two copies, so the third reader could be written without it.

---

## 3. A split that holds both axes

`amp.measure.splits`. Holding the sequence family apart leaves a held-out peptide whose paper
already trained the model. Holding the study apart leaves a held-out paper's peptides one
substitution from the training set. Neither alone supports a cross-study claim.

So the atomic unit is the connected component of the bipartite graph of similarity families
and studies. 3,965 families at an 80 % normalised-edit threshold over 9,474 peptides, 3,668
joint components, the largest holding 635 peptides — 6.7 %, which is what makes the partition
possible at all. The threshold is strict at its boundary, for a reason nobody chose and which
§6 measures: a pair scoring exactly 0.800 is not grouped.

| region | peptides | readings | studies | eligible to hold out |
|---|---:|---:|---:|---:|
| development | 4,737 | 32,152 | 168 | 30 |
| calibration | 1,421 | 8,263 | 52 | 9 |
| confirmation | 3,316 | 22,202 | 112 | 16 |

Frozen at 0.50/0.15/0.35 before any confirmation-region measurement, on the study counts and
nothing measured. The manifest carries the seed, the thresholds and a digest of each region's
readings, so re-splitting data that has been measured on reads as a different digest rather
than as a fresh blind test.

---

## 4. The model

With the base prediction µ(x) frozen, a study's departure from it is

$$Y = \mu(x) + u(x)^\top \beta + \varepsilon, \qquad \varepsilon \sim N(0, \sigma^2), \qquad \beta \sim N(0, V)$$

in log₂ µM, with β shared by every reading in the study — which is the point: one reference
measurement moves the predictions for all of them.

| | u(x) | what it says |
|---|---|---|
| r = 1 | [1] | the study is offset from the base prediction |
| r = 2 | [1, charge] | and tilted along one molecular direction |
| r = 3 | [1, charge, hydropathy] | and along a second, independent one |

r = 3 is the formal choice and not because more is better. With an intercept and one
direction, every ranking contrast u*ᵢ* − u*ⱼ* is a multiple of that direction, so a planning
rule built on contrast variance **cannot tell two decisions apart**. Measured, not asserted:
the contrast rank over the region's peptides is 0 at r = 1, 1 at r = 2 and 2 at r = 3, and six
different candidate pairs produce one ordering of candidate measurements at r = 2 against six
at r = 3 (`tools/measure_information_value.py`).

### The two levels, and that they add up

`amp.measure.adaptation.fit_prior`, on the calibration region:

| | | |
|---|---:|---|
| study offset sd | 1.393 | robust spread of per-study mean residuals, sampling variance removed |
| within-study σ | 1.918 | how far a reading sits from its own study's level |
| **combined** | **2.371** | |
| pooled predictive sd of the base model | 2.355 | what it has to equal |
| repeat-measurement noise | 1.058 | the same peptide, organism and record, measured twice |

The last row is the one that matters for honesty: 1.058 log₂ is a *measurement-noise*
estimate, and using it as the likelihood's σ makes every reading look more informative than it
is. The first version of this fit did exactly that and produced a slope prior wider than the
pooled spread of the whole endpoint. Model error inside a study is larger than assay
repeatability, and the decomposition says by how much.

---

## 5. What one more measurement is worth

`amp.measure.censored`. For a contrast *c* and a candidate measurement *a*, under the
Gaussian single-step case:

$$G(a; c) = \frac{(c^\top V u_a)^2}{u_a^\top V u_a + \sigma_a^2}\,\eta(z_a), \qquad
\eta(z) = \Phi(z) - z\varphi(z) + \frac{\varphi(z)^2}{1 - \Phi(z)}$$

η is what the detection bound leaves of the measurement. **η(0) = ½ + 1/π = 0.81831**: when
half the results come back as "above the bound", 82 % of the information is still there,
because "above the bound" is itself informative. The intuitive answer — half the results are
censored, so half the information is gone — understates it by 64 %.

Checked against something other than itself, by `tools/measure_information_value.py`:

- η against Simpson quadrature that integrates *t*²φ(*t*) numerically instead of using the
  identity the closed form rests on: worst absolute difference **4.2 × 10⁻¹⁵** over
  z ∈ {−5, −3, −1, 0, 1, 3, 5}.
- the closed form against integration over a normalised discrete mixture, 32 cases: exact to
  5 × 10⁻¹⁴ with no bound, 4.9 × 10⁻⁴ under heavy censoring, which is the quadrature's own
  error and is reported rather than smoothed.
- two measurements' values **do not add**: summing overstates by 53 % when the second repeats
  the first and understates by 43 % when it completes it. A batch rule cannot sum them.

After a censored reading the posterior is not Gaussian, and the closed form is then an
approximation. Over 270 adapted studies its contrast variance runs between **0.52 and 1.64**
times the integrated one. That range is what the closed form rests on; `GridPosterior`
integrates instead, and both are carried so the gap stays visible.

---

## 6. H1 — keeping the reading

`tools/measure_observation_model.py`. Five treatments, same estimator, same feature
*construction*, same split, same separate calibration region, leave-one-study-out over 30
development-region studies, paired.

**Not the same features, and this section said they were.** A carries the 34 sequence columns
alone, because a per-peptide minimum has no organism to describe. B, C, D and E additionally
carry the seven `TargetEncoding` columns — and those are not a one-hot of the organism (3,349
targets are too many for that) but a target-*difficulty* encoding whose strongest column is
that organism's own mean log2 MIC over the fold's training rows. So the encoding carries label
information about the condition, which is why it dominates the contrast, and D − A is a
contrast of aggregation and conditioning together. The per-reading and censored halves are
read from B − E and D − B, not from it. See "What D − A is a contrast of" below.

| treatment | log score | MAE log₂ | ρ | within one dilution |
|---|---:|---:|---:|---:|
| A — minimum per peptide | −2.2222 | 1.858 | 0.347 | 0.280 |
| B — per reading, censored dropped | −2.1608 | 1.728 | 0.447 | 0.312 |
| C — per reading, censored as values | −2.1634 | 1.723 | 0.442 | 0.321 |
| D — per reading, censored as bounds | **−2.1548** | **1.707** | **0.463** | 0.318 |

Paired over studies, bootstrap 95 % CI:

| contrast | log score | MAE log₂ | ρ |
|---|---|---|---|
| B − A | **+0.0613** [+0.0356, +0.0883] 25/30 | **−0.1302** [−0.2057, −0.0559] | **+0.0992** [+0.0005, +0.1944] |
| D − A | **+0.0674** [+0.0461, +0.0909] 28/30 | **−0.1510** [−0.2201, −0.0858] | **+0.1157** [+0.0171, +0.2135] |
| D − B | +0.0060 [−0.0045, +0.0173] 20/30 | −0.0208 [−0.0489, +0.0071] | +0.0166 [−0.0137, +0.0487] |
| C − B | −0.0026 [−0.0142, +0.0089] | −0.0053 [−0.0348, +0.0259] | −0.0044 [−0.0361, +0.0290] |

**The first half of H1 holds.** Keeping the reading beats keeping one number per peptide on
every metric at once — a thing no lever in this repository's earlier upgrade study managed —
and in 28 of 30 held-out studies on the proper score.

**The second half does not, on this tier, and is not claimed.** Treating a censored reading as
a bound is numerically best of the four on every metric, and no interval against B excludes
zero. The reason is in the data rather than in the method: only 2 % of the wet-lab tier's
readings are censored, and only 5 of the 30 held-out studies carry a right-censored reading at
all. A channel that 2 % of the rows exercise cannot be shown to matter by 30 studies.

## 6.1 The censored channel, on a panel that is 60 % censored

Our catalogue could not answer the second half of H1 because 2 % of its readings are
censored. `tools/measure_external_panel.py` asks it where there are bounds to carry.

**The panel.** APEXgo — Torres, Zeng, Wan, Maus, Gardner & de la Fuente-Nunez, *Nature
Machine Intelligence* **8**, 841–856 (2026),
[doi:10.1038/s42256-026-01237-5](https://doi.org/10.1038/s42256-026-01237-5), Open Access
CC BY 4.0. 130 peptides against 11 clinically relevant strains, 1,430 readings, **854 of them
">64 µM" (59.7 %)**. The MIC matrix is the paper's Supplementary Data 1; the sequences are its
Supplementary Tables 1 and 2, so the name-to-sequence join is the paper's own and nothing is
inferred. `tools/scripts/import_apexgo_panel.py` rebuilds it and refuses to write if a single
name fails to resolve; the committed file carries both source files' SHA-256.

**It is external.** Zero of its 130 peptides have a neighbour at 80 % identity anywhere in
our 9,474-peptide training and calibration data. Checked, not assumed — the templates are
natural sequences from extinct proteomes, which is exactly the sort of thing a curated AMP
catalogue holds.

Four treatments trained on our development region, scored on all 1,430 readings:

| treatment | log score | on censored rows | on exact rows | ρ |
|---|---:|---:|---:|---:|
| A — minimum per peptide | **−2.3970** | −2.5038 | **−2.2386** | 0.221 |
| B — per reading, censored dropped | −2.4240 | −2.5374 | −2.2558 | 0.306 |
| C — per reading, censored as values | −2.4090 | −2.5187 | −2.2464 | 0.324 |
| D — per reading, censored as bounds | −2.4043 | −2.5039 | −2.2565 | **0.333** |

Paired over the 130 peptides, nothing excludes zero: D − B is +0.0197 [−0.0050, +0.0456],
better in 77 of 130. The overall comparison is inconclusive. The per-strain breakdown below examines heterogeneity without replacing that primary comparison.

### The dose–response the average hides

![Eleven strains of the APEXgo panel: the share of readings that are ">64 µM" against how
much better the treatment that keeps the bound scores than the two that do not. Both fitted
slopes are positive and exclude zero](images/what-a-bound-is-worth.png)

The eleven strains span **18 % to 98 %** censoring, and which treatment leads moves with it:
minimum aggregation leads every strain below 25 % censored, and the bounds treatment leads
every strain above 90 %. Regressing the per-strain advantage on the strain's censoring rate:

| | slope per unit censoring | 95 % CI | Pearson r | at 20 % | at 95 % |
|---|---:|---|---:|---:|---:|
| bounds − dropped | **+0.0512** | [+0.0288, +0.0682] | +0.652 | −0.0007 | **+0.0377** |
| bounds − minimum | **+0.2725** | [+0.0969, +0.4166] | +0.581 | −0.1156 | **+0.0888** |

Both slope intervals exclude zero in this exploratory strain-level analysis. Higher censoring
fractions are associated with larger D−B differences in this one panel. This is not a
controlled manipulation of censoring: strain biology, label distribution and other
factors vary together, and the analysis does not establish a causal mechanism or overturn
the overall D−B interval. Extrapolating its fitted line to the internal catalogue is not
a power calculation. Low internal censoring may limit information about this component,
but it does not make a benefit impossible to detect in principle.


**One failure all four share.** Bound satisfaction is **0.000** on every strain and every
treatment: not one of them ever predicts above a bound, including the one trained on those
bounds. The models place every peptide below the dose at which the assay found it inactive.
On an external panel where 60 % of the truth is "inactive up to 64 µM", that is the thing to
fix next, and it is not fixed by any treatment measured here.

### The declared sensitivity analysis, and what it says

The wider tier — the catalogue's "wet-lab status unclear" peptides included — carries 10.8 %
censored readings against 2 %, and it was pre-declared in `amp.measure.observations` as a
choice with its own measurement.

> **WITHDRAWN, pending a protected re-run.** Changing the tier changes the observation list
> `three_way` partitions, so this analysis drew a different partition from the frozen one and
> re-assigned sealed peptides into the regions it trained and scored on: **13,388 of the
> sealed region's 22,202 observations, 60.3 %** — the largest of the five exposures in §9 and
> the oldest. The table below is kept visible because the run happened; nothing may be
> concluded from it. `resplit_within` now confines a tier change to the frozen development
> pool, and the re-run is queued.

Over its 40 largest held-out studies:

| contrast | log score | MAE log₂ | ρ |
|---|---|---|---|
| B − A | +0.0143 [−0.0151, +0.0423] 26/40 | **−0.0445** [−0.0822, −0.0076] | +0.0591 [−0.0215, +0.1375] |
| D − A | +0.0196 [−0.0184, +0.0507] 29/40 | −0.0073 [−0.0543, +0.0442] | +0.0261 [−0.0478, +0.0971] |
| D − B | +0.0053 [−0.0210, +0.0325] 17/40 | +0.0130 [−0.0170, +0.0420] | −0.0329 [−0.0703, +0.0012] |

Two things fall out of it, and neither is the convenient one.

**Five times the censored readings did not make the censored channel pay.** D − B is still
indistinguishable from zero on every metric, and on rank correlation it is now numerically
negative. The hypothesis that 2 % was simply too few is not supported at 10.8 %.

**And the per-reading gain is weaker here, not stronger.** On the strict tier B − A excludes
zero on the log score, the MAE and ρ; here only the MAE does. The wider tier is three times
the data and a weaker result, which is what a tier of records whose provenance the source
would not state should look like — and is the reason it is not the default.

One number in that table deserves its own line: **bound satisfaction is 0.000 for all four
treatments**. Not one of them ever predicts above a right-censored bound — the models place
every peptide below the dose at which the assay found it inactive. That is a real failure
mode, it is the same for the treatment that trains on those bounds, and it says that at this
censoring rate the bound channel changes what the model is *fitted on* without changing what
it *predicts*.

### What D − A is a contrast of, which is two things and not one

A reviewer asked what the headline contrast actually changes, and the answer is: more than
its sentence says. Treatment A aggregates to one minimum per **peptide**. That destroys the
organism dimension — the row is not about any one organism — so A is fitted on sequence
features alone, and it could not carry organism features and still be A. B, C and D are per
reading and each row carries the target encoding for the organism it was measured against.

So "keeping the reading beats keeping one number per peptide" was measured against a baseline
that is also **blind to which organism it is predicting for**, and the gain could be the
conditioning rather than the aggregation. Nothing in §6 separates them.

Treatment **E** closes that, and is new: one minimum per (peptide, organism) **pair**, with
the organism features kept, censored readings dropped as in A and B. Same peptides as A, same
features as B, aggregation in between. That makes the contrast decomposable:

| contrast | what actually differs across it |
|---|---|
| E − A | **four things at once** — see below. Not a feature ablation |
| B − E | keeping each reading against aggregating a pair, with the features and the conditioning held fixed |
| D − B | keeping the censored readings as bounds, on the same rows |

**E − A is not "what the conditioning is worth", and an earlier version of this section said
it was.** Going from A to E changes four things together, and the features are the smallest
of them:

* the **sample unit** — 9,283 rows, one per peptide, against 38,715, one per
  peptide–organism pair, a factor of 4.17;
* the **target value** — A's label is the minimum over *every* organism a peptide was
  measured against, up to 22 of them, while E's is the minimum within one pair. Those are
  different quantities, and on this table they are **a full doubling apart**: mean label
  +2.358 log₂ for A against +3.306 for E;
* the **weighting** — 7,721 of 9,283 peptides carry more than one organism, so a
  heavily-measured peptide contributes up to 22 rows to E's fit and exactly one to A's;
* the **features** — the seven `TargetEncoding` columns.

So E − A measures the whole move from *one organism-blind number per peptide* to *one
organism-aware number per peptide–organism pair*. That is a real and useful thing to measure
— it is the choice a pipeline actually makes — but most of what changes is **which quantity
is being predicted**, not which features describe it.

**The experiment that would isolate the features alone** is a fifth treatment, E₀: E's rows
and E's labels with the organism columns removed. Then E − E₀ is the features, holding unit,
label and weighting fixed, and E₀ − A is the unit-and-label change. It has not been run, and
until it is, no share of the gain can be assigned to the conditioning.

**Measured on the frozen partition, 30 held-out studies, leave-one-study-out:**

| contrast | log score | MAE log₂ | ρ |
|---|---|---|---|
| **E − A** — conditioning | **+0.0496** [+0.0298, +0.0716] 26/30 | **−0.0979** [−0.1545, −0.0416] | **+0.1075** [+0.0074, +0.2025] |
| **B − E** — per reading, censored dropped | +0.0117 [−0.0065, +0.0315] 16/30 | −0.0322 [−0.0869, +0.0167] | −0.0083 [−0.0455, +0.0310] |
| **D − E** — per reading, censored as bounds | **+0.0177** [+0.0023, +0.0353] 18/30 | **−0.0530** [−0.1056, −0.0102] | +0.0082 [−0.0281, +0.0474] |
| D − A — all of it together | +0.0674 [+0.0461, +0.0909] 28/30 | −0.1510 [−0.2201, −0.0858] | +0.1157 [+0.0171, +0.2135] |

**Every contrast above survives resampling the components instead of the studies**, which
is the correlation the per-fold manifests exposed. 30 folds use only **17 distinct training
sets**: 14 of the 30 studies live in one family–study component, so excluding any of them
excludes all of them and those 14 scores come from one model, sharing all of its estimation
noise. A bootstrap over studies treats them as 14 independent pieces of evidence.
`splits.blocked_bootstrap` resamples the 17 components instead:

| contrast | over studies | over components |
|---|---|---|
| E − A | +0.0298, +0.0716 | +0.0329, +0.0756 |
| B − A | +0.0356, +0.0883 | +0.0455, +0.0862 |
| D − A | +0.0461, +0.0909 | +0.0491, +0.0890 |
| **D − E** | +0.0023, +0.0353 | **+0.0008, +0.0290** |
| B − E | −0.0065, +0.0315 | −0.0041, +0.0304 |
| D − B | −0.0045, +0.0173 | −0.0069, +0.0128 |

Not a uniform widening, and it would be wrong to expect one: with one block of 14 and
sixteen of 1, resampling blocks changes *which* studies appear far more than it changes the
mean inside the big block, so some intervals tighten. What matters is that **no contrast
changes which side of zero it is on**. The marginal one gets more marginal: D − E clears zero
by **+0.0008**, which is as thin as an interval can be while still being on one side of it,
and no weight should rest on it.

**The per-pair, organism-aware reorganisation is most of the gain, and it is the solid part.**
E − A excludes zero on the proper score, on the mean absolute error and on rank correlation,
and +0.0496 of D − A's +0.0674 is about three quarters of it. What that three quarters is
*attributable to* is the four-way change above and not the conditioning alone — an earlier
version of this sentence said "the conditioning", which was an attribution the measurement
does not support. The baseline this project had been comparing against was aggregating over
organisms *and* blind to which organism it was predicting for, and neither was written down.

**What the per-reading rows add on top is small and sits on the edge.** B − E reaches nothing
on any of the three. D − E reaches the log score (+0.0177, lower bound +0.0023) and the MAE
(−0.0530, upper bound −0.0102), both barely, and not rank correlation.

**And that does not establish D over B, for the reason this document already got wrong once.**
D − E excludes zero while B − E does not, which is a comparison of two significance verdicts
and not a test of the difference — the same [Gelman and Stern](https://doi.org/10.1198/000313006X152649)
error made earlier in this section about the partition re-draws. The direct contrast is
D − B = +0.0060 [−0.0045, +0.0173], which crosses zero. So the three per-reading contrasts are
all small, with one of them just clearing the line, and nothing here separates the censored
treatments from each other.

What is fair to say, then: **organise the data per peptide–organism pair rather than per
peptide** — that is where the gain is, it is not marginal, and it is a statement about how
the rows and labels are built rather than about the encoding alone. Keeping each individual reading may add a little more when
the censored ones are kept as bounds; on the catalogue's 3.5 % censoring rate that contrast is
the first in this project to clear zero at all, which is worth noting precisely because §6.1
had to go to a 59.7 %-censored external panel to show the bound channel paying. It is one
marginal interval and should be read as one.

### The exclusion's own boundary, and whether the gain rests on it

Every split here holds sequence families apart at 80 % normalised edit similarity, and that
rule turned out to have a boundary nobody had chosen. RapidFuzz applies a similarity cutoff
by converting the ratio to an integer edit-distance bound, and `(1 - 0.8) * 25` is
4.999999999999999 in binary arithmetic — so two 25-mers five substitutions apart, normalised
similarity exactly **0.800**, score zero against the cutoff and land in different families.
The threshold is strict where it reads as inclusive.

Reading it inclusively is the same rule as a cutoff of 0.7999: the longest peptide in the
table is 80 residues, so the closest a real pair can come to 0.80 from below is 1/80, and
nothing lives in between. Under that rule the catalogue's 9,474 MIC peptides form **3,758
families instead of 3,965** — 207 fewer, every one of them a merge, so the exclusion gets
*stricter* and the training set loses peptides it had been allowed to keep.

That is the kind of detail that could quietly be carrying a result, so it was measured rather
than argued about. The first attempt at that measurement was invalid, and the table below is
marked accordingly.

> **The first attempt was invalid and has been re-run.** `--similarity-threshold 0.7999`
> re-partitions the whole table, and until 2026-10-15 nothing stopped a peptide the frozen
> draw had SEALED from being re-assigned to development and trained on: that run put
> **12,544 of the sealed region's 22,202 observations (56.5 %)** into a region it trained,
> calibrated and scored on. The protected re-run, confined to the frozen development pool,
> gives D − A **+0.0541** [+0.0060, +0.1063] in 19 of 26 studies and B − A **+0.0629**
> [+0.0184, +0.1120] — both excluding zero, and both sitting among the three protected
> threshold-0.80 re-draws (+0.0484 to +0.0651). So there is still no sign that the boundary
> carries the result.
>
> **The clean control has now been run** — same protected pool, same frozen seed, 26 studies,
> the threshold the only thing differing:
>
> | contrast | threshold 0.80 (3,965 families) | threshold 0.7999 (3,758 families) |
> |---|---|---|
> | E − A | +0.0516 [+0.0148, +0.0867] 20/26 | +0.0573 [+0.0170, +0.1013] 19/26 |
> | B − A | +0.0493 [+0.0016, +0.0957] 18/26 | +0.0629 [+0.0184, +0.1120] 19/26 |
> | D − A | +0.0612 [+0.0166, +0.1055] 20/26 | +0.0541 [+0.0060, +0.1063] 19/26 |
> | B − E | −0.0022 [−0.0240, +0.0223] | +0.0056 [−0.0163, +0.0237] |
> | D − B | +0.0119 [−0.0048, +0.0282] | −0.0088 [−0.0319, +0.0137] |
>
> Every value sits comfortably inside the other column's interval, and no contrast changes
> which side of zero it is on. **The exclusion boundary does not carry any of these results**,
> and that is now established by a control that moves one thing rather than two. The table
> below is the original unprotected pair and stays marked as such.
>
> One thing the control does show, and it is about §6's decomposition rather than the
> boundary: **D − E is +0.0097 [−0.0105, +0.0284] here and does not clear zero**, where on the
> frozen partition's full development region it was +0.0177 [+0.0023, +0.0353] and did. Same
> threshold, smaller pool. That is what "marginal" means in practice, and it is the reason
> §6 reports that contrast as one interval just over a line rather than as a finding.

| contrast | shipped boundary (3,965 families, 30 studies) | inclusive boundary (3,758 families, 31 studies) |
|---|---|---|
| D − A, log score | +0.0674 [+0.0461, +0.0909] 28/30 | **+0.0626** [+0.0311, +0.0993] 25/31 |
| D − A, MAE log₂ | −0.1510 [−0.2201, −0.0858] | −0.1188 [−0.2036, −0.0477] |
| D − A, ρ | +0.1157 [+0.0171, +0.2135] | **+0.1811** [+0.1073, +0.2567] |
| B − A, log score | +0.0613 [+0.0356, +0.0883] 25/30 | +0.0680 [+0.0346, +0.1070] 25/31 |
| D − B, log score | +0.0060 [−0.0045, +0.0173] | −0.0054 [−0.0146, +0.0035] |

**What that table was going to say** — that H1 does not rest on the boundary — turns out to be
true, but it is established by the control above and not by these rows, whose comparison arm
had the sealed region in its training set.

What the correction *would* move is every digest: a different family assignment is a
different partition, so adopting it means re-measuring this document rather than re-wording
it. Until that is done deliberately, the strict boundary is the shipped rule, a test pins it
so it cannot move by accident, and `docs/claims_and_limits.md` carries it as a limitation of
the exclusion with the numbers above attached.

### The partition was one draw, and here are three more

Everything above is paired over held-out studies, which is the right control for
study-to-study noise and says nothing whatever about the other source of variation: the
partition is a single shuffle of the family–study components under one seed, and the
components could have fallen differently. This repository has been caught by exactly that
before — a "negative in 12 of 12 seeds" that turned out to be twelve forest seeds on one
partition. The similarity search is now fast enough to re-split for real, so
`--partition-seed` re-runs the whole measurement on a different draw. Three of them were run,
and all three were invalid for a reason that took an external reviewer to catch.

> **The first three re-draws were invalid and have been re-run.** `--partition-seed` refused
> to run on the confirmation region, which stops a second unblinding of that region *by name*
> and stops nothing else: `three_way` with a new seed re-partitions the whole table, so
> peptides the frozen draw had sealed were re-assigned to development and then trained on —
> **11,640 (52.4 %) at seed 11, 10,095 (45.5 %) at seed 22, 10,948 (49.3 %) at seed 33**, of
> the sealed region's 22,202 observations, measured by `tools/audit_sealed_membership.py`.
> The seal was enforced on a region's name, not on its membership.
>
> `amp.measure.splits.resplit_within` now confines a re-draw to the frozen DEVELOPMENT pool —
> 32,152 observations over 4,737 peptides, the 3,316 sealed peptides removed before the draw
> and an assertion that none survived — and a changed threshold or tier counts as a re-draw
> too. The table below is the **protected** re-run. Its absolute sizes are not comparable to
> the frozen run's: the calibration slice now comes out of the same pool, so each draw trains
> on about 24,900 rows against the frozen run's 31,023 and holds out 24 to 26 studies against
> 30. The contaminated figures are recorded in the paragraph after it, because what they
> wrongly showed is itself worth knowing.

| partition | studies | D − A, log score | B − A, log score |
|---|---:|---|---|
| frozen (20261015) | 30 | **+0.0674** [+0.0461, +0.0909] 28/30 | +0.0613 [+0.0356, +0.0883] 25/30 |
| protected seed 11 | 25 | +0.0506 [+0.0005, +0.1032] 19/25 | +0.0651 [+0.0202, +0.1128] 20/25 |
| protected seed 22 | 24 | +0.0521 [+0.0167, +0.0864] 16/24 | +0.0495 [+0.0112, +0.0877] 15/24 |
| protected seed 33 | 25 | +0.0484 [+0.0134, +0.0833] 19/25 | +0.0429 [+0.0043, +0.0792] 19/25 |
| protected, threshold 0.7999 | 26 | +0.0541 [+0.0060, +0.1063] 19/26 | +0.0629 [+0.0184, +0.1120] 19/26 |

Four things, and two of them correct what this section said an hour earlier.

**The gain against the per-peptide minimum holds on every draw.** D − A excludes zero on all
four protected re-draws, +0.0484 to +0.0541, and so does B − A, +0.0429 to +0.0651.

**The claim that the frozen interval "does not cover the others" does not survive the
protection, and it was mine.** The contaminated draws gave D − A as +0.0425, +0.0424 and
+0.0426, all below the frozen interval's lower bound of +0.0461, and this section concluded
that the published interval was narrower than the quantity's real uncertainty. The protected
draws give +0.0506, +0.0521, +0.0484 and +0.0541 — **every one inside [+0.0461, +0.0909]**.
The frozen partition is still the highest point estimate of the five, so calling it the most
favourable draw stands; saying its interval fails to cover the re-draws does not. What
remains true for a reason that needs no measurement: the bootstrap resamples studies and
never re-draws the split, so it is a within-partition interval by construction and should not
be read as the whole uncertainty of the quantity. How much wider is still unmeasured.

**"D is robust, B is fragile" was an artefact of the leak.** Contaminated, B − A excluded zero
on two draws of four and D − A on four of four, which is what produced that reading. Protected,
**both exclude zero on four of four**. The distinction disappeared when the sealed rows left
the training set, which is the clearest single demonstration on this page of what the leak was
doing to conclusions.

**Nothing shows that D beats B, and that part was right.** The error in the earlier version
was independent of the contamination and is worth keeping: "significant in four of four"
against "significant in two of four" compares two significance verdicts and does not test the
difference, which is what [Gelman and Stern](https://doi.org/10.1198/000313006X152649) named.
The direct contrast settles it, and it crosses zero on every partition, contaminated or not:

| partition | D − B, log score |
|---|---|
| frozen (20261015) | +0.0060 [−0.0045, +0.0173] 20/30 |
| protected seed 11 | −0.0145 [−0.0400, +0.0066] 11/25 |
| protected seed 22 | +0.0026 [−0.0115, +0.0180] 12/24 |
| protected seed 33 | +0.0055 [−0.0098, +0.0205] 12/25 |
| protected, threshold 0.7999 | −0.0088 [−0.0319, +0.0137] 9/26 |

So: **keeping the censored lower bounds has not been shown to beat discarding the censored
rows**, now on five partitions rather than one, with the sign changing between them. The
second half of H1 stays unclaimed, and §6.1 remains the only place the bound channel has ever
paid — on a panel that is 59.7 % censored rather than 2 %.

**What the contaminated draws wrongly showed, kept because it is instructive.** They put
D − A at +0.0425/+0.0424/+0.0426 — strikingly stable, below the frozen lower bound — and ρ
rising from +0.116 to +0.165, +0.183 and +0.239, nine of nine cells excluding zero. Training
on held-out material raises a held-out ordering score, which is exactly the shape of that ρ
result, and the suspicious stability of three point estimates agreeing to four decimal places
should have been read as a symptom rather than as a strength. It was written up as "almost
suspiciously stable" and the suspicion was not followed.

What this does not change: the 2 % censoring rate stays the explanation for the second half
of H1 being unclaimable, since that argument is about the frozen partition and the external
panel in §6.1, neither of which is affected.

And the sentence that used to close this section — "the confirmation region was not
re-split, because the tool refuses `--partition-seed` there" — was the whole mistake in one
line. The *region* was not evaluated. Its *members* were re-split and trained on, about half
of them, three times. A guard on a region's name is not a guard on its membership, and the
audit that would have caught it is a thirty-line script that did not exist until after the
runs.

---

## 7. H2 — a few readings from an unfamiliar laboratory

> **Re-measured on 2026-10-15 after review found two defects, and the headline did not
> survive. The claim that replaced it is narrower and better grounded.**
>
> The defects. (1) The base model, target encoding and study basis were fitted once on the
> whole development region while the held-out study's query readings were drawn from that same
> region, so every query label had already trained the model it was scored against; the prior
> was never affected, being fitted on the calibration region. (2) The three arms were not
> computing the same probability — the two controls asked whether the NEXT READING falls below
> the threshold, while the Bayesian arm summed posterior weight over LATENT MEANS below it,
> through a 10-node Gauss–Hermite grid that admits exactly one probability (0.5) inside the
> [0.2, 0.8] undetermined band. Both are fixed: per-fold refitting with the evaluated study's
> whole family–study component excluded, and one predictive probability for all three arms.
>
> **What the old run claimed, and what the fixed run says.** The old figures were an
> undetermined share falling 0.585 → 0.144 and a probability error falling 41 %, both in 30 of
> 30 studies, and both are gone. Under one event for every arm the undetermined share is
> **0.945** with no adaptation and **0.70–0.75** at five readings: against an 8 µM threshold,
> with a single-reading predictive sd of about 1.9 log₂, most candidates cannot be called at
> all. That is the honest level, and the old 0.144 was an artefact of reading a ten-node grid
> for a quantity it could not resolve.
>
> **What it costs the product, measured rather than asserted.** A wider predictive
> distribution also moves less when readings arrive, so the same five reference readings shift
> a threshold decision by less than they appeared to. On the first held-out study of the
> development region, PMID:12005420, over all fifteen of its targets, the largest movement in
> any candidate's probability under five readings:
>
> | target | latent mean | next reading |
> | --- | ---: | ---: |
> | Bacillus subtilis\|KCTC 1918 | 0.0276 | **0.0064** |
> | Bacillus subtilis | 0.0272 | 0.0113 |
> | Bacillus megaterium\|KCTC 1096 | 0.0409 | 0.0125 |
> | Staphylococcus aureus | 0.0665 | 0.0643 |
> | Escherichia coli | 0.2594 | 0.0894 |
>
> A factor of three to four on this study, and on its least responsive target five readings now
> move a decision by under one percentage point. This is not a new weakness — it is the
> previous figure being read off a distribution that omitted the within-study noise — but it is
> the size of the thing a researcher is being promised, so it is stated. The ranking half is
> untouched and exactly so: the shift is one shared scalar, bitwise identical across
> candidates, which `tests/science/test_a_reference_measurement_cannot_change_a_ranking.py`
> now asserts on every target of this study rather than on one.
>
> **What survives, measured over the same 30 studies with the fold isolated:**
>
> | contrast, k = 5 | log score | probability error | undetermined share |
> |---|---|---|---|
> | Bayesian r=1 − no adaptation | **+0.1388** [+0.0636, +0.2152] 25/30 | **−0.0558** [−0.0859, −0.0272] | **−0.1933** [−0.2925, −0.0979] |
> | Bayesian r=1 − plug-in offset | **+0.0386** [+0.0064, +0.0706] 23/30 | +0.0004 [−0.0114, +0.0116] | +0.0499 [−0.0087, +0.1133] |
> | Bayesian r=1 − plug-in, at k = 1 | **+0.1276** [+0.0374, +0.2221] 22/30 | +0.0210 [−0.0087, +0.0507] | — |
>
> **And every one of those verdicts survives resampling the components rather than the
> studies**, which is the correlation the per-fold manifests exposed — 30 folds, 17 distinct
> training sets, 14 studies sharing one family–study component and therefore one model:
>
> | contrast | over studies | over components |
> |---|---|---|
> | log score, k = 1, vs plug-in | +0.0374, +0.2221 | +0.0211, +0.2007 |
> | log score, k = 5, vs plug-in | +0.0064, +0.0706 | +0.0131, +0.0605 |
> | log score, k = 5, vs no adaptation | +0.0636, +0.2152 | +0.0627, +0.2323 |
> | probability error, k = 5, vs plug-in | −0.0114, +0.0116 | −0.0086, +0.0070 |
> | undetermined share, k = 5, vs plug-in | −0.0087, +0.1133 | −0.0527, +0.1047 |
>
> Nothing changes side of zero: the proper-score advantage holds and the other two stay
> indistinguishable.
>
> One row that deserves saying out loud because it is against the adaptation. At **one**
> reading the Bayesian arm leaves MORE candidates undetermined than the plug-in does —
> +0.2647 [+0.1663, +0.3582], 24 of 30, and it survives the blocking at [+0.1315, +0.3211].
> That is the right behaviour and it still costs something: a plug-in shifts the mean and
> makes a confident call, while the Bayesian arm with one reading knows it does not know. If
> what a researcher wants from one reading is a decision, the plug-in gives them more of them;
> what it does not give them is a better proper score.
>
> So: **a few of your own readings do beat one offset correction, on the proper score, and
> nowhere else.** The advantage over the plug-in excludes zero on the log score at one reading
> and at five, and excludes zero on neither the probability error nor the share of candidates
> the model can call. The old claim rested on exactly those last two.
>
> One more old sentence weakens. "The plug-in is measurably worse than doing nothing at one
> reading" was significant before; isolated it is −0.0400 [−0.1748, +0.0902] on the log score,
> which crosses zero. It is still numerically worse, and still worse for the reason the next
> paragraphs give, but it is no longer a measured result.
>
> The table below is the OLD, invalid run. It is kept so the comparison above can be checked
> and so a withdrawn number cannot quietly return.

> **Everything from here to the end of this subsection is the WITHDRAWN run.** The label was
> a blockquote and the table was not, so a reader skimming for a table found an invalid one
> with no mark on it, ending in a bold verdict. Every figure below is superseded by the
> re-measured block above.

`tools/measure_study_adaptation.py`, 30 held-out development-region studies, support drawn
from the study's **other** organisms, query on its most-measured target, one query set for
every support size, three seeds.

| variant | k | log score | probability error | undetermined | ranking loss |
|---|---:|---:|---:|---:|---:|
| no adaptation | 0 | −1.860 | 0.270 | 0.585 | 0.255 |
| plug-in offset | 1 | −1.934 | 0.285 | 0.551 | 0.255 |
| plug-in offset | 5 | −1.866 | 0.278 | 0.594 | 0.255 |
| Bayesian r = 1 | 1 | −1.812 | 0.186 | 0.247 | 0.255 |
| Bayesian r = 1 | 5 | **−1.745** | **0.158** | **0.144** | 0.255 |
| Bayesian r = 2 | 5 | −1.775 | 0.158 | 0.221 | 0.302 |
| Bayesian r = 3 | 5 | −1.801 | 0.177 | 0.288 | 0.312 |

Paired over studies, bootstrap 95 % CI:

| contrast | log score | probability error | undetermined |
|---|---|---|---|
| r = 1, k = 5 − no adaptation | **+0.1154** [+0.0953, +0.1379] 30/30 | **−0.1119** [−0.1402, −0.0803] | **−0.4408** [−0.5284, −0.3562] 30/30 |
| r = 1, k = 5 − plug-in offset | **+0.1210** [+0.1130, +0.1283] 30/30 | **−0.1192** [−0.1469, −0.0899] | **−0.4494** [−0.5403, −0.3614] 30/30 |
| plug-in offset, k = 5 − no adaptation | −0.0056 [−0.0292, +0.0211] | +0.0074 [−0.0132, +0.0261] | +0.0086 [−0.0484, +0.0622] |

**What this withdrawn run concluded** — kept verbatim so the retraction can be checked, and
true of nothing: "H2 holds. Five reference readings cut the probability error on an
absolute-threshold decision by 41 % and the share of candidates the model cannot call from
59 % to 14 %, in 30 of 30 studies. The simple offset correction does not: at k = 1 it is
measurably worse than doing nothing — log score −0.0740 [−0.1373, −0.0240], mean absolute
error +0.26 log₂."

Of that, the only part the fixed run reproduces is the mechanism, not any number: one
reading's residual is mostly noise and a plug-in has no way to say so. The plug-in being
worse than doing nothing at one reading is **no longer a measured result** (−0.0400
[−0.1748, +0.0902]), and the 41 % and the 59 % → 14 % are artefacts of the two defects.

### Every fold leaves evidence that it was isolated

The per-fold refit in §7 and §8 asserts that no peptide of the evaluated study survives in
its training rows, and an assertion holds while the run is happening and proves nothing
afterwards. That is exactly how the sealed region was lost: the guard was a check, not a
record, so the exposure could only be sized after the fact.

So all three measurement tools now take `--manifest` and write one record per fold: row
counts, a sha256 over each row set's observation ids, and the **component intersection between
the fold's training rows and the study it was scored against**, which has to be zero.
`splits.check_fold_records` refuses to let a run print a table if any fold fails that, and the
digests mean two runs claiming the same isolation either produce the same evidence or did not
do the same thing. The digests are over identities, so a manifest leaks nothing about values.

A reader who wants to check §7 or §8 rather than trust it can run the tool with `--manifest`
and compare.

### What the replayed truth does and does not pin down

The target quantity of a replay is min(MIC, C) with C the highest dose that study actually
tested on its decision target — declared in advance, and chosen over the latent mean because
a historical record can identify it. "Can" is doing work in that sentence, and a reviewer was
right to push on it.

min(MIC, C) is **exactly** identified when a right-censored reading's own bound is the
ceiling: "> 64 µM, truncated at 64" is 64, with nothing invented, and that is the common case
— all 854 censored readings of the APEXgo panel in §6.1 are of it. When the bound lies
**below** the ceiling, all the record establishes is that the value lies in (bound, C], and
`truncated_truth` takes the upper end. That is the pessimistic choice for any policy that
recommends such a candidate, and it is still a choice.

`oracle.truncated_bounds` returns the identified interval and `oracle.unidentified_pairs`
returns the pairs with a width, so the size of that choice is reported rather than assumed:
on the development region's 30 decision targets it is **5 of 246 pairs (2.0 %), in 4 of 30
studies, the widest interval one doubling.** Both measurement tools now print this line above
their tables, and `ReplayResult` carries it per replay.

**The loss is now reported as an interval as well as a point.** `oracle.loss_bounds`
brackets T(c) − min_j T(j) given only the identified intervals: smallest when the recommended
candidate sits at its low end and the best competitor as high as the readings allow, largest
the other way round, clamped at zero. Where every pair is point-identified the bracket
collapses onto the point, which is why both can be reported side by side. `ReplayResult`
carries `loss_lower_log2` and `loss_upper_log2`, `summarise` averages them, and the H2 table
carries `ranking_loss_lower_log2` / `ranking_loss_upper_log2`.

**And a threshold candidate the record cannot label is now excluded rather than guessed.** If
a candidate's identified interval *straddles* the threshold, the readings do not say whether
it is active, and labelling it from the upper end measures the imputation rather than the
model. Those candidates are dropped from the error rate, the balanced error rate and the
probability error, and counted under `truth_undetermined` instead. On the development region
at the default 8 µM threshold that count is **zero**: 5 of 246 decision-target pairs are not
point-identified, in 4 of 30 studies, and none of those five intervals happens to straddle
log₂ 8. An earlier version of this paragraph said "a handful of candidates in 4 of 30
studies", which confused the unidentified pairs with the subset of them that costs a label.
The point is that it is a reported number rather than a silent choice — and that the number
is currently zero is worth knowing, because it means none of §7's or §8's threshold figures
rests on an imputed label.

What remains a point value: the `loss_log2` column itself, which stays the headline so the
tables remain comparable with everything measured before this change.

**It is not the upper end of the bracket, and this paragraph claimed it was.** A reviewer
asked for that claim to be checked and it is false. `truncated_truth` imputes an open pair
at its upper end whether that pair is the recommendation *or* a competitor, and the loss is
T(c) − minⱼ T(j), so imputing the competitors high *lowers* the loss. Concretely: a
recommendation identified at 3.0 against a competitor known only to lie in [1.0, 6.0] gives a
point loss of 3.0 − 3.0 = 0 while the bracket is [0, 2] — the point sits at the *lower* end.
Reverse which candidate is open and it sits at the upper end. So the point lies inside the
bracket and at neither end in general, and which way it leans depends on whether the open
intervals belong to the recommendation or to what it was competing against. The bracket is
the thing to read; `loss_lower_log2` and `loss_upper_log2` are reported for that reason.

**And the success criteria now read the bracket.** `acceptable` and `found_the_best` are the
share of replays whose *whole* interval satisfies the criterion; two new columns carry the
share the record cannot settle because the interval straddles it; clearly-failed is the
remainder, so the three sum to one. They were computed from the point value, which reports a
verdict the readings do not support.

### The ranking does not move, and cannot

The ranking loss under an intercept-only adaptation is **+0.0000, 95 % CI [+0.0000, +0.0000],
in 30 of 30 studies, at every support size**. It is the algebra of §4 showing up in the data:
the comparison is u*ᵢ* − u*ⱼ* and a common intercept is zero in it.

r = 2 and r = 3 make ranking slightly worse (+0.047, +0.057; neither distinguishable from
zero) and predict worse than r = 1 at every support size. So **the second and third columns
earn their place in the measurement-planning layer and nowhere else** — where r = 1 has a
contrast rank of 0 and cannot tell two decisions apart. That is the honest statement of what
they are for.

One more result worth its own line: at k = 0, before any measurement, Bayesian r = 1 already
has a probability error of 0.200 against the base model's 0.270. Admitting that the study's
offset is unknown is worth a quarter of the error on its own.

---

## 8. H3 — choosing the measurement

> **Corrected evaluation, 2026-10-15. The component-excluded replay supersedes the
> earlier numerical results and policy ordering.**
>
> The defect: the base model, the basis and the **planning bounds** were fitted once on the
> development region and the studies replayed against them came from that region, so every
> policy was choosing measurements for a study the model had already seen — and the bounds
> carried the replayed study's own dose grid, which is exactly what a planner cannot know. All
> four are now refitted per study with the study's family–study component excluded.
>
> **The absolute scale was wrong by about four times.** Recommendation loss on the ranking
> decision was 0.2279–0.3022 log₂ across the nine policies; isolated it is **0.91–1.24**. An
> independent read of the same harness puts the base model's in-sample MAE at 0.85 against
> 1.79 refitted, which is the same factor from the other direction. Every number in the tables
> below is a number about a model that had already seen the answer.
>
> **Isolated, 30 studies × 3 seeds = 90 replays per policy:**
>
> | policy | loss log₂ | − random, paired |
> |---|---:|---|
> | knowledge gradient | **0.9117** | −0.2294 [−0.5278, +0.0982] |
> | greedy on the mean | **0.9211** | **−0.2200** [−0.4523, −0.0134] |
> | PES, argmin entropy | 1.0240 | −0.1170 [−0.3833, +0.1571] |
> | **the proposed rule** | 1.0661 | −0.0750 [−0.3670, +0.2233] |
> | random | 1.1411 | — |
> | censored BALD / max variance | 1.2059 | +0.0649 [−0.2878, +0.4426] |
> | c-optimal, unweighted | 1.2096 | +0.0686 [−0.2979, +0.4479] |
> | Thompson sampling | 1.2431 | +0.1020 [−0.2196, +0.4772] |
>
> **Interpretation.** The proposed rule's paired difference from random is −0.0750,
> with an interval spanning zero. This does not establish superiority or equivalence.
> Greedy mean has a lower loss than random with a study-bootstrap interval excluding
> zero in this setting. Comparing significance against random is not a direct test of
> greedy mean against the proposed rule.
>
> **Resampling components rather than studies, and reading the criteria off the bracket.**
> Both were added after review. The component blocking changes one verdict and not in our
> favour:
>
> | contrast, loss log₂ | over studies | over components |
> |---|---|---|
> | greedy on the mean − random | **−0.2200** [−0.4523, −0.0134] | **−0.2200** [−0.4495, −0.0603] |
> | knowledge gradient − random | −0.2294 [−0.5278, +0.0982] | **−0.2294** [−0.5348, −0.1023] |
> | **the proposed rule − random** | −0.0750 [−0.3670, +0.2233] | −0.0750 [−0.3809, +0.1162] |
> | censored BALD − random | +0.0649 [−0.2878, +0.4426] | +0.0649 [−0.3796, +0.2518] |
>
> So **two** policies now beat random with an interval excluding zero — greedy on the
> posterior mean and knowledge gradient, the two simplest in the table — and the proposed
> rule has not established an advantage against random. Knowledge gradient gaining significance under blocking is the one
> result here to treat with care rather than to bank: with one block of 14 studies and sixteen
> of 1, resampling blocks can tighten an interval as easily as widen it, and a verdict that
> appears only under the blocked scheme is a weaker thing than one that holds under both.
>
> **The interval-aware criteria moved almost nothing, which is itself the result.**
> `acceptable` and `found_the_best` now require the whole identified bracket to satisfy the
> criterion. Measured: `acceptable_undetermined` is **0.0333 for every one of the nine
> policies** — 3 replays of 90 — and `found_the_best_undetermined` is **0.0000** everywhere.
> Uniform across policies, because which replays are unsettleable is a property of the
> records, not of the policy that chose the measurements. And `acceptable` itself is unchanged
> from the point-imputation figures. So the H3 conclusions were not resting on an imputed
> truth; before this they were only *assumed* not to be.
>
> **And two things this section asserted were backwards.** "On the ranking decision it is last
> of nine" — it is fourth by point estimate. "Thompson sampling is the policy that wins here" —
> Thompson has the highest mean loss, but its paired interval against random spans zero.
> These are numerical ranks, not a statistically established ordering of all policies.
>
> The tables below are the old, invalid run, kept so the comparison can be checked.


`tools/measure_acquisition_policies.py`. Nine policies, one posterior, one budget of five,
two decisions and two reference pools, 30 development-region studies × 3 seeds = 90 replays
per policy per cell.

**H3 does not hold.** The proposed rule beats random selection and does not beat the strong
baselines, and on the ranking decision it is the worst of the nine. This is the result the
protein-engineering UQ benchmark (PLoS Comput Biol 2025) warns about by name — that a
Bayesian acquisition need not beat greedy on a real task — and it is reported here as the
outcome rather than buried in an ablation.

### Ranking, with the decision target available to measure

| policy | recommendation loss (log₂) | acceptable | found the best |
|---|---:|---:|---:|
| knowledge gradient | **0.2279** | 0.900 | 0.667 |
| greedy mean | 0.2314 | **0.900** | **0.700** |
| censored BALD | 0.2574 | 0.900 | 0.667 |
| random | 0.2660 | 0.889 | 0.678 |
| c-optimal, unweighted | 0.2698 | 0.867 | 0.667 |
| Thompson | 0.2698 | 0.867 | 0.667 |
| max predictive variance | 0.2698 | 0.867 | 0.667 |
| PES (argmin entropy) | 0.3015 | 0.867 | 0.633 |
| **target contrast, weighted** | **0.3022** | 0.867 | 0.633 |

Paired over studies, the proposal is +0.0707 worse than greedy [+0.0000, +0.1799], better in
2 of 30, and +0.0448 worse than censored BALD. No interval excludes zero in either direction,
so the honest statement is **not distinguishable, and numerically last**.

There is a reason in the mathematics, and it is the same one H2 found: a ranking is decided
by contrasts in which the study's offset cancels, and five readings that mostly inform the
offset cannot move it. A rule built to reduce contrast variance has very little contrast
variance to reduce.

### The absolute threshold, where the offset is the whole question

| policy | probability error | balanced error | undetermined share |
|---|---:|---:|---:|
| censored BALD | 0.1643 | **0.1395** | 0.2529 |
| **target contrast, weighted** | 0.1601 | 0.1530 | 0.2464 |
| c-optimal, unweighted | **0.1593** | 0.1560 | 0.2551 |
| Thompson | 0.1652 | 0.1557 | 0.2722 |
| PES | 0.1630 | 0.1556 | **0.2315** |
| greedy mean | 0.1794 | 0.1654 | 0.3066 |
| random | 0.1783 | 0.1712 | 0.2844 |

The proposal does beat random here — probability error −0.0239 [−0.0408, −0.0073] with the
decision target available, −0.0182 [−0.0372, −0.0003] without it — and it does not beat
greedy (−0.0177 [−0.0385, +0.0022]) or censored BALD on any metric in any cell. Everything
that targets the decision beats the two that do not, which is the direction the method
predicts; it is just not a result about THIS rule.

**Thompson sampling is the policy that wins here.** Lowest error rate in both pools, and the
only policy with an interval excluding zero against greedy on two separate metrics. A rule
that samples a parameter vector and measures what that sample prefers beats a rule derived
from the contrast algebra, on this data, at this budget.

### What that means for the method

Two of the three claims hold and the third does not. The measurement model and the study
adaptation earn their place; the measurement-planning rule, as proposed, does not, and the
product ships the thing that was measured to work rather than the thing that was designed to.
The planning endpoint still uses the target-contrast rule to order its suggestions, which is
a defensible choice only because the alternative it loses to on ranking — greedy — is the
rule that measures the candidate that already looks best, which cannot explain itself to a
researcher at all. That trade is named in the endpoint's limits rather than hidden in it.

What would have to be true for H3 to be given another run: a budget large enough for the
contrast structure to matter, a reference pool whose readings differ in more than the offset,
or a decision set where candidates sit close enough together that the comparison is the hard
part. None of those is a reason to re-run it on the sealed region.

### Why it failed, from data where the answer is known

`tools/measure_synthetic_mechanisms.py`. Two explanations fit a failed policy and they call
for opposite next steps: the rule is wrong, or the data does not visit the regime the rule is
for. Data generated from the model itself, 200 studies per cell, budget 3, decides between
them — mean recommendation loss on a ranking, lower better, `*` marking the best in the row:

| mechanism | random | greedy | censored BALD | Thompson | target contrast |
|---|---:|---:|---:|---:|---:|
| offset only | 0.0000* | 0.0000* | 0.0000* | 0.0000 | 0.0000* |
| mixed | 0.2256 | 0.1658 | 0.1201 | 0.1180 | **0.0942*** |
| slope heavy | 0.2267 | 0.2108 | 0.1189 | **0.1104*** | 0.1129 |
| censored | 0.2508 | 0.1914 | 0.1309 | 0.1190 | **0.1084*** |
| misspecified | 0.6449 | 0.5609 | 0.4802 | 0.4529 | **0.4129*** |
| **base error heavy** | 2.0101 | **1.2179*** | 1.6202 | 1.4702 | 1.4187 |

**The rule is not broken.** It leads three of the six mechanisms and is within 2 % of the
leader in a fourth. It loses decisively in exactly one: `base_error_heavy`, where the base
model's per-peptide error is larger than the whole study effect it is being corrected by.

**And that is the regime the real catalogue is in.** Fitted on real studies, the study offset
sd is 1.39 and the within-study residual — measurement noise plus the base model being wrong
about that peptide — is 1.92. The thing the rule is reasoning about is smaller than the thing
it cannot see.

On the threshold decision the rule leads four of the six mechanisms including that one
(probability error 0.2555 against greedy's 0.2772), which matches the real-data result: it
beat random there and was second on probability error.

So the honest reading of H3 is narrower and more useful than "the policy does not work". It
is: **at this base model's accuracy, the measurement-planning question is not where the loss
is.** Improving µ(x) would move the recommendation more than any choice among these nine
policies, and that is what the next round should do. Nothing in the synthetic study is
evidence about peptides; it is evidence about which of two explanations to act on.

---

## 9. The sealed region, and why it is no longer a confirmation set

The confirmation region — 3,316 peptides, 22,202 readings, 16 studies eligible to hold out —
has never been measured on **under its own name**, and that sentence used to stop there, which
made it a false reassurance. About half of it has been trained on, five times over, by runs
that re-partitioned the table under a different seed, threshold or tier; 3.2 % of it was never
moved into a region that got looked at. The reads below are the two that were *recorded*; the
five that were not are in the table further down, and together they are why this section's
title changed.

```bash
.venv/bin/python -u tools/measure_observation_model.py  --region confirmation
.venv/bin/python -u tools/measure_study_adaptation.py   --region confirmation
.venv/bin/python -u tools/measure_acquisition_policies.py --region confirmation
```

It is sealed because the method is still moving. Three things changed after a measurement
disagreed with itself — the predictive scale was being fitted on the model's own training
rows, the prior was a sample variance over least-squares fits that one pathological study
could set, and the likelihood's σ was a repeat-measurement figure that made every reading
look more informative than it is. Each was found by a number that could not be right, and
each would have been found a day later just the same. A region unblinded while that is
happening is a region spent.

So the protocol is the one in the implementation matrix: freeze the model, the policy, the
metrics, the seeds and the cost rules; have someone who did not build it check the label
isolation and the support/query sets; then unblind once, and report what comes out including
the parts that do not help. The split manifest carries a digest of each region's readings, so
a confirmation run that was preceded by a re-split reads as a different digest rather than as
a fresh blind test.

### What has already been read from it, which turned out to be almost all of it

The seal is not intact in the strict sense and saying so is worth more than the appearance of
it. The confirmation region's readings have been scored **twice**, both times as a single
aggregate over the whole region rather than as a held-out-study measurement:

1. a four-treatment smoke test while the baseline module was being written — log scores
   −2.2124 / −2.1716 / −2.1719 / −2.1750 for A / B / C / D;
2. a two-estimator comparison, forest against gradient boosting, after the synthetic
   diagnosis suggested the base model was the bottleneck — −2.1716 against −2.1802.

Neither selected anything: treatment B was already the shipped choice and the forest was
already the shipped estimator, and the decision between them was then **re-run properly on
the development region**, leave-one-study-out over 30 studies, where boosting loses by
−0.0382 log score [−0.0668, −0.0134] in 9 of 30. So nothing was chosen on the sealed region.

Those two reads were the whole record until 2026-10-15, when an external reviewer pointed out
that the thing protecting the region was a check on its NAME. `--partition-seed` refused to
run with `--region confirmation`, and nothing else: `three_way` re-partitions whatever list it
is handed, so a changed seed, a changed similarity threshold or a changed wet-lab tier
re-assigns sealed peptides to development and calibration, and they are then trained on,
calibrated on and scored against. `tools/audit_sealed_membership.py` was written to measure
it, reads identities only, and reports this — out of the sealed region's **3,316 peptides and
22,202 observations**:

| run | sealed observations in a region it looked at |
|---|---:|
| the wider-tier sensitivity analysis in §6 — `--tier measured_or_unclear` | **13,388 (60.3 %)** |
| the boundary sensitivity run — `--similarity-threshold 0.7999` | 12,544 (56.5 %) |
| the partition re-draw at seed 11 | 11,640 (52.4 %) |
| the partition re-draw at seed 33 | 10,948 (49.3 %) |
| the partition re-draw at seed 22 | 10,095 (45.5 %) |

So about half the sealed region has been trained on, five times over, and the wider-tier row
is the one that has been that way the longest — it predates every other item on this page.
Those five results are withdrawn where they appear, in §6 and in §6's tier subsection, and
being withdrawn is not the same as being undone: the material was seen.

What it costs, stated plainly:

* The confirmation region is **no longer a clean held-out set as a whole.** A future
  unblinding is not a first look at the two aggregate comparisons above, and it is not a
  first look at roughly half the region's readings at all.
* **What is left is 3.2 % of it.** `--as-run` audits those five draws in the order they
  happened and narrows the never-exposed set at each step: 22,202 → 8,814 → 3,450 → 1,266 →
  752 → **712 observations**, over **90 of the 3,316 peptides**, carrying **2 studies and 7
  censored readings**. Two studies cannot support a leave-one-study-out confirmation — the
  measurement this region was sealed for pairs over studies, and there is nothing to pair.
  So the conclusion is not "the seal is weakened" but **the confirmation region is spent**.
  There is no honest held-out number to be had from it, and this project should not report
  one. What a future confirmation needs is data this catalogue does not contain: either our
  own bench, or another laboratory's panel held out before it is looked at, the way the
  APEXgo panel in §6.1 was.
* `amp.measure.splits.resplit_within` now confines every re-draw to the frozen development
  pool, excludes the sealed members before the draw and asserts none survived, and the tool
  treats a changed threshold or tier as a re-draw. That stops the next one. It does not
  recover these.

What that means for the three claims: H1 and H2 hold **on the development region**, over 30
held-out studies, and this page says so everywhere rather than rounding it up to "holds". A
development-region result is a result about a region that was tuned on. The sensitivity
analyses that were supposed to bound those results are the ones now withdrawn, so the bounds
are weaker than this page claimed this morning, not stronger.

### The next thing to try, and the one that was tried

The synthetic diagnosis (§8) says the base model's own error is what the planning rule
cannot see past, so the next round should improve µ(x). Two routes, one of them closed:

| route | status |
|---|---|
| gradient boosting instead of the forest, same features and splits | **measured, loses**: log score −0.0382 [−0.0668, −0.0134], 9 of 30 studies |
| a protein language model's embeddings instead of 34 descriptors | **measured 2026-10-17, loses**: log score −0.0897 [−0.1457, −0.0400], 7 of 30 studies — see below |

The second is the one worth doing, and QMAP's own strong baseline is an ESM2 linear probe,
so there is a published comparison to aim at.

**The claim that it could not be run here was false, and `pip` was the only true part of
it.** This row read "torch and transformers are not installed and `pip install` cannot run
on this machine at all". `pip` is indeed broken here. But this project already declares a
second interpreter for the generator: `ops/generator-installed.lock` is **tracked** and pins
`torch==2.1.0`, `transformers==4.43.3` and `scikit-learn==1.5.1`, and on this machine that
environment exists as `.venv-generator` (Python 3.10). The ESM2 t12 35M weights are on disk
at `models/esm2_t12_35M_UR50D`, 136 MB, fetched long ago for the generator's fallback
decoder, and `backend/amp/tools/esm_fallback.py` already loads them with
`local_files_only=True`.

Checked rather than assumed, and checked offline — with every socket connect raising, the
checkpoint loads in 0.17 s and mean-pools 480-dimensional embeddings over the attention mask,
three sequences forward in 0.45 s on CPU.

Two things that would be easy to overstate here, so they are stated instead. **Neither the
interpreter nor the weights is in a clone**: `.venv-generator/` and `models/*` are both
gitignored, this worktree reaches the weights through a symlink into the deployment tree, and
what the repository carries is the declaration, not the environment. And the handoff between
interpreters is **not** the obstacle it first looks like: the embedding arm runs entirely
inside the 3.10 interpreter, because an embedding-only baseline never calls `modlamp` — the
measured log score was −1.9744 there against −1.9741 under 3.11. The handoff is needed only
for the 34-descriptor control arm, since `modlamp` is 3.11-only, and for parity with the
pinned scikit-learn 1.6.1.

So the obstacle was never the machine, and the status was "not run yet" until 2026-10-17.

**It has now been run under the protocol, and the descriptors win.** Leave-one-study-out
over the development region's 30 eligible studies, treatment D, the same forest, the same
calibration region and the same scoring, with 17 distinct training sets and component
overlap with the scored study of 0 in every fold. The only thing that differs between the
two columns is what a peptide is, as numbers.

| | log score | MAE log2 | Spearman | within 1 dilution |
|---|---|---|---|---|
| 34 descriptors | **−2.1548** | **1.707** | **0.463** | 0.318 |
| ESM2 mean-pool | −2.2445 | 1.855 | 0.359 | 0.316 |

Paired over studies, bootstrap 95% CI, embeddings minus descriptors:

| metric | difference | 95% CI | excludes zero | studies with a positive difference |
|---|---|---|---|---|
| log score (higher better) | −0.0897 | [−0.1457, −0.0400] | yes, and by component too | 7 of 30 favour ESM2 |
| MAE log2 (LOWER better) | +0.1472 | [+0.0304, +0.2682] | yes, and by component too | 19 of 30 are WORSE on ESM2 |
| Spearman (higher better) | −0.1042 | [−0.1788, −0.0305] | yes; by component [−0.1593, +0.0161] no | 12 of 30 favour ESM2 |
| within one dilution (higher better) | −0.0021 | [−0.0336, +0.0384] | no | 10 of 30 favour ESM2 |

The last column is the tool's own `positive in N/30`: the number of studies where
embeddings minus descriptors is above zero, counted the same way for every metric. That
is a WIN for ESM2 on the three where higher is better and a LOSS on MAE, where lower is
better. This table first printed all four under "studies favouring ESM2", which read the
MAE row backwards -- 19 of 30 studies had a LARGER error under ESM2, not a smaller one.
The remainder is not the complement either: a study with a difference of exactly zero is
in neither count, so "11 of 30 favour ESM2 on MAE" does not follow and is not claimed.

Three metrics favour the descriptors with the interval clear of zero, one shows no
difference, and none favours the embeddings. Spearman's point estimate favours the
descriptors and its by-component interval crosses zero, so the ranking advantage is not
robust in the way the other two are. The feasibility pass pointed the same way
(−1.9235 against −1.9741 on a random-reading split) and was not evidence; this is.

**What this does NOT say.** It is ESM2 **t12, 35M parameters** — the checkpoint already on
disk for the generator's fallback decoder, not a large one — mean-pooled over residues and
handed to the same random forest. QMAP's published strong baseline is a linear probe and may
use a larger checkpoint. So the claim is that a 480-column mean-pool of a 35M-parameter model
does not beat these 34 descriptors on this task under this protocol, on the development
region. It is not a claim about protein language models in general.

The confirmation region was not read for this comparison, which is worth saying only to
be clear that no held-out claim is being made from it. It does NOT mean the region's
independence is intact: §9 records that it is spent, with 712 never-exposed observations
over 2 studies left, and an experiment that declines to read a spent region does not
restore it.

Reproduce: `tools/embed_sequences_esm2.py` under the generator interpreter, then
`tools/measure_observation_model.py --treatments D_per_reading_censored_as_bounds
--features descriptors,embeddings --embeddings <npz>`, at the default forest n_jobs of 1 —
the run records which it used, because parallel refitting perturbs treatment D by about
0.007 and the differences above are of that order. Full output:
`backend/amp/data/esm2_baseline/leave_one_study_out.txt`.

## 10. Every number as a claim

`amp.measure.claims`. The planner's numbers do not get formatted into sentences; each one is
an object that carries the endpoint it belongs to, the unit it is in, the peptide and organism
it is about, the model that produced it, the region that model was fitted on and the scope it
does not reach past. The sentence is written from the object, in both languages.

The combinations it refuses are the ones that read as correct:

| refused | why it would otherwise pass |
|---|---|
| 12.4 as a haemolysis percentage | the digits are right; the endpoint is not |
| a MIC in µg/ml under a µM quantity | both halves of a unit seam, §32 of the provenance doc |
| a probability under the MIC endpoint | a probability that reads as a concentration |
| a probability with no threshold | a probability of nothing |
| a MIC against no organism | pooled across organisms is a different quantity |
| a model's statement that does not name its model | the number cannot be checked, only trusted |
| an interval with one end, a value with two | |

`/api/v1/measurements/plan` returns a `claims` array beside its numbers, validated on the way
out, so a response that would state one of those fails in the service rather than on a page.

## 11. The error-rate procedure, reproduced, and the sentence it does not license

`amp.measure.selection` and `tools/measure_conformal_selection.py`. Conformal selection
(Jin & Candès, JMLR 24(244), 2023), implemented because the project wanted the guarantee and
because the two ways to misread it had both appeared in its own planning documents.

Exchangeability is **arranged, not assumed**: one pool of 6,933 calibration-region readings
is split at random into calibration and test on every repeat, which is the only arrangement
in which the condition holds by construction. A held-out study is not exchangeable with the
calibration set — its readings share a laboratory — and a designed peptide is not
exchangeable with a measured catalogue at all. Neither is what was run.

At q = 0.2, 400 repeats, with the test set cut to 40 candidates — the size of a list someone
would actually order:

| | |
|---|---:|
| mean realised false-discovery proportion | **0.1032** ✓ controlled |
| median | 0.0000 |
| 75th percentile | 0.2000 |
| 90th percentile | 0.3333 |
| maximum | 1.0000 |
| **lists whose own proportion exceeds q** | **22.2 %** |

So "at most 20 % of this list is wrong" is false for 22 % of the lists this procedure
produces, while the guarantee holds exactly as stated. The guarantee is about the mean. On
the full 3,467-candidate test set no list exceeds q at all — the proportion concentrates —
which is a property of that pool size and not of the guarantee, and is why the small-list
run is the one reported.

What it costs on this model: 2.8 candidates selected out of 3,467 tested, 11.4 % of the true
actives found, and **28.7 % of runs select nothing**. An empty selection is a result and the
procedure returns one.

## 11.1 Against a published benchmark, under the benchmark's own protocol

`tools/measure_qmap_benchmark.py`. QMAP (*Scientific Reports*, 2026,
[doi:10.1038/s41598-026-56004-8](https://doi.org/10.1038/s41598-026-56004-8), CC BY) is a
homology-aware benchmark for MIC and HC50 regression with five fixed test splits, published
on Hugging Face as `anthol42/qmap_benchmark_2025`. As of 2026-10-16 this is run the way the
benchmark says to run it, with the official `qmap-benchmark` 0.1.1 package: per split, call
`get_train_mask` on our training sequences, drop what it marks, **refit**, and score with the
benchmark's own `compute_metrics`.

**What this section said before, and why it was not a weaker version of the same thing.**
Until that date the package was believed uninstallable — "`pip install` does not work on this
machine", which is true of `pip` and was never true of the wheel; a matching
`cp311/macosx_11_0_arm64` wheel is published and can be put on `PYTHONPATH` by hand, which is
what the project already does for `pyflakes`. In its place the script used our own 80 %
normalised-edit-similarity rule, applied **in the opposite direction**: it dropped *their*
test peptides close to *our* training set, instead of dropping our training peptides close to
their test set. That erred in both directions at once — it trained on the peptides homologous
to the test set, and then scored only the test peptides unlike its training data, which are
the hard ones, on 14 % of the benchmark's *E. coli* column where the protocol reaches 34 %.

The two errors partly cancelled, and not predictably: *E. coli* came out **lower** under the
substitute and *S. aureus* **higher**.

| *E. coli* PCC | min | mean | max | | *S. aureus* PCC | min | mean | max |
|---|---:|---:|---:|---|---|---:|---:|---:|
| substitute protocol (withdrawn) | 0.415 | 0.529 | 0.654 | | | 0.357 | 0.460 | 0.552 |
| **official protocol** | **0.466** | **0.571** | **0.654** | | | **0.351** | **0.435** | **0.502** |

So the honest statement is not "the old number was too high". It is that the old number was
not a measurement of this, and the three specific defects below each matter on their own.

**1. The exclusion rules are not variants of each other, and one strictly contains the
other.** The official mask is global identity under BLOSUM45 at threshold 0.6 with gap
penalties 5 and 1; ours was normalised edit similarity at 0.8. Of our 6,158
development + calibration peptides:

| split | 0 | 1 | 2 | 3 | 4 |
|---|---:|---:|---:|---:|---:|
| official mask excludes | 1,399 | 1,523 | 1,766 | 1,510 | 1,684 |
| our 80 % rule excludes | 1,177 | 1,310 | 1,496 | 1,260 | 1,379 |
| only the official rule | 222 | 213 | 270 | 250 | 305 |
| **only ours** | **0** | **0** | **0** | **0** | **0** |

The last row is zero everywhere — 40 cells over five splits, four comparison sets and both
sides of our own boundary (the figures above are the strict one, where rapidfuzz's
`score_cutoff` does not count exactly 0.800 as a hit; inclusive, split 0 reads 1,182 and 217).

**That containment is an observation over these five splits, and a general proof of it was
offered here and is withdrawn.** The withdrawn argument: the engine normalises identity by the
longer sequence, which is the denominator normalised edit similarity already uses, and an
optimal edit script of distance *d* must leave at least max_len − *d* identical columns, so
identity ≥ edit similarity for every pair. It is wrong. The edit-distance-optimal alignment
and the BLOSUM45-optimal alignment under gap penalties are solutions to *different*
optimisation problems, and the identical columns kept by the first imply nothing about the
second.

It is refuted by a number this section quoted two sentences later in support of it: of the
5,390 pairs on split 0 with edit similarity ≥ 0.8, the lowest global identity is **0.684**.
Under the claimed inequality that minimum could not be below 0.8. The evidence offered for
the proof was the counterexample to it, which is the kind of mistake that survives review
precisely because the surrounding numbers are right.

What stands is the measurement — zero in all 40 cells — and the reason it holds *here*: every
pair our rule catches sits far above their 0.6 threshold on this data. Nothing in the
protocol depends on it, because the official mask is now called directly rather than
approximated.

A caveat for anyone quoting 1,399 to the unit: their engine is inconsistent at its own
threshold. 46 peptides score 0.6000000238, `compute_binary_mask` excludes 44 of them and
keeps 2, and asking for 0.6000001 drops the count to 1,355. Neither kept peptide is in our
rule's set.

**2. We were scoring a quantity the benchmark does not score.** Each target is a triple. The
old script inferred it to be (min, max, mean) and reported a correlation against all three.
The package names them `(min_activity, max_activity, consensus)` and `compute_metrics` scores
the **consensus** alone — established by mutation, not by reading, and in the script's own
configuration so that it can be reproduced. Split 0's official arm, 2,802 scored readings,
weighted-mean RMSE 0.8113867508977703: overwriting every `min_activity` and `max_activity`
with ±1e9 leaves that bit-identical, while multiplying the consensus by ten moves it to
1.5394594600828386 and leaves the Pearson correlation at 0.4732179315265384 — because a
correlation does not notice a positive rescaling of its target and a root-mean-square error
does. (An earlier version of this paragraph quoted 0.778373056974213 and 1.4087752181740767,
measured before the target-selection rule was settled; neither could be reproduced
afterwards, which is reason enough not to carry a figure to fifteen decimal places.)
The old *label* was not even bad — of the 6,365 two-sided brackets among the 36,443 distinct
(peptide, target) pairs, 58.3 % have the third value at exactly (min + max)/2, which is what a
mean over two readings is — and for the haemolytic triple it is 88.8 %. The error was treating
all three as candidate targets.

Two details that stop the bracket story being tidier than the data. Of the 679 deduplicated
pairs whose third value falls outside [min, max], 48 are only floating-point representation
noise — rows like (2.8, 2.8, 2.7999999999999994) — so the real rate is 631, 1.73 %. And ten
pairs have min > max outright, so the bracket is not always an interval; in nine of those ten
the third value is still exactly the midpoint of the two fields, e.g. (256.0, 50.0, 153.0),
which reads as two fields written in the wrong order rather than as a second convention.

**3. It silently converted D-amino acids to L.** The old selection uppercased a sequence
before checking it against the 20-letter alphabet, and here a lowercase letter means a
D-residue. The filter admitted 18, 20, 20, 10 and 17 such peptides on splits 0–4, and of
those 7, 4, 7, 6 and 4 distinct peptides reached scoring as their all-L twins — 42
peptide–species readings of the 3,090 it scored. Selection is now done by the benchmark's own
filters, which know what the letters mean.

### The result

Over the 16 targets with at least 20 in-domain readings in every split (75 % of in-domain
readings; 20 is the threshold `splits.study_groups` already declares):

| arm | weighted-mean PCC | weighted-mean R² |
|---|---|---|
| **official protocol** | **+0.476 ± 0.028** | **+0.018 ± 0.039** |
| same-size random subset *(a control)* | +0.648 ± 0.018 | — |
| no mask at all *(not a result)* | +0.683 ± 0.019 | +0.301 ± 0.023 |

For context and **not as a comparison**, their leaderboard's full *E. coli* column reports
0.32 / 0.36 / 0.41 for a linear model on ESM2 embeddings, 0.47 / 0.51 / 0.56 for Witten and
Witten (2019) and 0.47 / 0.52 / 0.56 for Cai et al. (2025). Our *E. coli* 0.466 / 0.571 /
0.654 sits in that range — on 34.4 % of that column, 3,933 of 11,442 readings, because our
model takes unmodified linear L-peptides. A different denominator is a different measurement.

**Why there are two control arms.** Removing the mask is worth +0.207 weighted-mean PCC, and
that number alone cannot say what it measures, because the mask also takes 23–29 % of our
peptides away. So the second control discards the same *number* of peptides, drawn at random
under a declared seed, three draws per split. It lands at +0.648, which splits the gap into
**+0.172 from removing the homologues and +0.035 from the smaller training set** — in that
direction on every one of the five splits. Without it the honest report would have been
"+0.207, attribution unknown". The first version of this analysis had those two labels
swapped, which reversed the conclusion nearly tenfold in the direction that understated the
leakage, and the control is the only reason that was visible.

One bias in the control, and it runs in the direction that flatters the attribution: it
matches the peptide count exactly and the *reading* count only to about 1.5 % — 24,768 to
24,884 against the masked arm's 24,508 on split 0, because the peptides the mask removes
carry slightly fewer readings each. That makes the control marginally stronger than a perfect
match would be, which puts the +0.172 a little high and the +0.035 a little low.

### The R² is zero, and that is the interesting part

A PCC near 0.48 beside an R² near 0.00 is not a contradiction. It is the signature of a
predictor whose *ordering* carries information and whose *level* does not. Pooling every
scored reading and adding the one constant that minimises squared error:

| split | 0 | 1 | 2 | 3 | 4 | mean |
|---|---:|---:|---:|---:|---:|---:|
| pooled R² as predicted | +0.047 | +0.074 | +0.157 | +0.066 | +0.052 | +0.079 |
| after one oracle offset | +0.231 | +0.279 | +0.262 | +0.211 | +0.216 | +0.240 |
| affine ceiling (PCC²) | +0.233 | +0.279 | +0.271 | +0.211 | +0.218 | +0.242 |
| the offset, log₁₀ | +0.357 | +0.370 | +0.280 | +0.325 | +0.311 | +0.329 |

**One number recovers 99 % of the gain an affine correction could recover** — and that
denominator is the whole of what the figure means. It is
(0.240 − 0.079) / (0.242 − 0.079) = 98.8 %: of the R² an *oracle rescaling* could add, a
single constant adds almost all of it, leaving the slope with nothing to do. It is **not**
99 % of the prediction error and **not** 99 % of the variance. In absolute terms the constant
moves pooled R² by 0.161, from 0.079 to 0.240, and 0.76 of the variance is still unexplained
afterwards. The constant is +0.329 log₁₀, about a 2.1-fold systematic difference, in the same
direction on all five splits: against this curation our model reads peptides as more potent
than they are reported.

Neither the offset nor the ceiling is a score — both are fitted on the evaluation set, which
is why they sit beside the honest +0.018 rather than replacing it, and the pooled R² is a
different summary from the benchmark's n-weighted mean of per-target R² (+0.079 against
+0.018; neither is wrong).

**And what it does not establish, which an earlier version of this section claimed.** It said
this result established "the premise of everything in §5–§7 — an unfamiliar laboratory sits at
an unknown offset". That is one explanation among several and the measurement does not pick
between them. What is established is narrow and worth having on its own: **the model's
predictions carry a large systematic mean offset on this corpus, and correcting a level is
almost the whole of what any rescaling could buy.** The offset could equally come from the
composition of the sample we can score, from this database's curation and consensus
construction, from how the target is built, or from the model being misfitted for this
distribution. QMAP is a multi-source compilation of DBAASP records, **not one unfamiliar
laboratory**, so "laboratory offset" is not even the natural reading of it.

Testing the laboratory-transfer story needs a different experiment from this one: reference
readings held apart from the readings being scored, compared against no adaptation, a plug-in
shift and the Bayesian arm, on data grouped by study or assay condition. §6 is that
experiment on our own catalogue. This section shows an offset is there; it does not show
where it comes from, and it does not show that a handful of readings recovers it — a panel
whose answers have been looked at cannot afterwards be called a blind test of recovering
them.

**What no code can fix.** Their test set and our training set are the same database — both
DBAASP-derived — so what survives the mask is an external *curation* of a source we also use,
not an independent test set. The independent external panel is APEXgo, §6.1. And the
benchmark's "high efficiency" leaderboard, where every published method drops sharply
(the ESM2 probe to 0.16 mean), is **not** reproduced here: the package exposes
`with_efficiency_below(threshold)` but neither the leaderboard nor the package metadata states
the threshold it used, and guessing one would be inventing the comparison.

## 12. What is not here, and what each one is actually blocked on

Written after being asked why. Each reason below was checked rather than assumed, because
the first version of this list had one entry that was simply wrong.

**A second external panel — dmSLAY.** Checked: the paper
([doi:10.1038/s41551-024-01243-1](https://doi.org/10.1038/s41551-024-01243-1)) is **not Open
Access and not CC BY**, and its data-availability statement says the analysed datasets are
"available for research purposes from the corresponding author on reasonable request". So
the obstacle is a licence and a request a person has to make, not access to a file. The
repository's existing pattern for exactly this — HemoPI2 and ESM2 are "obtained separately
and not ours to republish" — would allow a loader that reads a copy the team has obtained
itself, with a checksum and a skip when it is absent. That is the shape it would take, and
it needs the team to ask first.

**The APEXgo panel was in this list and should not have been.** The reason given was that
the sequence mapping could not be verified without doing it by hand. It took ten minutes to
find that the paper is CC BY 4.0, the MIC matrix is a public 7 KB CSV and the mapping is
printed in the paper's own Supplementary Tables 1 and 2. It is now §6.1 and it answered the
question our own catalogue could not.

**Sequential likelihood-ratio confidence sets (the T01 extension).** Not blocked by
anything. It was dropped on a judgement that it was worth less than the alternatives once H3
failed: a time-uniform certificate over a base model whose own error dominates the study
effect (§8) certifies a quantity nobody should act on yet. `GridPosterior` is already the
normalised finite mixture such a construction needs, so the work is the derivation, the
numerical envelope over the continuous parameter and the misspecification stress tests —
real work, and worth doing after the base model improves rather than before.

**A user study.** The instrument is buildable here — task sheets, a matched-difficulty
control, random assignment, a scoring rubric, per-task capture. Recruiting researchers and
running them is not, and the result without real participants would be a form, not evidence.
It was left out entirely rather than half-built, which is a choice worth stating rather than
a constraint.

**Unblinding the confirmation region.** A protocol decision, not a limitation — §9 says what
has been read from it and what that cost. One command runs it.

## 13. Reproducing it

```bash
source ops/env.sh
.venv/bin/python tools/measure_endpoint_contamination.py     # the endpoint audit, §2
.venv/bin/python tools/measure_observation_coverage.py       # the table, §2
.venv/bin/python tools/measure_information_value.py          # the formula, §5
.venv/bin/python -u tools/measure_observation_model.py       # H1, §6
.venv/bin/python -u tools/measure_external_panel.py          # the censored channel, §6.1
.venv/bin/python -u tools/measure_study_adaptation.py        # H2, §7
.venv/bin/python -u tools/measure_acquisition_policies.py    # H3, §8
.venv/bin/python -u tools/measure_synthetic_mechanisms.py    # why H3 failed, §8
.venv/bin/python -u tools/measure_conformal_selection.py --test-size 40   # §11
.venv/bin/python -u tools/measure_qmap_benchmark.py --data <qmap dir>     # §11.1
.venv/bin/python tools/scripts/train_measurement_model.py    # the bundle the endpoint serves
```

Every one of them trains nothing into the repository and writes no artifact. Add
`--region confirmation` to run on the sealed region — once, after everything else is frozen.
