"""Every claim this project makes, what measured it, and what it does not establish.

One table, three columns that have to be filled before a claim counts: what is asserted,
the evidence (a named script and the number it prints), and the boundary — the thing a
reader could reasonably conclude from the claim and should not.

`status` is a closed vocabulary, and the distinction it draws is the one iGEM's own
responsible-use guidance turns on:

    measured     a number from a held-out comparison in this repository, with its interval
    refuted      we set out to show it and the measurement said no. Kept, with the number
    withdrawn    it was measured, the measurement turned out to be invalid, and it is being
                 re-run. Distinct from both of the above on purpose: "refuted" would credit
                 us with a negative result we did not earn, and "planned" would pretend we
                 had never claimed it. The row keeps the old number and says what was wrong
    implemented  the software does this; it is a property of the code, not a result
    planned      named here so it is not mistaken for done. Nothing depends on it

Nothing in this file is allowed to describe a prediction as a measurement. Where a claim
rests on a model's output rather than on an assay, the boundary column says so in those
words, because that is the single substitution this kind of table exists to prevent.

`tools/build_claims_and_limits.py` renders it to docs/claims_and_limits.md and a test holds
the rendered file to this source, so the document cannot drift from the registry and the
registry cannot drift from the model cards.
"""
from __future__ import annotations

from dataclasses import dataclass

MEASURED = "measured"
REFUTED = "refuted"
WITHDRAWN = "withdrawn"
IMPLEMENTED = "implemented"
PLANNED = "planned"
STATUSES = (MEASURED, REFUTED, WITHDRAWN, IMPLEMENTED, PLANNED)


@dataclass(frozen=True)
class Claim:
    key: str
    group: str
    claim: str
    status: str
    evidence: str
    boundary: str


CLAIMS: tuple[Claim, ...] = (
    # ---- what the method was set out to show ------------------------------------------
    Claim(
        key="h1_per_reading",
        group="The method",
        claim="Organising the data per PEPTIDE-ORGANISM PAIR beats collapsing a peptide to "
              "one number, on a study the model has never seen, and that is where most of "
              "the gain is. Keeping each individual reading adds a little more, marginally, "
              "and only with the censored readings kept as bounds.",
        status=MEASURED,
        evidence="tools/measure_observation_model.py. On the frozen partition, 30 held-out "
                 "development-region studies: per-reading minus per-peptide-minimum is log "
                 "score +0.0674 [+0.0461, +0.0909] in 28 of 30, MAE 0.15 log2 lower, "
                 "Spearman +0.116. Decomposed on the same frozen partition, which is what the "
                 "claim above is worded from: the per-pair reorganisation (E - A) is +0.0496 [+0.0298, "
                 "+0.0716] in 26 of 30, MAE -0.0979 [-0.1545, -0.0416], rho +0.1075 "
                 "[+0.0074, +0.2025] -- excluding zero on all three, and about three "
                 "quarters of D - A. Per-reading rows on top: B - E reaches nothing on any "
                 "metric (+0.0117 [-0.0065, +0.0315]); D - E reaches the log score (+0.0177 "
                 "[+0.0023, +0.0353]) and the MAE (-0.0530 [-0.1056, -0.0102]), both "
                 "barely, and not rho; and D - E clears zero by +0.0008 under "
                 "component-blocked resampling, which is as thin as an interval can be while "
                 "still being on one side of it, so no weight should rest on it. Four "
                 "protected re-draws put the whole gain at +0.0484 to +0.0541, each "
                 "excluding zero. Resampling the 17 family-study COMPONENTS instead of the "
                 "30 studies -- the correlation the per-fold manifests exposed, since 14 "
                 "studies share one component and therefore one model -- leaves every "
                 "contrast on the same side of zero: E - A [+0.0329, +0.0756], D - A "
                 "[+0.0491, +0.0890], D - E [+0.0008, +0.0290].",
        boundary="The CLAIM WAS ONCE WORDED as 'keeping each reading beats keeping one "
                 "minimum per peptide', which is true of the package and wrong about the "
                 "mechanism, and the baseline was handicapped in a way nobody had written "
                 "down: a per-peptide minimum has no organism for the row to describe, so it "
                 "was fitted on sequence features alone while every per-reading arm also "
                 "carried seven TargetEncoding columns -- a target-DIFFICULTY encoding whose "
                 "strongest column is that organism's own mean log2 MIC. Treatment E was "
                 "added to separate the two and took about three quarters of it -- but "
                 "E - A is NOT a feature ablation and an earlier version of this row implied "
                 "it was. Going from A to E changes four things together: the sample unit "
                 "(9,283 rows against 38,715), the target value (A's label is the minimum "
                 "over EVERY organism a peptide was measured against, up to 22 of them, "
                 "against the minimum within one pair -- a full doubling apart on this "
                 "table, mean +2.358 against +3.306 log2), the weighting (7,721 of 9,283 "
                 "peptides carry more than one organism) and the seven encoding columns. So "
                 "no share of the gain is attributable to the conditioning alone; the "
                 "ablation that would isolate it -- E's rows and labels with the organism "
                 "columns removed -- has not been run. The remaining per-reading contrasts are small and one just clears "
                 "zero, which does NOT separate D from B: D - E excludes zero and B - E "
                 "does not, but that compares two significance verdicts rather than testing "
                 "the difference, and the direct D - B is +0.0060 [-0.0045, +0.0173], "
                 "crossing zero. D - E is still the first contrast here to credit the bound "
                 "channel on the catalogue's own 3.5% censoring rate at all -- "
                 "h1_censored_channel needed a 59.7%-censored external panel. The interval is a bootstrap "
                 "over studies: it never re-draws the split, so it is a within-partition "
                 "interval and not the whole uncertainty of the quantity. The frozen "
                 "partition remains the highest of five point estimates, though the four "
                 "protected re-draws all fall inside its interval -- an earlier version of "
                 "this row said they fell below it, which was true only of three "
                 "contaminated draws that had half the sealed region in their training data. "
                 "Those same contaminated draws made B look fragile and D robust; protected, "
                 "both exclude zero on 4 of 4. And a development-region result, on a region "
                 "that was tuned on, saying nothing about absolute accuracy: the best arm "
                 "still misses a held-out reading by 1.7 doublings.",
    ),
    Claim(
        key="h1_censored_channel",
        group="The method",
        claim="A censored reading is worth keeping as a bound, in proportion to how much "
              "censoring there is.",
        status=MEASURED,
        evidence="tools/measure_external_panel.py on the APEXgo panel: the advantage over "
                 "dropping the row rises +0.051 of log score per unit censoring rate, "
                 "95% CI [+0.029, +0.068], r = +0.65 over 11 strains spanning 18% to 98%.",
        boundary="At our own catalogue's 2% censoring the predicted advantage is +0.0005 and "
                 "was not distinguishable from zero. The panel is one laboratory and one "
                 "paper; eleven strains are eleven tasks, not eleven replications.",
    ),
    Claim(
        key="h2_adaptation",
        group="The method",
        claim="A few of a researcher's own readings beat one average offset correction, on "
              "the proper score.",
        status=MEASURED,
        evidence="tools/measure_study_adaptation.py, 30 held-out development-region studies, "
                 "the evaluated study's whole family-study component excluded from the base "
                 "model, basis and prior, and one predictive probability for every arm. "
                 "Bayesian r=1 minus plug-in offset, log score: +0.1276 [+0.0374, +0.2221] "
                 "in 22 of 30 at one reading and +0.0386 [+0.0064, +0.0706] in 23 of 30 at "
                 "five. Against no adaptation at five readings: +0.1388 [+0.0636, +0.2152] "
                 "in 25 of 30. Resampling the 17 family-study components rather than the "
                 "30 studies leaves every verdict on the same side of zero: +0.0211 to "
                 "+0.2007 at k=1 and +0.0131 to +0.0605 at k=5 against the plug-in.",
        boundary="The established gain concerns log score. At five references, the comparison "
                 "does not establish a difference in probability error (+0.0004 [-0.0114, +0.0116]) and on "
                 "the share of candidates it can call (+0.0499 [-0.0087, +0.1133]) -- and "
                 "those two are exactly what the previous version of this row claimed, as "
                 "'the undetermined share falls from 59% to 14%'. That figure was an "
                 "artefact of two defects found by review: the base model was fitted on the "
                 "region it evaluated, and the Bayesian arm answered an easier question than "
                 "its controls (posterior weight on LATENT MEANS below the threshold, read "
                 "off a 10-node grid that admits one probability inside the undetermined "
                 "band) while the controls asked about the NEXT READING. Under one event the "
                 "undetermined share is 0.945 with no adaptation and 0.70-0.75 at five "
                 "readings: against an 8 uM threshold, at a single-reading predictive sd near "
                 "1.9 log2, MOST CANDIDATES CANNOT BE CALLED AT ALL, and that is the honest "
                 "level. Also: 'the plug-in is worse than doing nothing at one reading' was "
                 "significant before and is -0.0400 [-0.1748, +0.0902] now, so it is no "
                 "longer a measured result. One row runs AGAINST the adaptation: at ONE "
                 "reading it leaves MORE candidates undetermined than the plug-in does, "
                 "+0.2647 [+0.1663, +0.3582] in 24 of 30, surviving the component blocking "
                 "at [+0.1315, +0.3211] -- correct behaviour, since with one reading it "
                 "knows it does not know, and still a cost to a researcher who wants a "
                 "decision. It remains a statement about the model's own "
                 "posterior rather than about what the next assay will read, and it cannot "
                 "improve a ranking -- see the next row, which an offset cancels out of "
                 "whatever it was estimated from.",
    ),
    Claim(
        key="ranking_invariance",
        group="The method",
        claim="A reference reading cannot change which candidate is best, because a "
              "laboratory's overall offset cancels between two candidates.",
        status=MEASURED,
        evidence="tools/measure_study_adaptation.py: ranking loss under an intercept-only "
                 "adaptation is +0.0000, 95% CI [+0.0000, +0.0000], in 30 of 30 studies, at "
                 "every support size — the algebra of u_i - u_j appearing in the data.",
        boundary="It is a statement about the model's structure. A reading that changes the "
                 "RANKING is possible in principle; it needs the study effect to differ "
                 "between candidates, which is what the second and third basis columns are "
                 "for and what the data turns out to have little of.",
    ),
    Claim(
        key="h3_acquisition",
        group="The method",
        claim="Choosing the next measurement for the decision beats choosing it another way.",
        status=REFUTED,
        evidence="tools/measure_acquisition_policies.py, 30 development-region studies x 3 "
                 "seeds = 90 replays per policy, with each evaluated component excluded from "
                 "base-model fitting, basis, prior and planning bounds. Proposed minus random "
                 "ranking loss is -0.0750 log2, study interval [-0.3670, +0.2233], component "
                 "interval [-0.3809, +0.1162]. The comparison does not establish superiority "
                 "or equivalence. Greedy mean clears zero against random under both units; "
                 "knowledge gradient does so only under component resampling. Synthetic "
                 "controls explore mechanisms but do not identify the cause of the real-data result.",
        boundary="REFUTED is the register's status for the unestablished superiority claim, "
                 "not evidence that the rule can never help. The previous non-isolated "
                 "evaluation and its ordering are withdrawn. The corrected point-estimate "
                 "rank is fourth, not the previously reported last of nine. Numerical ranks "
                 "do not establish pairwise statistical differences. The released endpoint "
                 "defaults to greedy_mean; target_contrast_weighted is an explicit experimental "
                 "option. This ranking/all-target-pool result does not validate threshold "
                 "planning or demonstrate prospective measurement-budget savings.",
    ),
    # ---- what the software does -------------------------------------------------------
    Claim(
        key="endpoint_isolation",
        group="The software",
        claim="A number reported as haemolysis was measured as haemolysis.",
        status=IMPLEMENTED,
        evidence="amp.measure.endpoints is the single vocabulary; "
                 "tools/measure_endpoint_contamination.py reproduces the 211 cell-death "
                 "readings it removed from the percent task, and a test fails on a tenth "
                 "endpoint phrase the vocabulary cannot classify.",
        boundary="It isolates the endpoint the catalogue RECORDS. Where a source filed a "
                 "reading under the wrong endpoint before we received it, nothing here can "
                 "see that.",
    ),
    Claim(
        key="undetermined",
        group="The software",
        claim="Where the evidence does not reach a call, the answer is 'not established' "
              "rather than a rounded probability.",
        status=IMPLEMENTED,
        evidence="POST /api/v1/measurements/plan returns determined: false inside the "
                 "0.2-0.8 band; tests/api holds it, and the panel shows the same words.",
        boundary="The band is a declared convention, not a calibrated guarantee. A candidate "
                 "outside it is not thereby certain.",
    ),
    Claim(
        key="claims_typed",
        group="The software",
        claim="Every number the planner emits carries the endpoint, unit, subject, organism, "
              "model and scope it belongs to, and is refused if those do not describe one "
              "measurement.",
        status=IMPLEMENTED,
        evidence="amp.measure.claims; tests/science/test_a_number_is_not_a_claim.py refuses "
                 "a MIC under the haemolysis endpoint, a probability with no threshold and a "
                 "model statement that does not name its model.",
        boundary="It checks that a claim is well formed, not that it is true.",
    ),
    Claim(
        key="fdr_reproduction",
        group="The software",
        claim="Conformal selection controls the expected false-discovery proportion at q.",
        status=MEASURED,
        evidence="tools/measure_conformal_selection.py: mean realised proportion 0.103 at "
                 "q = 0.2 over 400 random calibration/test splits.",
        boundary="An expectation, not a bound on your list: 22% of 40-candidate lists exceed "
                 "q, and one was entirely wrong. Exchangeability is arranged by the random "
                 "split and does NOT hold for a held-out study or a designed peptide.",
    ),
    Claim(
        key="published_benchmark",
        group="The software",
        claim="Run under the QMAP benchmark's own homology mask and scored by its own metric, "
              "the MIC model's correlation sits in the range its leaderboard reports, and its "
              "absolute level does not transfer at all.",
        status=MEASURED,
        evidence="tools/measure_qmap_benchmark.py with the official qmap-benchmark 0.1.1 "
                 "package, five fixed splits. Per split: DBAASPDataset.get_train_mask "
                 "(global identity under BLOSUM45, threshold 0.6, gap 5/1) applied to our "
                 "6,158 development+calibration peptides, the model REFITTED on what it "
                 "allows (22.7-28.7% excluded), and scored by the benchmark's own "
                 "compute_metrics against the target CONSENSUS. E. coli Pearson 0.466 / "
                 "0.571 / 0.654 (min / mean / max over the five splits) and S. aureus "
                 "0.351 / 0.435 / 0.502; their leaderboard's full E. coli column reports "
                 "0.32 / 0.36 / 0.41 for a linear model on ESM2 embeddings, 0.47 / 0.51 / "
                 "0.56 for Witten and Witten 2019 and 0.47 / 0.52 / 0.56 for Cai et al "
                 "2025. Over the 16 targets with at least 20 in-domain readings in every "
                 "split, weighted-mean Pearson is +0.476 +/- 0.028 and weighted-mean R2 is "
                 "+0.018 +/- 0.039.",
        boundary="THE CORRELATION IS RANK INFORMATION AND THE R2 IS ZERO, which is the whole "
                 "result: on an outside laboratory's curation the ordering transfers and the "
                 "level does not -- see level_does_not_transfer. Not a leaderboard position "
                 "either, for two reasons no code can remove: we score only the unmodified "
                 "linear L-peptide share of each split, 3,933 of the benchmark's 11,442 "
                 "E. coli readings (34.4%), where the leaderboard's rows are on all of them; "
                 "and their test set and our training set are both DBAASP, so what survives "
                 "the mask is an external CURATION of a source we also use rather than an "
                 "independent test set. The previous version of this row reported E. coli "
                 "0.415 / 0.529 / 0.654 under a substitute protocol, which was not a weaker "
                 "form of this one but a different experiment: it trained on the peptides "
                 "homologous to the test set AND then scored only the test peptides unlike "
                 "its training data, on 14% of the E. coli column. Those errors ran in "
                 "opposite directions, so the old figure was lower on E. coli and higher on "
                 "S. aureus, and neither difference is a correction of the other.",
    ),
    Claim(
        key="level_does_not_transfer",
        group="The method",
        claim="On an outside corpus the model's predictions carry a large systematic mean "
              "offset, and correcting a level is almost the whole of what any rescaling "
              "could recover.",
        status=MEASURED,
        evidence="tools/measure_qmap_benchmark.py, the official QMAP protocol over five "
                 "splits, pooling every scored reading. Pooled R2 as predicted averages "
                 "+0.079 (per split +0.047, +0.074, +0.157, +0.066, +0.052). Adding the ONE "
                 "constant that minimises squared error takes it to +0.240 (+0.231, +0.279, "
                 "+0.262, +0.211, +0.216), against an affine ceiling -- the pooled Pearson "
                 "squared, the most any rescaling could reach -- of +0.242. So a single "
                 "constant recovers (0.240-0.079)/(0.242-0.079) = 98.8% of the gain an "
                 "affine correction could reach, and the constant is +0.329 log10 on average "
                 "(+0.280 to +0.370), about a 2.1-fold systematic difference in the same "
                 "direction on all five splits.",
        boundary="THE 98.8% IS A SHARE OF THE RECOVERABLE GAIN, NOT OF THE ERROR. Its "
                 "denominator is the oracle affine ceiling: in absolute terms the constant "
                 "lifts pooled R2 by 0.161 and leaves about 0.76 of the variance "
                 "unexplained. The constant and the ceiling are both FITTED ON THE "
                 "EVALUATION SET, so neither is a score and neither says the model would "
                 "predict this well in practice; that is why they are reported beside the "
                 "honest R2 of +0.018 rather than instead of it. The figure is also POOLED "
                 "over readings, where the benchmark's own R2 is an n-weighted mean of a "
                 "separate R2 per target; the two are different summaries and will not "
                 "match. WHERE THE OFFSET COMES FROM IS NOT ESTABLISHED, and an earlier "
                 "version of this row said it established 'an unfamiliar laboratory sits at "
                 "an unknown offset'. QMAP is a multi-source compilation of DBAASP records "
                 "rather than one laboratory, and the offset could as easily come from which "
                 "peptides we can score, from this database's consensus construction, from "
                 "how the target is built, or from the model being misfitted for this "
                 "distribution. Nor does it establish that a handful of reference readings "
                 "recovers the constant: that needs reference readings held apart from the "
                 "readings being scored, which is study_adaptation's row, measured "
                 "separately and on our own catalogue. A panel whose answers have been "
                 "looked at cannot afterwards serve as a blind test of recovering them.",
    ),
    Claim(
        key="bounds_are_trained_on",
        group="The software",
        claim="The shipped HC50 regressor is fitted on its right-censored haemolysis "
              "readings as bounds rather than discarding them.",
        status=IMPLEMENTED,
        evidence="amp.tools.predictor_training.fit_respecting_bounds, with an assertion in "
                 "the training loop that no censored row was fitted below its own bound, "
                 "held by tests/science/test_a_bound_never_becomes_a_value.py. The "
                 "artefact's own numbers, from hc50_regressor_baseline.json: 333 "
                 "right-censored training rows and 106 in holdout.",
        boundary="ONE endpoint and ONE task, and an earlier version of this row said "
                 "'the shipped regressors' as a group, which was false. `censored_bounds` "
                 "is declared by hc50_regressor alone; censored_bound_rows returns an empty "
                 "list for every other task; and the MIC regressors' censored readings "
                 "(1,248 right, 752 interval, 33 left of 62,617) are discarded upstream in "
                 "catalog_records before a label is formed. The measurement study model is "
                 "treatment B, censored rows dropped, as its own card records. Being FITTED "
                 "on bounds is also not the same as respecting them when predicting: on its "
                 "own holdout this model satisfies the bound 16.0% of the time, so the "
                 "channel changes what the model is fitted on more than what it predicts.",
    ),
    Claim(
        key="similarity_boundary",
        group="The software",
        claim="Every split in this repository holds apart sequence families at 80% "
              "normalised edit similarity.",
        status=IMPLEMENTED,
        evidence="amp.tools.predictor_training.assign_similarity_components, over every "
                 "partition and every trained model. 3,965 families over the catalogue's "
                 "9,474 MIC peptides; tests/science/test_scientific_regressions.py checks "
                 "the blocked search against a pair-by-pair one at three thresholds.",
        boundary="The boundary is strict, not inclusive: a pair whose similarity is exactly "
                 "0.800 is NOT grouped. RapidFuzz turns the ratio into an integer distance "
                 "bound and (1 - 0.8) * 25 is 4.999999999999999 in binary, so two 25-mers "
                 "five substitutions apart fall on opposite sides. Reading the threshold "
                 "inclusively groups 207 more families (3,758 rather than 3,965) and makes "
                 "the exclusion stricter, so every number on this page was measured under "
                 "the looser rule. MEASURED, not assumed: re-running H1 under the inclusive "
                 "rule gives, on a control that moves ONLY the threshold -- same protected "
                 "pool, same frozen seed, 26 studies -- D - A +0.0541 [+0.0060, +0.1063] "
                 "against +0.0612 [+0.0166, +0.1055], E - A +0.0573 against +0.0516 and "
                 "B - E +0.0056 against -0.0022. Every value sits inside the other column's "
                 "interval and no contrast changes side of zero, so the result does not rest "
                 "on the boundary. What the correction would still move is "
                 "the digests: a re-split is a different partition, which is why it waits "
                 "for a deliberate re-measurement.",
    ),
    # ---- what is deliberately not done ------------------------------------------------
    Claim(
        key="confirmation_region",
        group="Not done",
        claim="A confirmation-region result can still be reported from this catalogue.",
        status=REFUTED,
        evidence="tools/audit_sealed_membership.py --as-run, identities only. The seal was "
                 "enforced on the region's NAME: three_way re-partitions whatever list it is "
                 "handed, so a changed seed, similarity threshold or wet-lab tier reassigns "
                 "sealed peptides into regions that are then trained and scored on. Five "
                 "runs did that -- the wider-tier analysis (60.3% of the sealed region's "
                 "22,202 observations), the 0.7999 boundary run (56.5%) and three partition "
                 "re-draws (52.4%, 49.3%, 45.5%). What no run moved into a looked-at region "
                 "is 712 observations over 90 peptides, carrying 2 studies.",
        boundary="Two studies cannot support a leave-one-study-out confirmation, so the "
                 "region is spent and no held-out number should be reported from it. Every "
                 "result in this project is therefore a development-region result, and that "
                 "is now permanent rather than pending. splits.resplit_within confines any "
                 "further re-draw to the frozen development pool, which stops the next "
                 "exposure and recovers none of these. A real confirmation needs data this "
                 "catalogue does not hold: our own bench, or another laboratory's panel held "
                 "out before it is looked at, as the APEXgo panel was.",
    ),
    Claim(
        key="constrained_decoding",
        group="The method",
        claim="A researcher who states a design requirement gets candidates that satisfy "
              "it, because the requirement is applied while the generator decodes instead "
              "of filtering what it already drew. Generate-then-filter returns a full "
              "batch that silently misses requirements it was never able to enforce. A "
              "solver that uses no generator scores at all is just as good at satisfying "
              "them.",
        status=MEASURED,
        evidence="tools/measure_constrained_generation_in_the_product.py: "
                 "prepare_candidates, the function behind the agent's own tool, run both "
                 "ways on the same request against the installed checkpoint -- 16 "
                 "candidates per arm, three draws each, because the tool draws a fresh "
                 "seed per chunk and one run is one draw. On \"12-18 residues, no "
                 "cysteine, net charge +4 to +8, 4-10 cationic, no hydrophobic run past "
                 "4\": constrained 48 of 48 returned candidates satisfied the request "
                 "(16/16/16 per draw) from 53 sequences drawn; generate-then-filter 35 of "
                 "48 (16/9/10) from 111 drawn, the 13 misses being 12 outside the charge "
                 "window, 7 outside the cationic count and 1 hydrophobic run. On \"18-22 "
                 "residues, cysteine fixed at 4 and 18, charge +4 to +6, at most 2 "
                 "tryptophans, 5-12 cationic\": constrained 48 of 48 (16/16/16) from 50 "
                 "drawn; generate-then-filter ZERO of 48 in every draw from 240 drawn -- "
                 "all 48 missed both fixed cysteines, 26 the charge window. The old path "
                 "returns a full batch either way: it cannot be told a charge window or a "
                 "fixed position at all, so nothing filters them and the batch comes back "
                 "looking complete. Zero decoder refusals and zero rejections by the "
                 "checker across all six constrained draws. The delivered length "
                 "distribution is not changed by constraining: over 48 samples at one "
                 "seed on a 5-48 window the median is 9 either way (mean 10.1 "
                 "constrained, 9.8 unconstrained), so the constraint is not re-steering "
                 "length behind the request. Enforcement is in TC-SRF-AMP, a separate "
                 "project under its own licence; every verdict above is "
                 "amp.tools.sequence_constraints.check, which reads the sequence alone "
                 "and shares no code with that decoder, and a sequence it rejects is "
                 "dropped rather than attached. The method behind it: "
                 "tools/measure_constrained_decoding.py over 3 seeds x 256 latent "
                 "trajectories (38,400 model forward passes), every arm decoding the SAME "
                 "trajectories so the generator cost is shared rather than estimated. "
                 "Admissibility is judged by amp.tools.sequence_constraints, which reads "
                 "the sequence alone and shares no code with the decoder -- the decoder "
                 "is in TC-SRF-AMP, a separate project under its own licence. Unique "
                 "admissible of 768: on `prompt_made_precise` (12-18 residues, no "
                 "cysteine, net charge +4 to +8, 4-10 cationic, no hydrophobic run past "
                 "4), generate-then-filter 94, rejection sampling 175, simple repair 767, "
                 "constrained decoding 768. On `disulfide_scaffold` (18-22 residues, "
                 "cysteine fixed at 4 and 18, charge +4 to +6, at most 2 tryptophans), "
                 "generate-then-filter 0, rejection sampling 0, repair 763, constrained "
                 "decoding 768. Per seed the baseline was 21/29/44 and 0/0/0. Across "
                 "the 4,038 sequences the three enforcing arms emitted -- 966 from the "
                 "bounded decoder, 1,536 from the unbounded one and 1,536 from the "
                 "control -- the checker found zero violations of any kind. "
                 "docs/constrained_decoding.md.",
        boundary="Admissibility, and nothing else. Every number here is about whether a "
                 "sequence satisfies stated constraints, which is decidable by reading "
                 "the sequence; none of it is evidence that any of these peptides is "
                 "active, none has been assayed, and a constrained generator producing "
                 "768 admissible candidates has produced 768 candidates and no results. "
                 "Two limits of the product specifically. Inside a narrow window the "
                 "length piles at the floor: a 12-18 request returned 43 of 48 samples at "
                 "exactly 12 residues, because this model's stop mass sits below 12 and "
                 "restricting it to the window leaves the lowest admissible length "
                 "winning almost every draw. The constraint holds; length variety inside "
                 "the window is not something this provides. And the bound on how far a "
                 "candidate may sit from the model's own unconstrained proposal is OFF by "
                 "default, so a candidate is not guaranteed to be a small edit of what "
                 "this generator would have suggested. That default was chosen because "
                 "bounding it to 8 edits refused 546 of 768 samples on the 18-22 set, "
                 "which would have made the feature unusable on exactly the requests it "
                 "helps most; the cost is that on a demanding set the constraint is "
                 "replacing the model's suggestion rather than repairing it. "
                 "The control says the rest: a solver sampling UNIFORMLY from the "
                 "admissible set, using no generator scores whatever, matches constrained "
                 "decoding on yield (768 against 768 on both sets) and exceeds it on "
                 "diversity (mean pairwise distance 0.887 against 0.804, and 0.827 "
                 "against 0.736). On these two constraint sets the constraint and not the "
                 "model is doing the work. The model separates on two lesser axes -- it "
                 "covers 7 distinct lengths against 3, and its candidates score -2.82 log "
                 "p per residue under its own decoder head against the control's -19.27 "
                 "-- but typical of the generator is not active, so that gap says the "
                 "candidates are the model's own and does not say they are better. "
                 "Bounding each candidate to within 8 edits of the model's own "
                 "unconstrained proposal costs little on the easy set (744 of 768) and "
                 "most of the yield on the hard one (222 of 768), because the model's "
                 "unconstrained proposals average about ten residues and the hard set "
                 "asks for eighteen to twenty-two: there, the constraint is not repairing "
                 "a suggestion, it is replacing it.",
    ),
    Claim(
        key="wet_lab",
        group="Not done",
        claim="Any peptide here was tested at our own bench.",
        status=PLANNED,
        evidence="None. Every number in this repository is a model's output or another "
                 "group's published measurement, and the replay of the APEXgo panel is a "
                 "retrospective reading of their results.",
        boundary="This is the line that matters most: nothing here is our own wet-lab "
                 "evidence, and no figure should be read as if it were.",
    ),
    Claim(
        key="user_study",
        group="Not done",
        claim="Researchers were observed using this and the workflow was measured.",
        status=PLANNED,
        evidence="None. The instrument is buildable; participants are not.",
        boundary="No usability or time-to-decision claim is made anywhere.",
    ),
)


def by_group() -> dict[str, list[Claim]]:
    groups: dict[str, list[Claim]] = {}
    for claim in CLAIMS:
        groups.setdefault(claim.group, []).append(claim)
    return groups
