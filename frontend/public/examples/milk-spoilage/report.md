# Bench handoff: three exploratory peptides for chilled whole-milk spoilage control

*Research design draft · proposed work, not experimental validation. Editable with the researcher.*

## 1. Objective, constraints and status

Evaluate researcher-selected AMP-fab578-003, AMP-fab578-007 and AMP-fab578-012 for exploratory control of Pseudomonas fluorescens in pasteurised whole milk, with peptide added after pasteurisation and storage at 4 °C. Preserve the existing batch and evaluation: no regeneration or reevaluation. The approved sequence gates were 12–24 residues, formal K+R−D−E charge +3 to +7, no cysteine and free termini. Round one uses unmodified all-L peptides made by chemical synthesis and direct addition, explicitly chosen in msg_39d690b5cf774dc8b6a3. HPLC and LC-MS access was confirmed in msg_406d84b5568c48d2a7be. Strain accession, dose range, stock vehicle, volumes, endpoint times and quantitative success threshold remain unset. This document completes the requested planning packet, not experimental validation or authorisation for consumption.

## 2. Design rationale

The initial target is a bounded spoilage model, not all milk-spoilage organisms. The approved length and charge windows are exploratory choices; neither defines an active or safe peptide. Cysteine exclusion avoids an unresolved disulfide-folding variable. Direct addition keeps the first comparison focused on free-peptide performance before adding carrier effects. The chemical and microbiological measurements answer different questions: intact peptide can be recoverable without remaining biologically accessible or active. HPLC/LC-MS access makes those comparisons possible but does not itself validate extraction or quantification.

## 3. Existing generation and constraint checks

The existing local TC-SRF run returned exactly 16 candidates. Enforced requirements were the approved 12–24-residue length window, formal charge +3 to +7 and cysteine exclusion; the proposed molecular form had free termini. Coarse conditioning requested a Gram-negative target, positive charge and medium hydrophobicity; these hints are not activity constraints. Independent sequence checking found 16/16 admissible; actual lengths were 12–21 residues. The previously displayed generic 7/16 charge screen used pH-dependent charge rather than formal sequence charge and must not be interpreted as nine violations. No new screen or evaluation was run for this report. Whole-milk activity, low toxicity, stability, sensory effects and food-use suitability were never established by generation.

## 4. Selected-candidate characterisation

The table uses saved sequence-derived or calculated values, not biological measurements. Hydrophobic fraction counts AVILMFWYC. Hydrophobic moment assumes an alpha helix and is not a measured fold.

| Candidate | Length (aa) | Formal charge | Calculated charge, pH 7 | Hydrophobic fraction | GRAVY | Helical hydrophobic moment |
|---|---:|---:|---:|---:|---:|---:|
| AMP-fab578-003 | 12 | +5 | +4.7551 | 41.67% | −0.1583 | 0.8284 |
| AMP-fab578-007 | 19 | +5 | +4.7552 | 47.37% | −0.1053 | 0.4376 |
| AMP-fab578-012 | 12 | +4 | +3.7561 | 50.00% | 0.1500 | 0.5528 |

All three have calculated A280 extinction coefficient zero: A280 cannot quantify these stocks. Use documented measured peptide content and calibrated quantitative analysis; LC-MS identity alone is not a concentration measurement. Neutral average / monoisotopic masses, respectively, are 003: 1296.68778 / 1295.901677 Da; 007: 2034.53188 / 2033.308866 Da; 012: 1344.68752 / 1343.865291 Da. These exclude adducts and counterions and assume the stated free termini.

Structure-associated fractions, aggregation and solubility descriptors are hypotheses, not measured structures or handling behaviour. Aggregation descriptors are 0.3417, 0.4474 and 0.3417 for 003, 007 and 012. Chemical review flags are none recorded for 003, deamidation plus Asp isomerisation for 007, and deamidation for 012; absence of a flag does not establish stability. Saved trypsin-like site counts are 5, 5 and 4; those generic counts do not establish persistence in chilled milk. Saved neighbours number 3, 2 and 3 with nearest identities 58.33%, 45% and 50%; their measurements are not transferred to these candidates.

Endpoint outputs remain exploratory. Predicted haemolysis at 50/100 µM is 13.52/14.12% for 003, 20.38/20.38% for 007 and 20.58/20.58% for 012; these are model outputs, not measured percentages. The percent model's held-out Spearman correlation is 0.402, R² 0.1514, and MAE 22.26 percentage points, so absolute percentages cannot certify safety. The saved legacy HC50/MIC and IC50/MIC ratios are respectively 26.970/2.501, 5.008/1.210 and 10.413/1.137; they answer different assay questions and are not measured safety margins. They were not derived from the percent-haemolysis model. Gram-negative MIC, legacy HC50 and IC50 models have held-out Spearman correlations 0.5108, 0.4335 and 0.3917, but R² only 0.0579, 0.0982 and −0.138. No endpoint has passed the saved production-readiness gate; no milk- or 4 °C-specific efficacy/safety ranking is made.

## 5. Selection and grounds

The three candidates remain selected because the researcher explicitly chose them in msg_dd8d11f4234748cc9abd, not because a predicted endpoint identified a winner. The 19-residue 007 contrasts with two 12-residue molecules; 003 and 012 also differ in charge, composition and calculated hydrophobic organisation. Multiple properties vary simultaneously, so this panel cannot assign an outcome causally to charge, length or hydropathy alone. All other candidates remain outside this round's panel by scope, not rejected as inactive or unsafe. Identity failure, inadequate quantitative recovery, lack of reproducible milk activity or measured safety concerns would justify revising the panel. Verified sequences are available in the selected-candidate table.

## 6. Production and incoming-material handoff

Round one uses chemical synthesis, as explicitly chosen by the researcher. These cysteine-free 12–19-residue linear peptides do not require a recombinant fusion, cleavage step or plasmid; no DNA construct is included or implied. Supply the verified sequence file and explicitly request all-L chemistry, free N terminus and free C-terminal carboxyl group. Retain lot-specific chromatography and mass spectra, terminal-form documentation, counterion information, measured peptide content and water information. Chromatographic area purity is not the mass fraction of active peptide in a weighed powder. The earlier production form was planning, not a purchase; its 128 µg/mL ceiling, three replicate sets and theoretical content-based stock volumes were illustrative and are not adopted assay settings. Before ordering, resolve actual material demand and the vendor's content definition so purity is not double-counted in concentration correction. On receipt, reconcile vial label, certificate, intact identity and quantitative concentration before biological interpretation. All three lack an A280 concentration check.

## 7. Formulation evidence and deferred alternatives

Direct addition is the adopted baseline; liposomes and pectin/alginate gels are deferred. A primary-study abstract in UHT fluid milk reports that entrapping nisin did not improve inhibition of Listeria monocytogenes Scott A relative to free nisin at the study's 5 or 20 °C conditions. This argues against assuming encapsulation is beneficial, but it is not a test of these linear candidates, P. fluorescens, pasteurised whole milk or 4 °C storage. [Free versus liposome-entrapped nisin](<https://pubmed.ncbi.nlm.nih.gov/26783171/>). Full preparation methods were not verified. The linked formulation review preserves broader analogies; its generic exposure rankings and unrelated dressing guidance are not evidence of candidate milk performance. Reopen a carrier comparison only after measured activity and recovery identify a concrete question that a carrier comparison can resolve.

## 8. Proposed assay plan and interpretation rules

Proposed workflow: **lot identity and content → milk analytical recovery checks → paired viable counts and intact-peptide measurements → blinded interpretation → candidate/carrier reconsideration**. This is a planning sequence, not evidence that any step succeeded.

**Experimental unit and repeats.** Use independently prepared milk test units within independent runs; repeated plates, wells, injections or readings from one preparation are technical repeats, not additional biological n. A practical pilot proposal is three independent runs, with all three peptides and matched controls represented within each run. This is a new planning recommendation, not an adopted powered design. Record milk lot and composition, preparation day, peptide lot, container, measured stock concentration and temperature history. Treat run or milk lot as a block; report individual run results and uncertainty rather than pooled technical replicates alone.

**Core preservation comparison.** Compare each selected peptide with vehicle-matched and untreated milk at the researcher-specified 4 °C. Primary measurement is the viable-count trajectory, in log10 CFU/mL, using the lab's approved strain-specific enumeration SOP. Include background milk without added target, recovery controls and validated antimicrobial carryover controls so continued inhibition during enumeration does not masquerade as killing in milk. Peptide-only/matrix blanks are needed for any optical secondary readout; milk turbidity cannot stand in for viable counts. A laboratory-validated positive assay control must be identified before execution; no published peptide is nominated or assumed active here. A scrambled sequence is not required and has not been generated.

**Analytical comparison.** For each peptide establish matrix-matched calibration, blank-milk interference, pre-extraction versus post-extraction spike recovery, ion-suppression/enhancement checks, carryover and quantitative limits. Use HPLC for chromatographic behaviour and LC-MS for compatible intact identity and calibrated concentration. An intact-mass match alone cannot resolve all isomers or establish all-L stereochemistry. Validate sample handling and storage. Matched microbiology and chemistry samples must share exposure history. Call the result 'extractable intact peptide' unless fractionation and recovery establish an accessible fraction; do not label total recovery as free or active peptide.

**Interpretation fixed before viewing results.** Advance only when assay controls and analytical acceptance checks pass and a predeclared, practically relevant suppression relative to vehicle is reproducible across independent runs. The minimum effect, primary time point and uncertainty rule must be specified locally before unblinding. Without them, report estimates and uncertainty, not a pass/fail. Report values below the viable-count or analytical quantification limits as censored bounds, not zero. If controls fail, repeat or repair the method rather than rank candidates.

**Schedule and readiness.** First reconcile lots and content; then qualify extraction and analytical readouts; then run the paired milk pilot; finally review results against predeclared criteria. Calendar dates depend on synthesis lead time and method qualification. Concentrations, top dose, sample volume, vehicle, strain accession, starting population, storage sampling days and enumeration details remain explicit protocol fields for local sign-off. No MIC determination is specified in this packet: a future broth MIC arm requires its own recorded method, medium, inoculum and reading time and must not be called a milk shelf-life result.

## 9. What would change the conclusion, limitations and open items

A reduction in viable counts alongside valid carryover controls supports preservation feasibility, not necessarily a killing mechanism. Recoverable intact peptide with weak activity leaves binding, inaccessible exposure, antagonism and assay effects in play. Lower intact recovery alone cannot distinguish extraction failure, adsorption, fat partitioning or degradation; validated recovery, fractionation or fragment evidence is needed. These observations—not a generic charge or exposure score—would determine whether to investigate a carrier or redesign a molecule.

This is the completed computational and literature-based bench-planning deliverable. It is not a signed execution protocol: the operational fields identified above remain unresolved. There are no measured candidate efficacy, safety or sensory results. Laboratory access is confirmed, but quantitative methods are not yet qualified. No human/animal testing, tasting, consumption, food addition for sale or regulatory suitability is authorised. No order has been placed. A separate safety and food-regulatory assessment is required before any food-use claim. The researcher retains the selected panel and can revise it after measured findings; the present report does not certify the peptides.

## Research handoff · review status

This is a proposed review packet, not an experimentally validated design or approved protocol.

| Check | Record status | Responsible role |
| --- | --- | --- |
| candidate\_scope | recorded | researcher |
| candidate\_identity | recorded | software |
| predictive\_evidence | open | software |
| molecular\_form | recorded | researcher |
| production\_route | recorded | researcher |
| formulation | recorded | researcher |
| experiment\_brief | recorded | researcher |

**Purpose：** Research-use feasibility comparison for spoilage control in pasteurised whole milk at 4 °C; a reviewable bench-planning packet, not a signed executable SOP or food-use approval.

**Candidates：** AMP-fab578-003, AMP-fab578-007, AMP-fab578-012

**Proposed molecular form：** Researcher-chosen unmodified linear all-L peptides with free N and C termini, zero cysteine. Counterion, water content, measured peptide content and lot purity must be documented; free termini do not imply a counterion-free powder.

**Proposed formulation/comparison：** Researcher-chosen direct addition after pasteurisation into whole milk stored at 4 °C; no carrier in round one. Liposomes and gels remain deferred comparisons, not selected routes.

### Proposed comparison 1 · Can each peptide be identified and quantitatively recovered from the intended milk?

- Comparison：Each selected peptide lot versus its recorded product identity and quantitative reference; extracted milk spikes versus solvent standards and post-extraction spikes.
- Controls：Solvent blank; Blank-milk extract; Pre-extraction spike; Post-extraction spike; Analytical carryover blank; Independent calibration and check samples
- Readout：HPLC chromatographic profile; LC-MS intact molecular identity; calibrated intact-peptide concentration and extraction recovery.
- Decision criteria and interpretation：Identity and quantification must be defensible before activity comparisons. Low signal may reflect extraction loss or ion suppression, not degradation. Extractable intact amount is not automatically the biologically accessible fraction.
- Conditions to confirm：Validated extraction and chromatographic method; Calibration material and measured peptide content; Mass accuracy and identity acceptance criteria; Recovery, precision, matrix-effect and quantification-limit acceptance criteria

### Proposed comparison 2 · Does direct addition suppress the target spoilage organism in pasteurised whole milk at 4 °C?

- Comparison：Separate whole-milk preparations receiving 003, 007 or 012 versus matched vehicle and untreated controls at 4 °C, with matched analytical samples.
- Controls：Untreated milk with target organism; Vehicle-matched milk with target organism; Milk background without added target organism; Peptide-only matrix blanks for optical interference; Validated recovery and antimicrobial carryover controls; Laboratory-validated positive assay control, identity to be specified before execution
- Readout：Viable-count trajectory in log10 CFU/mL, paired with calibrated intact-peptide recovery and recorded milk pH/physical appearance.
- Decision criteria and interpretation：Compare viable-count trajectories in log10 CFU/mL with the contemporaneous vehicle control. Reproducible suppression with valid controls supports feasibility, not food-use safety. Invalid carryover or recovery makes the activity comparison uninterpretable.
- Conditions to confirm：P. fluorescens strain accession and local approved handling SOP; Peptide concentration range and vehicle; Sample volume and container; Starting population and enumeration method; Storage sampling schedule and primary endpoint; Minimum practically relevant effect and statistical analysis

### Proposed comparison 3 · If activity changes in milk, what explanations can the available measurements distinguish?

- Comparison：Activity and intact-peptide measurements before and after matrix exposure, with analytical and biological recovery checks; use a matrix-free activity comparator only under separately specified conditions.
- Controls：Matrix-matched untreated control; Fresh peptide reference within the same assay; Extraction blank; Spike recovery; Residual antimicrobial carryover check; Vehicle and optical/background controls
- Readout：Paired biological activity and calibrated intact-peptide concentration, with exploratory fragment observations reported separately.
- Decision criteria and interpretation：Decreased activity with intact peptide recovered leaves binding, inaccessible exposure and assay effects unresolved. Decreased intact recovery is compatible with extraction loss, adsorption, partitioning or degradation; it does not identify one mechanism. Fragment evidence and validated mass balance can narrow explanations.
- Conditions to confirm：Exposure and sampling times; Matrix-free comparator conditions; Validated fractionation if accessible exposure is to be claimed; Criteria for reassessing carriers

- Strain accession, assay concentrations, stock vehicle, sample volumes and storage sampling schedule remain unset. · researcher · Approve these in a local protocol before work begins; do not use the earlier budgeting examples as adopted conditions.

- Milk extraction, calibration and matrix effects are not yet validated. · wetlab · Establish and document analytical acceptance criteria and recovery before interpreting loss of peptide.

- Minimum practically relevant preservation effect and primary endpoint are not specified. · researcher · Predeclare endpoint, effect threshold and analysis before unblinding the comparison.

- New peptide safety, sensory compatibility and food-use suitability remain unestablished. · researcher · Keep samples research-only and define a separate safety/regulatory programme before any consumption or food-use claim.


## Testing conditions · where routine susceptibility testing differs

9 places where routine susceptibility testing gives a cationic peptide the wrong answer. Each row says what the routine method does, what to do instead, and how far off the number is if nothing changes.

These conditions are right for a cationic peptide and they are not CLSI or EUCAST. A number read this way cannot be compared with a clinical breakpoint, or with most published MICs, which are measured in cation-adjusted Mueller-Hinton at 100% inhibition. If you will need that comparison -- for a reviewer, a collaborator, or a clinical microbiologist -- run a second plate under CLSI conditions alongside this one and report both, rather than converting between them afterwards.

| Item | Applies to | Routine | For a peptide | Cost of leaving it |
| --- | --- | --- | --- | --- |
| Disk diffusion | determining an MIC or MBC | Zone of inhibition on agar | Do not use it. Use broth microdilution. | Cationic peptide binds the anionic components of agar and is neutralised, so disk diffusion significantly under-estimates activity or masks it completely. |
| Growth medium | determining an MIC or MBC | Mueller-Hinton broth (MHB) | RPMI-1640, or MHB passed through an anion exchange column | MHB carries 17.5 g/L casein acid hydrolysate whose anionic amino acids precipitate cationic peptides. MICs measured in standard MHB have come out 3 to >20-fold higher than in the same broth after anion exchange. |
| Endpoint | determining an MIC or MBC | MIC at 100% growth inhibition | MIC50 — the concentration giving ≥50% reduction in growth | The Hancock method uses MIC50 as the appropriate endpoint for peptides; demanding complete inhibition reads an active peptide as inactive. |
| Bicarbonate | determining an MIC or MBC | Not added | Supplement the broth with 25 mM (2.1 g/L) | Human blood carries 24.90 ± 1.79 mM bicarbonate, and adding it enhanced the membrane-permeabilising activity of AMPs including LL-37 and α-defensin. Testing without it understates what happens physiologically. |
| Strains tested | any claim that a peptide works against a species | One laboratory type strain, often unnamed in the write-up | Name the strain with its collection number, and test several strains of the species plus clinical isolates before the number is called an MIC against that species. Run a reference peptide on the same plate. | A number from one type strain is a number about that strain. Clinical isolates of the same species differ in surface charge, LPS modification and efflux, which is where cationic peptides lose activity, so a single-strain MIC can be the most flattering one in the species and there is no way to tell from the plate. |
| Inoculum density | any assay read out on live bacteria | A fixed 5 × 10⁵ CFU/mL, treated as a detail | Hold it constant, report it with every number, and read it at more than one density when comparing candidates | The concentration needed to inhibit growth varies by more than 100-fold across initial cell density. The effect was significant for densities ABOVE the standard inoculum of 5 × 10⁵ cells/mL, while below it the active concentrations stayed essentially constant in the micromolar range -- so the thing to avoid is drifting above standard, not reducing below it. Two labs reporting different numbers for the same peptide may only be reporting different inocula. |
| Labware and diluent | any work that touches the peptide | Polystyrene plates, plain buffer as diluent | Polypropylene or Sigmacote-treated glass; dilute in 0.01% acetic acid with 0.2% bovine serum albumin; avoid cellulose acetate filters, whose negatively charged membrane absorbs peptide. Polysorbate-80 can enhance activity synergistically, so if it is used it has to be tested per peptide rather than assumed inert. | At typical assay concentrations 90% or more of a cationic peptide can be lost to the walls of glass or polypropylene containers. The plate then holds less peptide than the label says and the MIC comes out high for a handling reason, not a biological one. The most cationic candidate here carries a net charge of about 6.8, so this row is doing more work for this batch than for a neutral peptide. |
| Salt | any activity measurement in matrix-like conditions | One salt concentration, whatever the medium happens to contain | A panel: 0, 75 and 150 mM NaCl | Concentrations above 50 mM significantly reduce the efficacy of many cationic peptides, and salt sensitivity is peptide-specific within a family. A single point cannot tell a salt-tolerant candidate from a salt-sensitive one. Milk (mastitis, dairy) sits at about 63 mM, so include that point as well as the panel. |
| pH | any activity measurement in matrix-like conditions | pH 7.2–7.4 | The pH of the site the peptide is for | AMP activity is strongly pH-dependent: LL-37 killed 81% of C. albicans at pH 4.5 against 40% at pH 7.2. Sites differ widely -- skin 4.0-5.9, chronic wounds 7.15-8.9, phagosomes 5.0, infected urine up to 9.0 -- so a single physiological pH answers for none of them. Milk (mastitis, dairy) is at ~6.7; test there, not only at 7.4. |

These conditions come from the AMP susceptibility-testing standardization literature, not from results in this research.


## Chemical synthesis handoff · proposed

![Chemical synthesis handoff](figures/research_681b96128436464eabb4.svg)



## Production route and order form

**Chemical synthesis** · This is the route chosen in this research.

10 fields on a synthesis order form, filled in for a first antibacterial screen. Two of them -- net peptide content and the certificate of analysis -- are usually not asked about and decide whether the MIC means anything.


### What molecule is this

Decided before anything else: every charge, mass and pI reported for these candidates assumes the answer, and so does the resin the vendor starts on.

| Form field | What to enter | Why | Cost of the default |
| --- | --- | --- | --- |
| N-terminal / C-terminal modification | AMP-fab578-003: N free_n_terminus, C free_c_terminus; AMP-fab578-007: N free_n_terminus, C free_c_terminus; AMP-fab578-012: N free_n_terminus, C free_c_terminus | Mass, charge and pI must describe the recorded molecular form. Amidation changes the mass and terminal charge; sequence-only activity models do not establish its effects. | Capping is not a finishing touch: amidation raises net charge, and both amidation and acetylation change activity and protease resistance in a sequence-dependent direction. A change requires a matching molecular-form evaluation before ordering. |

### What goes on the order

The first row is the one a vendor will not raise unprompted; the rest are the fields their form actually asks for.

| Form field | What to enter | Why | Cost of the default |
| --- | --- | --- | --- |
| Purity | ≥ 95 % by analytical RP-HPLC | The standard grade for quantitative biological work; below it the remaining fraction is unidentified and can be active or toxic on its own. | A crude or desalted peptide can give an MIC that belongs to a deletion sequence or a synthesis by-product rather than to the sequence you designed. |
| Salt form / counter-ion | Acetate salt, with TFA removed and the residual TFA QUANTIFIED on the certificate of analysis -- and the same salt form for every candidate in the comparison | Peptides come off preparative HPLC as trifluoroacetate salts, and residual TFA has been reported to affect antimicrobial susceptibility and cytotoxicity readings. Acetate is the routine counter-ion for biological assays. Holding it constant matters just as much: counter-ion effects on activity are peptide-specific and do not follow a consistent pattern, so two candidates in different salt forms are not comparable to each other. | A TFA salt can depress bacterial growth on its own, which reads as peptide activity. Mixed salt forms across a batch make a ranking that is partly a ranking of counter-ions. Note as well that acetate itself has been reported to contribute to hemolysis, so the salt form belongs in the methods section either way. On price: LifeTein's FAQ states that salt conversion incurs 20-30 % higher costs due to peptide loss during purification and additional reagents, in its own words -- a vendor price list, not a general fact. And the other side of it, in the vendors' own words: for most assays the peptide is diluted far enough that residual TFA causes no problem and removal is rarely necessary. Antimicrobial susceptibility is one of the reported exceptions, which is why it is specified here -- not a charge to add to every order. |
| Net peptide content | Request the measured net peptide content (amino-acid analysis) on the certificate of analysis -- do not accept gross weight alone | Actual peptide = gross weight x net peptide content x HPLC purity. The rest is counter-ions and bound water. For a multiply charged cationic peptide delivered as a TFA salt the non-peptide fraction is measured at 25-40 % (Sikora et al. 2018, five AMPs), and TFA alone was measured at 33.3 +/- 0.8 % of the salt by HPLC-ELSD (Erckes et al. 2025) -- that paper also found synthetic peptides carry MORE TFA than their charge stoichiometry predicts, so arithmetic from the charge is an upper bound on the peptide fraction. GenScript's own service page states a wider range for TFA, 10-45 %, which is vendor documentation rather than a measurement; the 45 % end has no independent corroboration this audit could find. | Weighing by gross mass overstates every concentration on the plate, so the MIC comes out lower than it is -- by up to about two-fold -- and nothing on the plate shows it. This is the most common way a first MIC is quietly wrong. |
| Quantity | About 6.7 mg gross per candidate -- 20.1 mg for 3 candidates | Sized from the plate rather than from habit, and grossed up by the two factors the form does not ask about. The wells themselves only consume about 0.23 mg -- that figure is correct and it is NOT what to order, because you cannot accurately weigh a fraction of a milligram and you cannot pipette a stock you did not make. What has to be weighed and dissolved is what sets the order. Antibacterial MIC against 1 organism at 128 ug/mL (3.84 mg), each as a 10x stock of 1 mL x 3 replicate sets, divided by a net peptide content of 0.6 and a purity of 0.95. This figure does NOT cover: any organism beyond the 1 it is sized for -- each further one adds about 6.8 mg per candidate; a haemolysis arm (its plates run to a higher top concentration, about 200 ug/mL, which would add about 10.6 mg per candidate); a mammalian cytotoxicity arm -- no quantity is offered for it because this repository has no measured top concentration to size it from, so take that number from your own protocol and add it. | Ordering the smallest listed quantity is the usual economy and the usual reason a repeat or a hemolysis control cannot be run without reordering, which costs far more than the extra milligrams. |
| QC documents | Certificate of analysis with the mass-spectrometry result and the analytical HPLC trace | Mass spectrometry confirms it is the sequence you ordered; the HPLC trace shows what the stated purity is purity of. | Without them an unexpected result cannot be separated into 'the peptide is inactive' and 'this is not the peptide I designed', and that question cannot be answered later from a vial of powder. |
| Lead time, and whether this is a difficult synthesis | Ask for the quoted lead time per candidate and whether any is flagged as a difficult synthesis before the order goes in, not after | Routine synthesis of a short peptide is quoted at about 2-3 weeks; a difficult sequence or a high purification grade can run to about 6 weeks. On-resin aggregation is what makes a chain difficult to assemble, and it tracks COMPOSITION rather than order -- shuffling a sequence leaves it essentially unchanged -- with the beta-branched aliphatics (Ile, Val) and Ser/Thr promoting it while Phe, Tyr and Arg are among the residues that reduce it most. So the cationic, amphipathic character that makes an antimicrobial peptide work is not itself the synthetic liability; for an AMP the sequence-readable liabilities are aspartimide at Asp-X and racemisation at Cys and His, both listed separately on this form. | A batch ordered on the assumption of three weeks, with one candidate quietly taking six, arrives split: the comparison is then run in two halves on different days, which is the one thing a within-batch comparison cannot absorb. Ask for the flag up front and either wait for the whole set or drop that candidate deliberately. |
| Why gross weight is not a shared error across this batch | Request a measured net peptide content for EACH candidate. Across this batch the theoretical peptide fraction spans 5.9 %, because every basic residue brings a counter-ion with it | Counter-ion mass scales with charge, so the most cationic candidate has the least peptide per milligram. Weigh the batch by gross mass and that candidate is dosed lowest, so its MIC reads lowest -- and it wins the comparison partly on counter-ion mass. Antimicrobial-peptide design rewards net charge, so this bias points the same way as the prediction and will not look like an artefact. basic-site counts and molecular weights of this batch | The candidate the model ranked first is the candidate most over-credited on the plate, so the wet-lab result appears to confirm the model for a reason that has nothing to do with the peptide. |

### The day it arrives, before the first plate

What happens on the plate is a separate decision with its own card -- the assay conditions -- and is not restated here.

| Form field | What to enter | Why | Cost of the default |
| --- | --- | --- | --- |
| How the concentration will be established | 3 of 3 of these sequences have no Trp and no Tyr, so A280 cannot be used on them at all. Ask for a measured net peptide content (quantitative amino-acid analysis) on the certificate, and state in the methods which basis the concentrations are on | A280 needs an aromatic residue. Many antimicrobial peptides are Lys/Arg/Leu-rich with none, and a researcher who planned to verify the vial by absorbance finds that out after buying instrument time. Trp and Tyr counts per sequence | Without a measured net peptide content and without A280, the only basis left is gross weight -- which is the error this form exists to prevent. |
| Format and storage | Lyophilised powder, shipped at ambient, stored at -20 °C desiccated; weigh and dissolve once, then freeze single-use aliquots | A cationic peptide adsorbs to surfaces and is lost over repeated freeze-thaw, and every loss reads as reduced activity. | A stock thawed for every plate drifts downward in concentration across the experiment, so later plates give higher MICs than earlier ones for no biological reason. |

The quantity is sized from the top assay concentration assuming a net peptide content of 0.6 and a purity of 0.95. Once the certificate arrives, three numbers follow from the measured value, not one: the quantity, the volume the vial is dissolved in, and the top well.

**Acceptance checklist · LKKIIKAGKKLG**

| Ask for | Bar | This candidate | Vendor's answer |
| --- | --- | --- | --- |
| Analytical HPLC purity, with the trace | >= 95 % |  | [    ] |
| Chiral purity, and no pre-activation during coupling | < 1.0 % D-isomer |  | [    ] |
| MEASURED net peptide content by quantitative amino-acid analysis | a measured number, not a nominal one | theory says at most 78 % as the acetate; the stock volume above assumes that times 95 % purity | [    ] |
| Residual counter-ion QUANTIFIED on the certificate | a number, by 19F NMR or HPLC-ELSD |  | [    ] |
| Mass-spectrometry result, with the LC-MS trace | matches the expected mass | expected average mass 1296.69 Da | [    ] |

The basis for each bar, and what taking the vendor's default costs, is on the chemical-synthesis design card in the interface.

**Acceptance checklist · NIKALKDLGAIPVAKVKKK**

| Ask for | Bar | This candidate | Vendor's answer |
| --- | --- | --- | --- |
| Analytical HPLC purity, with the trace | >= 95 % |  | [    ] |
| Chiral purity, and no pre-activation during coupling | < 1.0 % D-isomer |  | [    ] |
| MEASURED net peptide content by quantitative amino-acid analysis | a measured number, not a nominal one | theory says at most 83 % as the acetate; the stock volume above assumes that times 95 % purity | [    ] |
| Residual counter-ion QUANTIFIED on the certificate | a number, by 19F NMR or HPLC-ELSD |  | [    ] |
| Mass-spectrometry result, with the LC-MS trace | matches the expected mass | expected average mass 2034.53 Da | [    ] |

The basis for each bar, and what taking the vendor's default costs, is on the chemical-synthesis design card in the interface.

**Acceptance checklist · LKGIFKNAVKKV**

| Ask for | Bar | This candidate | Vendor's answer |
| --- | --- | --- | --- |
| Analytical HPLC purity, with the trace | >= 95 % |  | [    ] |
| Chiral purity, and no pre-activation during coupling | < 1.0 % D-isomer |  | [    ] |
| MEASURED net peptide content by quantitative amino-acid analysis | a measured number, not a nominal one | theory says at most 82 % as the acetate; the stock volume above assumes that times 95 % purity | [    ] |
| Residual counter-ion QUANTIFIED on the certificate | a number, by 19F NMR or HPLC-ELSD |  | [    ] |
| Mass-spectrometry result, with the LC-MS trace | matches the expected mass | expected average mass 1344.69 Da | [    ] |

The basis for each bar, and what taking the vendor's default costs, is on the chemical-synthesis design card in the interface.


---

## Appendix · saved records

Everything below is generated from saved results rather than written for this report: candidate tables, per-candidate evidence, the decision record, sources, sequence maps and provenance. The argument ends here.


### Candidate review choices

Choices below are explicit report entries. Entries without a linked researcher decision remain proposals; missing entries are not inferred from conversation history.

| Candidate | Review choice | Reason |
| --- | --- | --- |
| AMP-fab578-003 | Selected · proposed | Explicitly retained by the researcher in msg_dd8d11f4234748cc9abd. A 12-residue, formal-charge +5 composition contrast; not a model-ranked lead. Reconsider after verified identity, measured milk performance and safety evidence. |
| AMP-fab578-007 | Selected · proposed | Explicitly retained by the researcher in msg_dd8d11f4234748cc9abd. A 19-residue, formal-charge +5 comparison to the shorter selected molecules; multiple properties vary, so this cannot isolate a length effect. Reconsider after measured activity, recovery and safety. |
| AMP-fab578-012 | Selected · proposed | Explicitly retained by the researcher in msg_dd8d11f4234748cc9abd. A 12-residue, formal-charge +4 composition contrast. Inclusion is not evidence of lower toxicity or better milk performance; revise from measured results. |

The other 13 candidate(s) in this batch carry no review choice in this report: AMP-fab578-001, AMP-fab578-002, AMP-fab578-004, AMP-fab578-005, AMP-fab578-006, AMP-fab578-008, AMP-fab578-009, AMP-fab578-010, AMP-fab578-011, AMP-fab578-013, AMP-fab578-014, AMP-fab578-015, AMP-fab578-016. They were neither selected nor ruled out here.


### Focused candidate evidence · saved results

| Candidate | Predictive model results | Risk signals / evidence gaps |
| --- | --- | --- |
| AMP-fab578-003 | predicted MIC uM · mic_random_forest_baseline: 9.620 (exploratory baseline, validation incomplete); HC50 (µM) · hc50_random_forest_baseline: 282.549 (exploratory baseline, validation incomplete); IC50 (µM) · cytotoxicity_ic50_random_forest_baseline: 26.205 (exploratory baseline, validation incomplete); predicted percent hemolysis by concentration · hemolysis_percent_random_forest_baseline: at_25_uM: 13.520, at_50_uM: 13.520, at_100_uM: 14.120 (exploratory baseline, validation incomplete); predicted MIC uM · mic_gram_negative_random_forest_baseline: 10.477 (exploratory baseline, validation incomplete); HC50 (µM) · hemopi2_hc50_external: 281.050 (exploratory baseline, validation incomplete); AMP probability (Macrel) · macrel_amp_classifier_external: amp_probability: 0.901, is_amp: yes, amp_family: CLP, hemolytic_probability: 1.000, hemolysis_note: Macrel's own hemolysis call, a classification score and not an HC50. It is a second published opinion beside HemoPI2's concentration; neither converts into the other. (exploratory baseline, validation incomplete) | Salt robustness remains an evidence gap.; Model disagreement is high for at least one safety-related task.; Measured hemolysis or cytotoxicity evidence is not attached to this candidate.; Salt-condition activity is not validated by this evaluation.; Formulation compatibility remains a context review, not performance evidence.; Resolve model disagreement with measured safety evidence before shortlist confidence is raised. |
| AMP-fab578-007 | predicted MIC uM · mic_random_forest_baseline: 6.657 (exploratory baseline, validation incomplete); HC50 (µM) · hc50_random_forest_baseline: 70.285 (exploratory baseline, validation incomplete); IC50 (µM) · cytotoxicity_ic50_random_forest_baseline: 16.978 (exploratory baseline, validation incomplete); predicted percent hemolysis by concentration · hemolysis_percent_random_forest_baseline: at_25_uM: 20.380, at_50_uM: 20.380, at_100_uM: 20.380 (exploratory baseline, validation incomplete); predicted MIC uM · mic_gram_negative_random_forest_baseline: 14.035 (exploratory baseline, validation incomplete); HC50 (µM) · hemopi2_hc50_external: 161.380 (exploratory baseline, validation incomplete); AMP probability (Macrel) · macrel_amp_classifier_external: amp_probability: 0.406, is_amp: no, amp_family: CLP, hemolytic_probability: 0.683, hemolysis_note: Macrel's own hemolysis call, a classification score and not an HC50. It is a second published opinion beside HemoPI2's concentration; neither converts into the other. (exploratory baseline, validation incomplete) | Salt robustness remains an evidence gap.; Model disagreement is high for at least one safety-related task.; Measured hemolysis or cytotoxicity evidence is not attached to this candidate.; Salt-condition activity is not validated by this evaluation.; Formulation compatibility remains a context review, not performance evidence.; Resolve model disagreement with measured safety evidence before shortlist confidence is raised.; Deamidation review (positions 1): Asn or Gln present.; Asp isomerization review (positions 7): Asp residues present. |
| AMP-fab578-012 | predicted MIC uM · mic_random_forest_baseline: 14.403 (exploratory baseline, validation incomplete); HC50 (µM) · hc50_random_forest_baseline: 200.879 (exploratory baseline, validation incomplete); IC50 (µM) · cytotoxicity_ic50_random_forest_baseline: 21.937 (exploratory baseline, validation incomplete); predicted percent hemolysis by concentration · hemolysis_percent_random_forest_baseline: at_25_uM: 20.580, at_50_uM: 20.580, at_100_uM: 20.580 (exploratory baseline, validation incomplete); predicted MIC uM · mic_gram_negative_random_forest_baseline: 19.292 (exploratory baseline, validation incomplete); HC50 (µM) · hemopi2_hc50_external: 195.886 (exploratory baseline, validation incomplete); AMP probability (Macrel) · macrel_amp_classifier_external: amp_probability: 0.713, is_amp: yes, amp_family: CLP, hemolytic_probability: 0.960, hemolysis_note: Macrel's own hemolysis call, a classification score and not an HC50. It is a second published opinion beside HemoPI2's concentration; neither converts into the other. (exploratory baseline, validation incomplete) | Salt robustness remains an evidence gap.; Model disagreement is high for at least one safety-related task.; Measured hemolysis or cytotoxicity evidence is not attached to this candidate.; Salt-condition activity is not validated by this evaluation.; Formulation compatibility remains a context review, not performance evidence.; Resolve model disagreement with measured safety evidence before shortlist confidence is raised.; Deamidation review (positions 7): Asn or Gln present. |

These are stored computational results and heuristics, not measurements or a validated ranking. The original generated sequences remain available in the attached candidate CSV; model-context redaction does not make the sequences missing.


### Candidate properties · calculated

![Candidate design space](figures/research_3a3a0af3afe44c00b80a.svg)

| Candidate | Length (aa) | Charge | pH | Average mass (Da) | Local nearest identity (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| AMP-fab578-003 | 12 | 4.76 | 7.0 | 1296.69 | 58.3 |
| AMP-fab578-007 | 19 | 4.76 | 7.0 | 2034.53 | 45.0 |
| AMP-fab578-012 | 12 | 3.76 | 7.0 | 1344.69 | 50.0 |

All values above are calculated descriptors, not measurements. Mass and charge use each candidate's recorded molecular form; unspecified termini default to free termini. Sequence-only models do not establish the activity of a modified molecule. Full methods and limitations are in the saved candidate dossiers.


### Multi-axis comparison

| Candidate | Length (aa) | Net charge | Alpha moment | GRAVY | Aliphatic index | K/R sites (trypsin-like) | Elastase sites (neutrophil) | e280 | Neighbour measured MIC (uM) | Predicted MIC (uM) | Lysis % at 50 uM | HC50/MIC | IC50/MIC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| AMP-fab578-003 | 12 | 4.76 | 0.83 | -0.16 | 138.3 | 5 | 4 | 0 | 1.42 | 10.48 | 13.5 | 26.97 | 2.50 |
| AMP-fab578-007 | 19 | 4.76 | 0.44 | -0.10 | 128.4 | 5 | 7 | 0 | 0.19 | 14.03 | 20.4 | 5.01 | 1.21 |
| AMP-fab578-012 | 12 | 3.76 | 0.55 | 0.15 | 121.7 | 4 | 4 | 0 | 8.00 | 19.29 | 20.6 | 10.41 | 1.14 |

Columns run from measured readings and exact counts through calculated values and heuristics to model predictions; a measured reading supersedes any computed value for the same endpoint. Predicted MIC depends on medium, inoculum, plate material and reading rule and is not comparable between laboratories, so it is one axis here rather than the ranking. An e280 of 0 means no Trp/Tyr/Cys, so A280 cannot quantify the peptide; weigh it out or use amino-acid analysis instead.


### Predicted selectivity margin

| Candidate | Predicted MIC (µM) | Predicted HC50 (µM) | HC50 / MIC |
| --- | ---: | ---: | ---: |
| AMP-fab578-003 | 10.48 | 282.55 | 26.97 |
| AMP-fab578-012 | 19.29 | 200.88 | 10.41 |
| AMP-fab578-007 | 14.03 | 70.29 | 5.01 |

Highest ratio in this batch: 26.97. Ratios at or above 1: 16 of 16.

A ratio below 1 means these models expect red-cell lysis at a lower concentration than growth inhibition. Both values are exploratory predictions, not measurements.
The MIC column comes from mic_gram_negative_random_forest_baseline. The hemolysis side comes from hc50_random_forest_baseline, whose held-out rank correlation is 0.433: it orders candidates better than chance, but its absolute concentrations are not what an assay would return (median error about 2-fold). Use it to order and compare candidates; do not quote a µM figure from it as a measured HC50.


### Reference peptide · published measurements

**Human beta-defensin 2 (hBD-2; Defensin, beta 2; Beta-defensin 4A; Human, mammals, animals)** · GIGDPVTCLKSGAICHPVFCPRRYKQIGTCGLPGTKCCKKP

| Axis | Reference | This batch | What the two numbers are |
| --- | ---: | ---: | --- |
| Length (aa) | 41 | 12–19 | both calculated from sequence; directly comparable |
| Cysteines | 6 | 0 | the reference is cross-linked through those cysteines (disulfide or thioether bridges) and this batch has none; they are not the same class of molecule |
| Net charge (pH 7.4) | 5.43 | 3.76–4.76 | both calculated from sequence; directly comparable |
| GRAVY | -0.102 | -0.158 to 0.150 | both calculated from sequence; directly comparable |
| Lowest MIC (µM) | 1.080 (Streptococcus mutans) · 27 records / 17 organisms | 10.48–19.29 | measured on the left, model-predicted on the right; not the same scale |
| HC50 (µM) | Not available | 70.29–282.55 | measured on the left, model-predicted on the right; not the same scale |
| Selectivity (HC50/MIC) | Not available | 5.01–26.97 | measured on the left, model-predicted on the right; not the same scale |

Measured MIC by organism (partial): Candida albicans 1.061 µM; Streptococcus mutans 1.080 µM; Candida tropicalis 1.570 µM; F. nucleatum 1.890 µM. The table's lowest MIC is the minimum across every organism tested, which is not necessarily the one for your pathogen.

Reported molecular form includes: Unknown modification: Contains three disulfide bonds 8-37, 15-30, 20-38.; disulfide; L. Measurements may belong to the modified molecule, while the calculated values above assume the plain sequence.

Measured values are dataset-reported and pooled across laboratories: assay medium, inoculum, red-cell source and reading rules differ between the underlying studies. A measured value and a predicted value are not on the same scale -- read the reference as the anchor the predictions should be judged against, not as another row of output.

Catalog record: explorer:87f9c8c41b5ca74f:AMPILOT-04134
**Amphiphatic peptide CT2 (VmCT2; Non-disulfide-bridged peptide 5.14, NDBP-5.14; Arthropods, animal** · FLSTLWNAAKSIF

| Axis | Reference | This batch | What the two numbers are |
| --- | ---: | ---: | --- |
| Length (aa) | 13 | 12–19 | both calculated from sequence; directly comparable |
| Cysteines | 0 | 0 | both counted from sequence |
| Net charge (pH 7.4) | 0.56 | 3.76–4.76 | both calculated from sequence; directly comparable |
| GRAVY | 0.823 | -0.158 to 0.150 | both calculated from sequence; directly comparable |
| Lowest MIC (µM) | 10.000 (Pseudomonas aeruginosa) · 17 records / 7 organisms | 10.48–19.29 | measured on the left, model-predicted on the right; not the same scale |
| HC50 (µM) | Not available | 70.29–282.55 | measured on the left, model-predicted on the right; not the same scale |
| Selectivity (HC50/MIC) | Not available | 5.01–26.97 | measured on the left, model-predicted on the right; not the same scale |

Measured MIC by organism (partial): Pseudomonas aeruginosa 10.000 µM; Staphylococcus typhi 10.000 µM; Staphylococcus aureus 10.000 µM; Salmonella typhimurium 10.000 µM. The table's lowest MIC is the minimum across every organism tested, which is not necessarily the one for your pathogen.

Reported molecular form includes: C-Terminus: AMD; C-Terminal; L; C-term: AMD. Measurements may belong to the modified molecule, while the calculated values above assume the plain sequence.

Measured values are dataset-reported and pooled across laboratories: assay medium, inoculum, red-cell source and reading rules differ between the underlying studies. A measured value and a predicted value are not on the same scale -- read the reference as the anchor the predictions should be judged against, not as another row of output.

Catalog record: explorer:87f9c8c41b5ca74f:AMPILOT-03179


### Dose feasibility and in-vivo liabilities · computed

Arithmetic and sequence counts, not a prediction of outcome. The first answers whether the concentration the MIC implies can be reached in a product at all; the second lists which of this class's documented in-vivo failure modes the sequence already carries.

| Candidate | MIC (µg/mL) | That MIC is | Loading for 10x MIC | Liabilities already carried |
| --- | ---: | --- | ---: | --- |
| AMP-fab578-003 | 13.59 | predicted | 0.0136 % | fast renal clearance (1296.7 Da), serum protease sites (5), wound protease sites (4) |
| AMP-fab578-007 | 28.55 | predicted | 0.0286 % | fast renal clearance (2034.5 Da), serum protease sites (5), wound protease sites (7), narrow selectivity window (5.01 ×) |
| AMP-fab578-012 | 25.94 | predicted | 0.0259 % | fast renal clearance (1344.7 Da), serum protease sites (4), wound protease sites (4) |

Anchor: the only topical antimicrobial peptide to reach phase 3, pexiganan cream, was loaded at 0.8 % against a measured MIC of 16 µg/mL for Staphylococcus aureus -- about 500x the MIC in the product -- and still did not separate from its own vehicle. **Reaching the concentration is necessary and nowhere near sufficient**: matrix protein binding, adsorption, proteolysis and diffusion all take from it, and the exposure review estimates those separately.
The liabilities are this class's documented in-vivo failure modes -- renal clearance, serum and wound proteases, albumin binding, the selectivity window -- counted from the sequence: **questions to answer before animal work, not a verdict**. Pharmacokinetics, half-life, tolerated dose and in-vivo efficacy are not computed anywhere here.


### Researcher decision record

No choices have been recorded through the decision controls. Explicit choices made in conversation should be stated above; unresolved choices remain open.


### Open questions

- Whole-milk efficacy, safety, sensory compatibility and food-use suitability remain unestablished.
- Validated peptide extraction recovery, matrix effects and calibration in milk remain to be established.
- Strain accession, concentration range, stock vehicle, sample volumes and storage sampling schedule remain unset.

### Source notes

- [Suppression of Listeria monocytogenes Scott A in Fluid Milk by Free and Liposome-Entrapped Nisin.](<https://pubmed.ncbi.nlm.nih.gov/26783171/>) · abstract. Full text, experimental conditions, and original data have not been verified.
    - Scope · This is about Listeria (Gram-positive), and the target here is Gram-negative. The two envelopes differ in exactly the way a membrane-active peptide notices: its conclusions may carry across, its numbers do not.
- [Antimicrobial peptides selected through deep learning can be utilized for the control of Pseudomonas fluorescens in milk.](<https://europepmc.org/article/MED/42531902>) · abstract. Full text, experimental conditions, and original data have not been verified.
- [Casein and Casein-Derived Peptides: Antibacterial Activities and Applications in Health and Food Systems](<https://doi.org/10.3390/nu17101615>) · excerpt. Imported source excerpt; publication type, methods and results must be checked in context. Similarity is not independent validation.
    - Scope · This source names no specific organism. It may still hold, but what it supports is not a number on any particular organism.
- [Antimicrobial activity of nanoliposomes co-encapsulating nisin and garlic extract against Gram-positive and Gram-negative bacteria in milk](<https://europepmc.org/article/AGR/IND605316970>) · abstract. Full text, experimental conditions, and original data have not been verified.
- [Enriching antimicrobial peptides from milk hydrolysates using pectin/alginate food-gels](<https://doi.org/10.1016/j.foodchem.2021.129220>) · excerpt. Imported source excerpt; publication type, methods and results must be checked in context. Similarity is not independent validation.
    - Scope · This source names no specific organism. It may still hold, but what it supports is not a number on any particular organism.


### Analysis provenance

- Candidate evaluation · pH 7 · version 1 · research_b81b6f0e303b449986c2
- Formulation review · Evidence-grounded comparison for researcher-selected 003, 007 and… · version 1 · research_7e41d841b7334f679747

## Document review record

**Draft · not yet reviewed.** 

Review of this saved document and available research context; not experimental validation or approval to build.
