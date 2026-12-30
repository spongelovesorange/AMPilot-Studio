> Research decisions changed after this document was saved. Review before use.

# Research discussion report: surface-retained peptide coatings for hand-washed polypropylene dry-food containers

*Research design draft · proposed work, not experimental validation. Editable with the researcher.*

## Objective and constraints

Develop a research-only, surface-retained antibacterial coating for reusable polypropylene containers holding flour, cereal or another starchy low-moisture food. The researcher selected bacterial targeting, pair AMP-0199f8-001 + AMP-0199f8-004 for exploratory chemical-synthesis planning, retention on the container, and hand washing. Species/strain, actual food and storage exposure, acceptable migration, equipment and washing parameters remain unset.

| Constraint | Status and consequence |
|---|---|
| Four short C-terminally amidated peptides | Four replacements evaluated; all 12 residues, cysteine-free, free N-termini |
| Length 12–20; formal charge +3 to +6 including amidation | Independently checked generation requirements; not biological activity gates |
| Two peptides for synthesis planning | 001 + 004 adopted; no order placed |
| Peptide remains on container | Intended requirement; zero migration not demonstrated |
| Reuse by hand washing | Detergent, heat, abrasion and cycle count unset |
| Research-only | No food-contact clearance, consumer-use or efficacy claim |

This report completes the requested discussion deliverable, not an executable validated coating design.

## Design rationale

The positive-charge window implements a cationic design hypothesis. Neither the window nor C-terminal amidation establishes antibacterial activity. The 12–20-residue window leaves more sequence space than an ultrashort design, but all returned candidates lie at its lower bound. The pair provides a broad composition/charge comparison, not a controlled causal test of charge alone.

Retention favors investigating tethered concepts rather than deliberate-release formulations. Tethering changes molecular presentation and may change activity. The inspected 2009 primary abstract reports lower activity for resin-bound KLAL/MK5E than soluble forms and decreasing activity with shorter spacers; it does not establish a universal optimal spacer or a PP-container recipe. [Immobilization study](<https://europepmc.org/article/MED/19104020>).

## Generation and screening

The original exploratory batch is retained as superseded history: three of four had negative calculated charge despite positive-charge conditioning. The researcher requested four replacements. The replacement generation enforced length 12–20, formal charge +3 to +6 with amidation included, and zero cysteine. Four of four passed the independent sequence-level checks, with formal charges +3, +3, +3 and +4. These are not a measured activity or safety screen.

Calculated charge at pH 7.4 is a different quantity from formal charge. No biological pass threshold has been established. No generation or reevaluation was performed to prepare this report.

## Candidate characterisation and evidence hierarchy

| Candidate | Length | Formal charge | Calculated charge, pH 7.4 | Hydrophobic residues | GRAVY | Alpha-helix moment proxy |
|---|---:|---:|---:|---:|---:|---:|
| AMP-0199f8-001 | 12 | +3 | +2.55 | 7/12 | 0.042 | 0.314 |
| AMP-0199f8-002 | 12 | +3 | +2.61 | 5/12 | −1.525 | 0.420 |
| AMP-0199f8-003 | 12 | +3 | +2.55 | 6/12 | −0.717 | 0.581 |
| AMP-0199f8-004 | 12 | +4 | +3.59 | 5/12 | −1.417 | 0.329 |

Counts are exact; charges and hydropathy are calculations. The moment assumes an alpha helix, not a measured structure. Hydrophobic fraction alone is not amphipathicity. All lack cysteine/disulfide constraints. Handling heuristics include aggregation descriptors 0.258, 0.342, 0.225 and 0.200 respectively, not measured solubility or synthesis yield. All have nonzero calculated A280 extinction coefficients, but coating backgrounds and recovery preclude assuming A280 directly measures intact surface peptide.

001 and 004 have oxidation/deamidation review flags; 002 has oxidation flags; 003 has oxidation/Asp flags. Trypsin-like site counts are sequence heuristics and do not establish the relevant degradation process in dry flour or during washing. Database neighbor counts are 0, 3, 0 and 3; the neighbors were not inspected here and supply no transferable activity claim. No hit does not establish global novelty.

All four have negative exploratory Macrel AMP calls. This is contrary model evidence, not measured inactivity. Predicted MICs span only 10.6 µM against held-out MAE 20.7 µM (R² 0.048; rank correlation 0.463); they did not determine selection. Safety outputs disagree and do not certify food-contact safety. Full endpoint outputs and paired ratios remain in the linked evaluation, not a safety ranking. Models do not encode amidation or dry-surface conditions.

## Selection and grounds

001 + 004 is the researcher's recorded exploratory choice. 001 has 7/12 hydrophobic residues and a four-residue hydrophobic run; 004 has 5/12 and higher calculated charge. Because residue identity and several descriptors change together, different outcomes cannot be attributed solely to charge or hydrophobicity.

002 and 003 are deferred within the two-peptide comparison, not proven inferior. 002 offers a different aromatic/handling contrast; 003 offers a similar-charge contrast with 001 and a different calculated helical-moment proxy. Measured activity, analytical recovery or surface performance could reopen either. View all four verified sequences.

## Production route and molecular identity

The planning route is solid-phase chemical synthesis for the two short C-terminal amides; no plasmid is needed. The previously returned synthesis form proposed ≥95% analytical HPLC purity, matched acetate salts, quantified residual TFA, measured net peptide content and HPLC/LC-MS documentation. These are proposed procurement/QC specifications, not an order or delivered product.

Conceptual synthesis handoff: verified local sequence → amidated peptide synthesis → purification and counterion/content documentation → identity/QC → free-peptide baseline → separately chosen attachment chemistry. Gross powder mass is not net peptide mass. Identity, purity, net peptide content and counterion/residual solvent records must accompany concentration assignment.

For 001, corrected neutral average mass is 1396.63444 Da and monoisotopic mass 1395.766306 Da; for 004, 1691.98012 Da and 1690.932083 Da. These assume free N-termini/C-terminal amides and exclude counterions/adducts. Do not use historical model mass features as QC targets. Neutral monoisotopic mass is not an LC-MS m/z without charge/adduct specification. Legacy predictions were not revalidated by the mass display correction.

The free-peptide form is not yet the immobilized product: N-terminal coupling removes its free-N state; C-terminal amides are not free carboxyl handles; both candidates lack cysteine. Added cysteine, handles or linkers require explicit agreement and new identity/QC accounting.

## Coating concepts, tradeoffs and contrary evidence

| Proposed concept | Relevant evidence | Fit, difference and next discriminating evidence |
|---|---|---|
| Activated PP with covalent peptide tethering | Cecropin A modified surgical PP mesh in a primary study | Direct substrate-family lead, but mesh/medical aqueous exposure differs from molded food-container PP. Measure retained intact peptide, eluate and intact-surface activity after washing. |
| Polydopamine-assisted attachment | KR-12 immobilized on PEEK implants with PDA | Attachment-platform analogy only; PEEK, KR-12 and implant use differ. Test PP adhesion, peptide accessibility and migration before giving it priority. |
| Peptide-grafted polymer interlayer | Dhvar-5-grafted chitosan coating precedent | Polymer-tethering analogy; different peptide, chemistry and carrier. Confirm layer retention and use carrier-only controls to separate contributions. |

Conceptual architectures, not recipes: **PP → activation → tether/spacer → peptide**; **PP → PDA interlayer → peptide**; **PP → anchored polymer interlayer → grafted peptide**. No linker, coupling site or loading is selected. Investigate the first concept initially for alignment with retention, not superior efficacy or durability. There was no matched comparison of these three routes in the bounded search.

The cecropin A study reported approximately 30% release from its surgical PP mesh after 30 days and approximately 11% from its ePTFE prosthesis; incubation details are not supplied in the inspected release passage. These values concern those formulations, not expected kinetics for this project. The same paper also studied puromycin, an aminonucleoside rather than an AMP; its outcomes must not be assigned to cecropin A. This is concrete limiting evidence against equating covalent attachment with zero migration. [Polymeric biomaterials study](<https://europepmc.org/article/MED/38580807>).

The PDA/PEEK evidence is a narrow primary-report excerpt, not verified preparation methods or food-contact compatibility. [KR-12/PDA on PEEK](<https://pubmed.ncbi.nlm.nih.gov/33103697/>). The Dhvar-5/chitosan evidence is likewise an excerpt and does not establish hand-washing or dry-food performance. [Dhvar-5-grafted chitosan](<https://pubmed.ncbi.nlm.nih.gov/30528610/>). An inspected chitosan/MSI-78(4–20) passage uses cysteine-modified derivatives and a crosslinker, so it cannot be copied onto these cysteine-free peptides without changing molecular form. [AMP–chitosan study](<https://doi.org/10.3390/molecules25133046>).

## Proposed experiment plan and interpretation rules

This is a proposed comparison framework, not a finalized protocol or calendar. Work is ordered by interpretable outputs rather than assumed durations: product identity/content → free-peptide baseline → attachment feasibility → hand-washing/fouling comparison → migration and mechanism review. Target strain and analytical capability must be resolved before execution.

The experimental unit for the surface pilot is an independently prepared coating batch, with coupons nested within it. Repeated wells or microscope fields from one coupon are technical repeats, not independent preparations. A provisional pilot could span three independent coating preparations and separate assay runs; this is a planning suggestion, not a power calculation. Randomize coupon allocation and retain preparation/run identifiers.

Free-peptide comparison: use a documented broth microdilution method. Medium, inoculum, plate material, incubation/reading time and concentration range are explicitly unset until the target is known; no numeric MIC protocol is finalized here. Include growth/vehicle, sterility, an appropriate positive assay control, optical blanks and transfer-recovery checks. A scrambled sequence is not required for these quantitative controls and none has been generated.

Surface comparison after a route is chosen: untreated PP, identical activation/interlayer without peptide, 001 coating and 004 coating, before and after a specified hand-washing exposure. Add clean-versus-starchy-contact comparisons while recording moisture/contact conditions. Measure adhesion, retained intact peptide, accessible exposure where possible, attached population/viability and chemistry plus activity of eluates. Nominal loading, retained amount, released amount and biologically available exposure are distinct.

Fewer attached CFU may mean reduced attachment rather than killing. To distinguish them, normalize a viability/killing readout to the attached population and check recovery and antimicrobial carryover. An inactive rinse alone does not prove contact killing. Lower activity with unchanged recoverable peptide can reflect accessibility, modification, fouling or assay effects; it does not by itself justify thinning a coating. Lower activity and lower recovery likewise require identity, release and assay checks before assigning degradation.

Stop interpretation when blanks, recovery or carryover controls fail. Advance feasibility only when chemical retention and activity can both be interpreted relative to matched surface controls; numerical criteria must be prespecified rather than invented from these predictions. HPLC/LC-MS, surface analysis and population-normalized viability are dependencies to confirm, not assumed equipment.

## What would change the recommendation

Reopen the pair if actual free-peptide activity, content/recovery or surface feasibility does not support the intended comparison. Reprioritize a coating if it retains intact, accessible peptide and activity across the defined wash/fouling comparison while competing concepts fail under matched conditions. Conversely, measurable migration or persistent inactive surface presentation would weaken its fit even if the nominal loading is high.

Retention without activity is not success; antibacterial activity driven by released peptide does not meet a surface-retention objective without explicit reassessment. Food-contact safety and migration acceptance require their own review and cannot be inferred from hemolysis predictions or medical-material precedents.

## Limitations and unresolved items

No candidate has measured activity, toxicity, dry-food performance or washing durability here. The report preserves the adopted pair but does not finalize a coating chemistry, authorize synthesis spending, or certify food use. Bacterial target, actual food/moisture exposure, hand-washing parameters, analytical access, attachment identity and migration criteria remain open.

Only the relevant inspected passages support the coating discussion: one primary full-text excerpt set, a primary abstract and narrow primary/imported excerpts. Search hits, carrier counts and multiple records from one paper are not independent supporting experiments. No systematic review or global absence claim is made.

The saved formulation analysis includes automated aqueous-food/matrix heuristics. Its assumed protein, salt and protease environments and candidate rankings are not applicable measurements of this starchy dry-food setting and are explicitly not used in this report's recommendation. Any appended automated labels must be read under this exclusion.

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

**Purpose：** Research-only discussion handoff for hand-washed reusable polypropylene containers holding starchy dry food; not a finalized wetlab protocol or food-contact product.

**Candidates：** AMP-0199f8-001, AMP-0199f8-004

**Proposed molecular form：** Selected free-peptide planning forms: cysteine-free 12-residue peptides, free N-terminus and C-terminal amide. Immobilized forms remain undefined. N-terminal attachment consumes the free N-terminus; adding a handle/linker changes the molecule and requires a new explicit choice. C-terminal amide is not a free carboxyl coupling handle.

**Proposed formulation/comparison：** Three unadopted concepts: activated PP with covalent tethering; polydopamine-assisted attachment; peptide-grafted polymer interlayer. Investigate covalent tethering first for fit to retention, not demonstrated superiority. No preparation recipe or surface loading selected.

### Proposed comparison 1 · Do the synthesized amidated free peptides have measurable activity under an interpretable baseline assay?

- Comparison：Proposed free-peptide baseline for 001 and 004 using the same confirmed bacterial strain and assay conditions.
- Controls：Growth and matched vehicle controls; Sterility control; An appropriate assay positive control, identity to be selected with the strain; Peptide-only optical-interference blanks; Peptide recovery through the assay transfer steps
- Readout：Growth inhibition endpoint with actual medium, inoculum, time and concentration units recorded; independent identity/content and recovery checks.
- Decision criteria and interpretation：Establish whether the actual products show measurable activity before interpreting surface results. No activity without confirmed identity and recovery is not a sequence-specific failure.
- Conditions to confirm：Bacterial species and strain; Broth microdilution method and compatible medium; Inoculum, incubation and reading time; Concentration range, plate material and endpoint rule; Independent assay runs and available analytical access

### Proposed comparison 2 · Does a surface-retained coating retain peptide and interpretable activity after hand washing and starch fouling?

- Comparison：After a coating route and coupling chemistry are chosen, compare untreated PP, treated/interlayer-only PP, 001 coating and 004 coating before versus after defined hand-washing exposure; compare clean and starchy-food-fouled surfaces.
- Controls：Untreated polypropylene; Identical surface activation/interlayer without peptide; Wash-exposed controls without peptide; Matched recovery controls; Carryover/neutralization controls for microbiological recovery; Matrix and optical blanks; Paired eluate chemistry and activity measurements
- Readout：Coating integrity/adhesion; retained intact peptide per surface area; accessible peptide where measurable; attached population and viability; peptide quantity, identity and activity in wash/contact eluates.
- Decision criteria and interpretation：Retained peptide, accessible exposure and activity must be interpreted separately. Lower recovered attached CFU can reflect reduced attachment. A killing claim requires viability normalized to attached population and matched recovery/carryover controls. Loss of activity alone does not establish degradation, poor retention or an excessive coating barrier.
- Conditions to confirm：Coating route, linker and coupling site; Detergent, temperature, manual abrasion and wash-cycle count; Surface area, measured loading and peptide accessibility; Dry-food identity, water activity/humidity and contact duration; Microbial strain and laboratory containment; Prespecified feasibility and migration acceptance criteria
- Basis (check transferability): [Source 1](<https://europepmc.org/article/MED/38580807>), [Source 2](<https://europepmc.org/article/MED/19104020>)

- Bacterial species, strain and assay capability are unresolved. · researcher · Researcher and wetlab define target and feasible readouts before execution.

- No coating route, coupling site or linker adopted. · researcher · Discuss chemistry and molecular-form consequences before commissioning immobilization derivatives.

- Hand-washing exposure and acceptable migration remain quantitatively undefined. · researcher · Specify intended detergent, temperature, abrasion, cycle count and assessment criteria before durability testing.

- Analytical access for peptide identity, content, retained amount and eluates is unconfirmed. · wetlab · Confirm in-house access or external analytical service; do not equate optical signal with intact peptide.

- Activity, food-contact safety and repeat-use durability remain unmeasured. · wetlab · Treat all results here as a discussion packet, not authorization for food use or an experimental success claim.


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
| Labware and diluent | any work that touches the peptide | Polystyrene plates, plain buffer as diluent | Polypropylene or Sigmacote-treated glass; dilute in 0.01% acetic acid with 0.2% bovine serum albumin; avoid cellulose acetate filters, whose negatively charged membrane absorbs peptide. Polysorbate-80 can enhance activity synergistically, so if it is used it has to be tested per peptide rather than assumed inert. | At typical assay concentrations 90% or more of a cationic peptide can be lost to the walls of glass or polypropylene containers. The plate then holds less peptide than the label says and the MIC comes out high for a handling reason, not a biological one. The most cationic candidate here carries a net charge of about 3.6, so this row is doing more work for this batch than for a neutral peptide. |
| Salt | any activity measurement in matrix-like conditions | One salt concentration, whatever the medium happens to contain | A panel: 0, 75 and 150 mM NaCl | Concentrations above 50 mM significantly reduce the efficacy of many cationic peptides, and salt sensitivity is peptide-specific within a family. A single point cannot tell a salt-tolerant candidate from a salt-sensitive one. Food matrix (biopreservation) sits at about 100 mM, so include that point as well as the panel. |
| pH | any activity measurement in matrix-like conditions | pH 7.2–7.4 | The pH of the site the peptide is for | AMP activity is strongly pH-dependent: LL-37 killed 81% of C. albicans at pH 4.5 against 40% at pH 7.2. Sites differ widely -- skin 4.0-5.9, chronic wounds 7.15-8.9, phagosomes 5.0, infected urine up to 9.0 -- so a single physiological pH answers for none of them. |

These conditions come from the AMP susceptibility-testing standardization literature, not from results in this research.


## Chemical synthesis handoff · proposed

![Chemical synthesis handoff](figures/research_852d2d7e4ac34f3ea7a2.svg)



## Production route and order form

**Chemical synthesis** · This is the route chosen in this research.

9 fields on a synthesis order form, filled in for a first antibacterial screen. Two of them -- net peptide content and the certificate of analysis -- are usually not asked about and decide whether the MIC means anything.


### What molecule is this

Decided before anything else: every charge, mass and pI reported for these candidates assumes the answer, and so does the resin the vendor starts on.

| Form field | What to enter | Why | Cost of the default |
| --- | --- | --- | --- |
| N-terminal / C-terminal modification | AMP-0199f8-001: N free_n_terminus, C c_terminal_amide; AMP-0199f8-004: N free_n_terminus, C c_terminal_amide | Mass, charge and pI must describe the recorded molecular form. Amidation changes the mass and terminal charge; sequence-only activity models do not establish its effects. | Capping is not a finishing touch: amidation raises net charge, and both amidation and acetylation change activity and protease resistance in a sequence-dependent direction. A change requires a matching molecular-form evaluation before ordering. |

### What goes on the order

The first row is the one a vendor will not raise unprompted; the rest are the fields their form actually asks for.

| Form field | What to enter | Why | Cost of the default |
| --- | --- | --- | --- |
| Notes to the vendor, for these sequences | Racemisation: this batch contains Cys or His, which racemise during activation. Ask for no pre-activation, a chiral-purity statement on the certificate, and < 1.0 % D-isomer as the bar / Cleavage: Met, Trp or Cys are present, so the cleavage cocktail needs scavengers -- Reagent K (82.5 % TFA / 5 % phenol / 5 % water / 5 % thioanisole / 2.5 % ethanedithiol) is the published composition for this residue set | These are readable from the sequence before the order is placed, and a vendor will not raise them unprompted -- the certificate of analysis arrives weeks later and a researcher cannot tell an aspartimide by-product from a low yield. the one-letter sequences of this batch | An unflagged difficult motif comes back as a low yield, a re-synthesis charge, or a peptide that passes a purity specification while carrying a by-product the certificate does not rule out -- the RING-OPENED aspartimide products are ISOBARIC with the target, so for those the mass spectrum matches too. The aspartimide itself and the piperidides do shift the mass, which is why the value of this very row says to ask for the LC-MS trace by name. And it is not only a yield loss: Cebrian, Domingo & Reig, Synthesis of peptide sequences related to thrombospondin: factors affecting aspartimide by-product formation, J Pept Res 62:238-244 (2003), DOI 10.1046/j.1399-3011.2003.00093.x, report that for their Asp-Gly thrombospondin fragments "the aspartimide containing sequence resulted to be more active than the linear one" -- so the contamination is not only a yield loss: an assay can return a real result that belongs to a different molecule |
| Purity | ≥ 95 % by analytical RP-HPLC | The standard grade for quantitative biological work; below it the remaining fraction is unidentified and can be active or toxic on its own. | A crude or desalted peptide can give an MIC that belongs to a deletion sequence or a synthesis by-product rather than to the sequence you designed. |
| Salt form / counter-ion | Acetate salt, with TFA removed and the residual TFA QUANTIFIED on the certificate of analysis -- and the same salt form for every candidate in the comparison | Peptides come off preparative HPLC as trifluoroacetate salts, and residual TFA has been reported to affect antimicrobial susceptibility and cytotoxicity readings. Acetate is the routine counter-ion for biological assays. Holding it constant matters just as much: counter-ion effects on activity are peptide-specific and do not follow a consistent pattern, so two candidates in different salt forms are not comparable to each other. | A TFA salt can depress bacterial growth on its own, which reads as peptide activity. Mixed salt forms across a batch make a ranking that is partly a ranking of counter-ions. Note as well that acetate itself has been reported to contribute to hemolysis, so the salt form belongs in the methods section either way. On price: LifeTein's FAQ states that salt conversion incurs 20-30 % higher costs due to peptide loss during purification and additional reagents, in its own words -- a vendor price list, not a general fact. And the other side of it, in the vendors' own words: for most assays the peptide is diluted far enough that residual TFA causes no problem and removal is rarely necessary. Antimicrobial susceptibility is one of the reported exceptions, which is why it is specified here -- not a charge to add to every order. |
| Net peptide content | Request the measured net peptide content (amino-acid analysis) on the certificate of analysis -- do not accept gross weight alone | Actual peptide = gross weight x net peptide content x HPLC purity. The rest is counter-ions and bound water. For a multiply charged cationic peptide delivered as a TFA salt the non-peptide fraction is measured at 25-40 % (Sikora et al. 2018, five AMPs), and TFA alone was measured at 33.3 +/- 0.8 % of the salt by HPLC-ELSD (Erckes et al. 2025) -- that paper also found synthetic peptides carry MORE TFA than their charge stoichiometry predicts, so arithmetic from the charge is an upper bound on the peptide fraction. GenScript's own service page states a wider range for TFA, 10-45 %, which is vendor documentation rather than a measurement; the 45 % end has no independent corroboration this audit could find. | Weighing by gross mass overstates every concentration on the plate, so the MIC comes out lower than it is -- by up to about two-fold -- and nothing on the plate shows it. This is the most common way a first MIC is quietly wrong. |
| Quantity | About 6.7 mg gross per candidate -- 13.4 mg for 2 candidates | Sized from the plate rather than from habit, and grossed up by the two factors the form does not ask about. The wells themselves only consume about 0.23 mg -- that figure is correct and it is NOT what to order, because you cannot accurately weigh a fraction of a milligram and you cannot pipette a stock you did not make. What has to be weighed and dissolved is what sets the order. Antibacterial MIC against 1 organism at 128 ug/mL (3.84 mg), each as a 10x stock of 1 mL x 3 replicate sets, divided by a net peptide content of 0.6 and a purity of 0.95. This figure does NOT cover: any organism beyond the 1 it is sized for -- each further one adds about 6.8 mg per candidate; a haemolysis arm (its plates run to a higher top concentration, about 200 ug/mL, which would add about 10.6 mg per candidate); a mammalian cytotoxicity arm -- no quantity is offered for it because this repository has no measured top concentration to size it from, so take that number from your own protocol and add it. | Ordering the smallest listed quantity is the usual economy and the usual reason a repeat or a hemolysis control cannot be run without reordering, which costs far more than the extra milligrams. |
| QC documents | Certificate of analysis with the mass-spectrometry result and the analytical HPLC trace | Mass spectrometry confirms it is the sequence you ordered; the HPLC trace shows what the stated purity is purity of. | Without them an unexpected result cannot be separated into 'the peptide is inactive' and 'this is not the peptide I designed', and that question cannot be answered later from a vial of powder. |
| Lead time, and whether this is a difficult synthesis | Ask for the quoted lead time per candidate and whether any is flagged as a difficult synthesis before the order goes in, not after | Routine synthesis of a short peptide is quoted at about 2-3 weeks; a difficult sequence or a high purification grade can run to about 6 weeks. On-resin aggregation is what makes a chain difficult to assemble, and it tracks COMPOSITION rather than order -- shuffling a sequence leaves it essentially unchanged -- with the beta-branched aliphatics (Ile, Val) and Ser/Thr promoting it while Phe, Tyr and Arg are among the residues that reduce it most. So the cationic, amphipathic character that makes an antimicrobial peptide work is not itself the synthetic liability; for an AMP the sequence-readable liabilities are aspartimide at Asp-X and racemisation at Cys and His, both listed separately on this form. | A batch ordered on the assumption of three weeks, with one candidate quietly taking six, arrives split: the comparison is then run in two halves on different days, which is the one thing a within-batch comparison cannot absorb. Ask for the flag up front and either wait for the whole set or drop that candidate deliberately. |

### The day it arrives, before the first plate

What happens on the plate is a separate decision with its own card -- the assay conditions -- and is not restated here.

| Form field | What to enter | Why | Cost of the default |
| --- | --- | --- | --- |
| Format and storage | Lyophilised powder, shipped at ambient, stored at -20 °C desiccated; weigh and dissolve once, then freeze single-use aliquots | A cationic peptide adsorbs to surfaces and is lost over repeated freeze-thaw, and every loss reads as reduced activity. | A stock thawed for every plate drifts downward in concentration across the experiment, so later plates give higher MICs than earlier ones for no biological reason. |

The quantity is sized from the top assay concentration assuming a net peptide content of 0.6 and a purity of 0.95. Once the certificate arrives, three numbers follow from the measured value, not one: the quantity, the volume the vial is dissolved in, and the top well.

**Acceptance checklist · GANITAKFVYWK**

| Ask for | Bar | This candidate | Vendor's answer |
| --- | --- | --- | --- |
| Analytical HPLC purity, with the trace | >= 95 % |  | [    ] |
| Chiral purity, and no pre-activation during coupling | < 1.0 % D-isomer |  | [    ] |
| MEASURED net peptide content by quantitative amino-acid analysis | a measured number, not a nominal one | theory says at most 89 % as the acetate; the stock volume above assumes that times 95 % purity | [    ] |
| Residual counter-ion QUANTIFIED on the certificate | a number, by 19F NMR or HPLC-ELSD |  | [    ] |
| Mass-spectrometry result, with the LC-MS trace | matches the expected mass | expected average mass 1396.63 Da | [    ] |

The basis for each bar, and what taking the vendor's default costs, is on the chemical-synthesis design card in the interface.

**Acceptance checklist · LTNLWRKRWPHW**

| Ask for | Bar | This candidate | Vendor's answer |
| --- | --- | --- | --- |
| Analytical HPLC purity, with the trace | >= 95 % |  | [    ] |
| Chiral purity, and no pre-activation during coupling | < 1.0 % D-isomer |  | [    ] |
| MEASURED net peptide content by quantitative amino-acid analysis | a measured number, not a nominal one | theory says at most 85 % as the acetate; the stock volume above assumes that times 95 % purity | [    ] |
| Residual counter-ion QUANTIFIED on the certificate | a number, by 19F NMR or HPLC-ELSD |  | [    ] |
| Mass-spectrometry result, with the LC-MS trace | matches the expected mass | expected average mass 1691.98 Da | [    ] |

The basis for each bar, and what taking the vendor's default costs, is on the chemical-synthesis design card in the interface.


---

## Appendix · saved records

Everything below is generated from saved results rather than written for this report: candidate tables, per-candidate evidence, the decision record, sources, sequence maps and provenance. The argument ends here.


### Candidate review choices

Choices below are explicit report entries. Entries without a linked researcher decision remain proposals; missing entries are not inferred from conversation history.

| Candidate | Review choice | Reason |
| --- | --- | --- |
| AMP-0199f8-001 | Selected · decision linked | Adopted exploratory pair member: 12 residues, 7/12 hydrophobic residues and calculated charge +2.55 at pH 7.4. Broad composition/charge contrast with 004, not a potency or safety ranking. Measured inactivity, poor recovery or unacceptable migration would reopen inclusion. |
| AMP-0199f8-002 | Deferred · proposed | Deferred within the two-peptide budget, not rejected for measured safety or efficacy. Has 5/12 hydrophobic residues, calculated charge +2.61 and aggregation heuristic 0.342. Measured activity/handling or a revised comparison objective could restore it. |
| AMP-0199f8-003 | Deferred · proposed | Deferred because researcher chose 001 + 004 rather than the similar-charge 001 + 003 contrast. Alpha-helical hydrophobic-moment proxy 0.581 assumes a helix and does not establish a fold. Measured performance or a request to compare similar-charge peptides could restore it. |
| AMP-0199f8-004 | Selected · decision linked | Adopted exploratory pair member: 12 residues, 5/12 hydrophobic residues and calculated charge +3.59 at pH 7.4. Three trypsin-like sites are heuristic, not dry-food stability evidence. Measured inactivity, poor recovery or unacceptable migration would reopen inclusion. |


### Focused candidate evidence · saved results

| Candidate | Predictive model results | Risk signals / evidence gaps |
| --- | --- | --- |
| AMP-0199f8-001 | predicted MIC uM · mic_random_forest_baseline: 16.751 (exploratory baseline, validation incomplete); HC50 (µM) · hc50_random_forest_baseline: 151.410 (exploratory baseline, validation incomplete); IC50 (µM) · cytotoxicity_ic50_random_forest_baseline: 104.675 (exploratory baseline, validation incomplete); predicted percent hemolysis by concentration · hemolysis_percent_random_forest_baseline: at_25_uM: 12.500, at_50_uM: 12.500, at_100_uM: 16.300 (exploratory baseline, validation incomplete); HC50 (µM) · hemopi2_hc50_external: 142.572 (exploratory baseline, validation incomplete); AMP probability (Macrel) · macrel_amp_classifier_external: amp_probability: 0.297, is_amp: no, amp_family: CLP, hemolytic_probability: 0.762, hemolysis_note: Macrel's own hemolysis call, a classification score and not an HC50. It is a second published opinion beside HemoPI2's concentration; neither converts into the other. (exploratory baseline, validation incomplete) | Salt robustness remains an evidence gap.; Model disagreement is high for at least one safety-related task.; Measured hemolysis or cytotoxicity evidence is not attached to this candidate.; Salt-condition activity is not validated by this evaluation.; Formulation compatibility remains a context review, not performance evidence.; Resolve model disagreement with measured safety evidence before shortlist confidence is raised.; Oxidation-sensitive residue review (positions 11): Met, Trp, or Cys present.; Deamidation review (positions 3): Asn or Gln present. |
| AMP-0199f8-002 | predicted MIC uM · mic_random_forest_baseline: 7.142 (exploratory baseline, validation incomplete); HC50 (µM) · hc50_random_forest_baseline: 214.136 (exploratory baseline, validation incomplete); IC50 (µM) · cytotoxicity_ic50_random_forest_baseline: 17.322 (exploratory baseline, validation incomplete); predicted percent hemolysis by concentration · hemolysis_percent_random_forest_baseline: at_25_uM: 37.500, at_50_uM: 37.500, at_100_uM: 37.500 (exploratory baseline, validation incomplete); HC50 (µM) · hemopi2_hc50_external: 151.652 (exploratory baseline, validation incomplete); AMP probability (Macrel) · macrel_amp_classifier_external: amp_probability: 0.446, is_amp: no, amp_family: CLP, hemolytic_probability: 0.327, hemolysis_note: Macrel's own hemolysis call, a classification score and not an HC50. It is a second published opinion beside HemoPI2's concentration; neither converts into the other. (exploratory baseline, validation incomplete) | Salt robustness remains an evidence gap.; Measured hemolysis or cytotoxicity evidence is not attached to this candidate.; Salt-condition activity is not validated by this evaluation.; Formulation compatibility remains a context review, not performance evidence.; Oxidation-sensitive residue review (positions 6, 7, 9): Met, Trp, or Cys present. |
| AMP-0199f8-003 | predicted MIC uM · mic_random_forest_baseline: 17.384 (exploratory baseline, validation incomplete); HC50 (µM) · hc50_random_forest_baseline: 117.007 (exploratory baseline, validation incomplete); IC50 (µM) · cytotoxicity_ic50_random_forest_baseline: 59.919 (exploratory baseline, validation incomplete); predicted percent hemolysis by concentration · hemolysis_percent_random_forest_baseline: at_25_uM: 13.540, at_50_uM: 13.540, at_100_uM: 14.350 (exploratory baseline, validation incomplete); HC50 (µM) · hemopi2_hc50_external: 158.708 (exploratory baseline, validation incomplete); AMP probability (Macrel) · macrel_amp_classifier_external: amp_probability: 0.475, is_amp: no, amp_family: CLP, hemolytic_probability: 0.347, hemolysis_note: Macrel's own hemolysis call, a classification score and not an HC50. It is a second published opinion beside HemoPI2's concentration; neither converts into the other. (exploratory baseline, validation incomplete) | Salt robustness remains an evidence gap.; Measured hemolysis or cytotoxicity evidence is not attached to this candidate.; Salt-condition activity is not validated by this evaluation.; Formulation compatibility remains a context review, not performance evidence.; Oxidation-sensitive residue review (positions 4): Met, Trp, or Cys present.; Asp isomerization review (positions 3): Asp residues present. |
| AMP-0199f8-004 | predicted MIC uM · mic_random_forest_baseline: 6.830 (exploratory baseline, validation incomplete); HC50 (µM) · hc50_random_forest_baseline: 241.236 (exploratory baseline, validation incomplete); IC50 (µM) · cytotoxicity_ic50_random_forest_baseline: 60.503 (exploratory baseline, validation incomplete); predicted percent hemolysis by concentration · hemolysis_percent_random_forest_baseline: at_25_uM: 27.940, at_50_uM: 27.940, at_100_uM: 27.940 (exploratory baseline, validation incomplete); HC50 (µM) · hemopi2_hc50_external: 212.062 (exploratory baseline, validation incomplete); AMP probability (Macrel) · macrel_amp_classifier_external: amp_probability: 0.475, is_amp: no, amp_family: CLP, hemolytic_probability: 0.861, hemolysis_note: Macrel's own hemolysis call, a classification score and not an HC50. It is a second published opinion beside HemoPI2's concentration; neither converts into the other. (exploratory baseline, validation incomplete) | Salt robustness remains an evidence gap.; Model disagreement is high for at least one safety-related task.; Measured hemolysis or cytotoxicity evidence is not attached to this candidate.; Salt-condition activity is not validated by this evaluation.; Formulation compatibility remains a context review, not performance evidence.; Resolve model disagreement with measured safety evidence before shortlist confidence is raised.; Oxidation-sensitive residue review (positions 5, 9, 12): Met, Trp, or Cys present.; Deamidation review (positions 3): Asn or Gln present. |

These are stored computational results and heuristics, not measurements or a validated ranking. The original generated sequences remain available in the attached candidate CSV; model-context redaction does not make the sequences missing.


### Candidate properties · calculated

![Candidate design space](figures/research_79973489294548e3923e.svg)

| Candidate | Length (aa) | Charge | pH | Average mass (Da) | Local nearest identity (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| AMP-0199f8-001 | 12 | 2.55 | 7.4 | 1396.63 | Not available |
| AMP-0199f8-002 | 12 | 2.61 | 7.4 | 1620.90 | 58.3 |
| AMP-0199f8-003 | 12 | 2.55 | 7.4 | 1555.84 | Not available |
| AMP-0199f8-004 | 12 | 3.59 | 7.4 | 1691.98 | 50.0 |

All values above are calculated descriptors, not measurements. Mass and charge use each candidate's recorded molecular form; unspecified termini default to free termini. Sequence-only models do not establish the activity of a modified molecule. Full methods and limitations are in the saved candidate dossiers.


### Multi-axis comparison

| Candidate | Length (aa) | Net charge | Alpha moment | GRAVY | Aliphatic index | K/R sites (trypsin-like) | Elastase sites (neutrophil) | e280 | Neighbour measured MIC (uM) | Neighbour measured HC50 (uM) | Predicted MIC (uM) | Lysis % at 50 uM | HC50/MIC | IC50/MIC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| AMP-0199f8-001 | 12 | 2.55 | 0.31 | 0.04 | 73.3 | 1 | 5 | 6990 | Not available | Not available | 16.75 | 12.5 | 9.04 | 6.25 |
| AMP-0199f8-002 | 12 | 2.61 | 0.42 | -1.52 | 40.8 | 2 | 1 | 16500 | 0.80 | Not available | 7.14 | 37.5 | 29.98 | 2.42 |
| AMP-0199f8-003 | 12 | 2.55 | 0.58 | -0.72 | 56.6 | 2 | 3 | 2980 | Not available | Not available | 17.38 | 13.5 | 6.73 | 3.45 |
| AMP-0199f8-004 | 12 | 3.59 | 0.33 | -1.42 | 65.0 | 3 | 0 | 16500 | 2.12 | 18.05 | 6.83 | 27.9 | 35.32 | 8.86 |

Columns run from measured readings and exact counts through calculated values and heuristics to model predictions; a measured reading supersedes any computed value for the same endpoint. Predicted MIC depends on medium, inoculum, plate material and reading rule and is not comparable between laboratories, so it is one axis here rather than the ranking. An e280 of 0 means no Trp/Tyr/Cys, so A280 cannot quantify the peptide; weigh it out or use amino-acid analysis instead.


### Predicted selectivity margin

| Candidate | Predicted MIC (µM) | Predicted HC50 (µM) | HC50 / MIC |
| --- | ---: | ---: | ---: |
| AMP-0199f8-004 | 6.83 | 241.24 | 35.32 |
| AMP-0199f8-002 | 7.14 | 214.14 | 29.98 |
| AMP-0199f8-001 | 16.75 | 151.41 | 9.04 |
| AMP-0199f8-003 | 17.38 | 117.01 | 6.73 |

Highest ratio in this batch: 35.32. Ratios at or above 1: 4 of 4.

A ratio below 1 means these models expect red-cell lysis at a lower concentration than growth inhibition. Both values are exploratory predictions, not measurements.
The MIC column comes from mic_random_forest_baseline. The hemolysis side comes from hc50_random_forest_baseline, whose held-out rank correlation is 0.433: it orders candidates better than chance, but its absolute concentrations are not what an assay would return (median error about 2-fold). Use it to order and compare candidates; do not quote a µM figure from it as a measured HC50.


### Reference peptide · published measurements

**MK5E** · GIGKFIHAVKKWGKTFIGEIAKS

| Axis | Reference | This batch | What the two numbers are |
| --- | ---: | ---: | --- |
| Length (aa) | 23 | 12 | both calculated from sequence; directly comparable |
| Cysteines | 0 | 0 | both counted from sequence |
| Net charge (pH 7.4) | 3.58 | 2.55–3.59 | both calculated from sequence; directly comparable |
| GRAVY | 0.052 | -1.525 to 0.042 | both calculated from sequence; directly comparable |
| Lowest MIC (µM) | 6.300 (Bacillus subtilis) · 2 records / 2 organisms | 6.83–17.38 | measured on the left, model-predicted on the right; not the same scale |
| HC50 (µM) | Not available | 117.01–241.24 | measured on the left, model-predicted on the right; not the same scale |
| Selectivity (HC50/MIC) | Not available | 6.73–35.32 | measured on the left, model-predicted on the right; not the same scale |

Measured MIC by organism (partial): Bacillus subtilis 6.300 µM; Escherichia coli 6.300 µM. The table's lowest MIC is the minimum across every organism tested, which is not necessarily the one for your pathogen.

Reported molecular form includes: N-Terminus: ACT, C-Terminus: PEG2-AMD; C-term: AMD; C-ter: Amidation; C-ter: Amidation, N-ter: Acetylation. Measurements may belong to the modified molecule, while the calculated values above assume the plain sequence.

Measured values are dataset-reported and pooled across laboratories: assay medium, inoculum, red-cell source and reading rules differ between the underlying studies. A measured value and a predicted value are not on the same scale -- read the reference as the anchor the predictions should be judged against, not as another row of output.

Catalog record: explorer:87f9c8c41b5ca74f:AMPILOT-04163
**Papiliocin, Cecropin** · RWKIFKKIEKVGRNVRDGIIKAGPAVAVVGQAATVVK

| Axis | Reference | This batch | What the two numbers are |
| --- | ---: | ---: | --- |
| Length (aa) | 37 | 12 | both calculated from sequence; directly comparable |
| Cysteines | 0 | 0 | both counted from sequence |
| Net charge (pH 7.4) | 6.54 | 2.55–3.59 | both calculated from sequence; directly comparable |
| GRAVY | 0.095 | -1.525 to 0.042 | both calculated from sequence; directly comparable |
| Lowest MIC (µM) | 0.500 (Salmonella typhimurium) · 17 records / 7 organisms | 6.83–17.38 | measured on the left, model-predicted on the right; not the same scale |
| HC50 (µM) | Not available | 117.01–241.24 | measured on the left, model-predicted on the right; not the same scale |
| Selectivity (HC50/MIC) | Not available | 6.73–35.32 | measured on the left, model-predicted on the right; not the same scale |

Measured MIC by organism (partial): Escherichia coli 0.250 µM; Salmonella typhimurium 0.500 µM; Acinetobacter baumannii 1.000 µM; Pseudomonas aeruginosa 1.000 µM. The table's lowest MIC is the minimum across every organism tested, which is not necessarily the one for your pathogen.

Reported molecular form includes: C-Terminus: AMD; C-Terminal; C-term: AMD. Measurements may belong to the modified molecule, while the calculated values above assume the plain sequence.

Measured values are dataset-reported and pooled across laboratories: assay medium, inoculum, red-cell source and reading rules differ between the underlying studies. A measured value and a predicted value are not on the same scale -- read the reference as the anchor the predictions should be judged against, not as another row of output.

Catalog record: explorer:87f9c8c41b5ca74f:AMPILOT-13126


### Dose feasibility and in-vivo liabilities · computed

Arithmetic and sequence counts, not a prediction of outcome. The first answers whether the concentration the MIC implies can be reached in a product at all; the second lists which of this class's documented in-vivo failure modes the sequence already carries.

| Candidate | MIC (µg/mL) | That MIC is | Loading for 10x MIC | Liabilities already carried |
| --- | ---: | --- | ---: | --- |
| AMP-0199f8-001 | 23.39 | predicted | 0.0234 % | fast renal clearance (1396.6 Da), serum protease sites (1), wound protease sites (5), narrow selectivity window (9.04 ×) |
| AMP-0199f8-002 | 11.58 | predicted | 0.0116 % | fast renal clearance (1620.9 Da), serum protease sites (2), wound protease sites (1) |
| AMP-0199f8-003 | 27.05 | predicted | 0.0270 % | fast renal clearance (1555.8 Da), serum protease sites (2), wound protease sites (3), narrow selectivity window (6.73 ×) |
| AMP-0199f8-004 | 11.55 | predicted | 0.0116 % | fast renal clearance (1692.0 Da), serum protease sites (3), protein binding (2.7) |

Anchor: the only topical antimicrobial peptide to reach phase 3, pexiganan cream, was loaded at 0.8 % against a measured MIC of 16 µg/mL for Staphylococcus aureus -- about 500x the MIC in the product -- and still did not separate from its own vehicle. **Reaching the concentration is necessary and nowhere near sufficient**: matrix protein binding, adsorption, proteolysis and diffusion all take from it, and the exposure review estimates those separately.
The liabilities are this class's documented in-vivo failure modes -- renal clearance, serum and wound proteases, albumin binding, the selectivity window -- counted from the sequence: **questions to answer before animal work, not a verdict**. Pharmacokinetics, half-life, tolerated dose and in-vivo efficacy are not computed anywhere here.


### Researcher decision record

Researcher records at the time this draft was saved. Explicit choices record design intent, not experimental validation. Legacy question answers retain their original wording and are identified separately; they do not by themselves establish adoption. Long answers are excerpted; the complete originals remain in research history.


#### Replace with charge-constrained candidates

> Replace with charge-constrained candidates

Record: decision_54f6e8fadc6d42a3a023 · saved 2026-11-13T22:58:14.686269+00:00

Original researcher message: msg_755f735e3312471ca38d

#### 001 \+ 004: broader descriptor contrast

> 001 \+ 004: broader descriptor contrast

Record: decision_10030f4a35884e86a836 · saved 2026-11-13T23:06:45.642968+00:00

Original researcher message: msg_405c206e4be1407f9693


### Open questions

- Selected peptides lack measured free or immobilized activity.
- Dry-food activity, migration and repeated hand-washing performance are unmeasured.
- Coupling site and linker-dependent molecular-form changes remain unchosen.

### Source notes

- [Antimicrobial coatings prepared from Dhvar-5-click-grafted chitosan powders.](<https://pubmed.ncbi.nlm.nih.gov/30528610/>) · excerpt. Metadata/abstract-derived evidence only; no executable preparation guidance, operating parameter, or compatibility guarantee.
    - Scope · This source names no specific organism. It may still hold, but what it supports is not a number on any particular organism.
- [KR-12 coating of polyetheretherketone (PEEK) surface via polydopamine improves osteointegration and antibacterial activity in vivo.](<https://pubmed.ncbi.nlm.nih.gov/33103697/>) · excerpt. Metadata/abstract-derived evidence only; no executable preparation guidance, operating parameter, or compatibility guarantee.
    - Scope · This source names no specific organism. It may still hold, but what it supports is not a number on any particular organism.
- [Immobilization reduces the activity of surface-bound cationic antimicrobial peptides with no influence upon the activity spectrum.](<https://europepmc.org/article/MED/19104020>) · abstract. Full text, experimental conditions, and original data have not been verified.
- [Modified polymeric biomaterials with antimicrobial and immunomodulating properties.](<https://europepmc.org/article/MED/38580807>) · full text excerpts. Only the returned passages were reviewed. Numeric conditions describe the published study, not a validated recipe for this project. Figures and supplements were not read. Raw sequence strings stay hidden; molecular identity still requires exact record and chemistry verification.
- [AMP-Chitosan Coating with Bactericidal Activity in the Presence of Human Plasma Proteins](<https://doi.org/10.3390/molecules25133046>) · excerpt. Imported source excerpt; publication type, methods and results must be checked in context. Similarity is not independent validation.
    - Scope · This source names no specific organism. It may still hold, but what it supports is not a number on any particular organism.


### Analysis provenance

- Candidate evaluation · pH 7.4 · version 1 · research_90b21ddd8ec743349b46
- Formulation review · Research-only reusable polypropylene containers holding… · version 1 · research_91034888154540569c15

## Document review record

**Research changes to review.** 1 saved research changes await review. 

Review of this saved document and available research context; not experimental validation or approval to build.

- Saved analysis · Compare short amidated peptides and surface-retained antibacterial coating concepts for hand-washed reusable polypropylene containers holdin — updated (version 11 → 12).
