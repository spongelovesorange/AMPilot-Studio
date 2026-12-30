> Research decisions changed after this document was saved. Review before use.

# Research-only antimicrobial coating concept for reusable polypropylene containers (dry food): AMP-49b611-003 and -004

*Research design draft · proposed work, not experimental validation. Editable with the researcher.*

## 1. Objective and constraints

Research-only concept for a peptide coating on reusable polypropylene (PP) containers that hold dry, low-moisture food. No food-contact, regulatory or consumer-use claim is made.

Gates stated by the researcher: exactly four short peptides with a C-terminal amide; two chosen for chemical synthesis; English illustrated report with coating options, synthesis route and evidence limits. Latest direction: review formulation and carrier evidence for the selected candidates and this application, give two or three comparable routes with the differences that matter, and write them into the handoff.

Still unknown and left open: the target organisms (generator conditioned on 'unknown/broad'), the food and its fat and protein content, the water activity range, the wash regime of the containers, and the laboratory's surface-analysis capability.

Assumption made by the formulation review: a surface-retained coating, with release treated as a measured outcome rather than assumed absent. The researcher has not chosen between retained and releasing; a releasing carrier was not compared.

## 2. Design rationale and what the evidence base does and does not cover

The closest precedent found is plasma-activated PP with covalently bound peptide 1018K6, tested on salmon fillets and fish burgers stored at 4 °C for 7 days and in a Listeria challenge at 5 °C for up to 96 h ([fish packaging study, introduction](<https://doi.org/10.3390/foods11030338>)). Fish is a high-water-activity food. That study does not speak to dry food, and the passages inspected here did not include its numerical outcomes, so no effect size is quoted.

No study of a peptide-coated PP surface in contact with low-moisture food was found in this search. That is a missing comparison, not a negative finding.

A 2026 review on antimicrobial surfaces for reusable food packaging states that chemically modified surfaces show strong antimicrobial efficacy but raise concerns about consumer safety, additive leaching, recycling compatibility and antimicrobial resistance, and that research should move beyond short-term screening to repeated washing, abrasion, food-residue accumulation and ageing ([reusable-packaging review](<https://europepmc.org/article/MED/42700108>)). A 2026 review of high-touch coatings (abstract only) says standard laboratory efficacy tests often miss end-use conditions such as humidity, temperature, contamination level, inoculum volume and repeated touching ([high-touch coatings review](<https://europepmc.org/article/MED/43010157>)). Both are reviews, not tests of these peptides.

The central unresolved mechanistic question is hydration: a surface-bound cationic peptide may need water at the cell-surface interface, and dry food on a dry container may not provide it. None of the sources read tested this.

## 3. Generation and screening

The local TC-SRF generator was asked for 4 candidates. Enforced while decoding: length 12–20, formal net charge +4 to +8 with C-terminal amide, no Cys, no Met, at most 2 Trp. Conditioned only: positive charge, medium hydrophobicity, unknown target. All four returned candidates satisfy the enforced constraints; delivered lengths were 12 and 16 only. This shows admissibility, not activity.

Not decidable by the generator and therefore left as checks or experiments: activity at low water activity, attachment and retention on PP, wash durability, hemolysis or toxicity, protease stability.

## 4. Candidate characterisation (exact and calculated axes first)

| ID | Length | Formal charge | Hydrophobic fraction | Hydrophobic moment (α proxy) | A280 | Trypsin-like sites | Flags |
|---|---|---|---|---|---|---|---|
| 001 | 12 | +4 | 0.17 | 0.17 | none | 4 | Asp-6 |
| 002 | 16 | +6 | 0.44 | 0.47 | 1490 (Tyr) | 5 | Asn/Gln at 5, 16 |
| 003 | 12 | +6 | 0.50 | 0.27 | none | 5 | none |
| 004 | 12 | +4 | 0.50 | 0.50 | 5500 (Trp) | 3 | Trp-4 oxidation, Asp-7 |

Model estimates (not measurements): the MIC model has a held-out rank correlation of 0.46 and a mean absolute error of 20.7 µM; predicted MICs of 4.2–25.9 µM across the batch cannot order these candidates, and the gap between the two lowest (4.9 µM) is smaller than that error. Predicted hemolysis at 100 µM is 10.7–16.9% lysis for all four and does not separate them. Hemolysis and cytotoxicity models have held-out R² of 0.10 and −0.14, so their ordering is not a safety ranking. Macrel AMP probability is 0.22 (001), 0.65 (002), 0.49 (003), 0.62 (004); a classifier score, not activity.

Database neighbours are leads for different molecules: 003 has Cecropin(1-12) analogues at 50% identity (reported lowest MICs 12–16 µM against other organisms), 004 an SP4 analogue at 46% identity (15.6 µM against E. coli), 001 a KR-12 analogue at 42% identity (20 µM against E. coli). These are pooled dataset values from different assays and do not transfer to the candidates.

## 5. Selection and grounds

Selected for synthesis by the researcher: AMP-49b611-003 and AMP-49b611-004. Basis: researcher choice among descriptor contrasts, not an activity ranking.

What the pair contrasts: both are 12-mers; formal charge +6 vs +4; no aromatic residue vs one Trp; hydrophobic moment 0.27 vs 0.50; hydrophobic fraction equal at 0.50. Several descriptors change together, so a difference in the result could not be assigned to charge, aromatic content or amphipathicity alone.

Not selected: 001 (low hydrophobic fraction 0.17, lowest Macrel score; would serve as a low-hydrophobicity comparator) and 002 (only 16-mer, no database neighbours, Asn/Gln deamidation sites, longer synthesis). Neither exclusion is a safety or inactivity finding.

## 6. Formulation and carrier review: three routes on polypropylene

PP is non-polar and chemically inert, so any retained coating needs surface activation or a primer. The saved formulation review (Formulation review · Peptide immobilisation on reusable polypropylene food containers) covers 13 publications and 25 indexed records for 003 and 004. It is a heuristic context review: it flags surface adsorption as a high review priority and protease, salt and matrix effects as context-dependent for both candidates. It does not establish performance of any route.

### The three routes

| | Route A: plasma activation, direct covalent attachment | Route B: plasma amine layer plus spacer-tethered peptide | Route C: polydopamine (PDA) primer, then peptide coupling |
|---|---|---|---|
| Support | One primary precedent on PP (1018K6) | Analogy only: title-level lead on another substrate | Analogy only: abstract-level, PEEK implants |
| Study conditions | Air plasma (440 W, 10 mm/s, 3 cm); 50–200 µM peptide, about 4 h at 70 °C until water removed; release tested in water or 1 M NaCl for 7 days at 4 °C | Not inspected beyond a search snippet | Not inspected beyond the abstract |
| Main difference from this project | Different peptide; high-water-activity fish at 4 °C; 70 °C step untested on Trp | Different substrate and use; spacer not tested on a 12-mer here | Different substrate, use and peptide; PDA adhesion on PP, colour and migration not addressed |
| Change to the molecule | None | May need an added linker on the peptide (changes molecular form) | None |

A matched reference arm accompanies every route: adsorption onto untreated PP with no activation. It is a control, not a fourth recommendation. No primary study of that arm on PP was retrieved, so it is a proposal.

**Route A** ([methods](<https://doi.org/10.3390/foods11030338>), [release test and controls](<https://doi.org/10.3390/foods11030338>)). The control was plasma-activated PP without peptide. The authors' introduction reports, for an earlier PET version of this chemistry, no peptide release and reuse at least six times ([introduction](<https://doi.org/10.3390/foods11030338>)); that is a statement about PET and 1018K6, not about these candidates or PP. Wash conditions tested were water and 1 M NaCl at 4 °C; detergent, heat and abrasion were not in the passages inspected.

**Route B.** The search returned a 2026 report whose snippet says plasma-generated amine groups allowed sequential covalent attachment of PEG and antimicrobial peptides (DOI 10.1016/j.colsurfb.2025.115188; substrate and outcomes not read). The reason to include it is a library note summarising Immobilization Reduces the Activity of Surface-Bound Cationic AMPs, AAC 2009: surface-bound cationic peptides lost about 100-fold in potency relative to the soluble form (0.8–1.6 µM soluble versus 0.2–3.7 mM immobilised), a 3 kDa spacer retained activity where 200–400 Da spacers lost a further 5–20-fold, and higher surface density did not compensate. I did not read that paper; its peptides and surfaces are not known here, so the figures show the size of the effect in one study and are not an expected value for 003 or 004.

**Route C** ([KR-12 on PEEK](<https://pubmed.ncbi.nlm.nih.gov/33103697/>)). Abstract only: KR-12 was immobilised on PEEK implants with PDA assistance, with antibacterial and osteogenesis effects reported in vivo. Other PDA records found were reviews or title-only metadata and were not read for conditions.

### Differences that matter

1. **Accessibility on the surface.** If the AAC 2009 finding applies to 12-mers, losing most activity on immobilisation is the default expectation for every route, and the spacer is the lever between A and B. Route A and B differ in several things at once (plasma gas, PEG layer, peptide linker), so a difference between them cannot be assigned to the spacer alone.
2. **Charge consumed by coupling.** Covalent coupling through Lys side chains or the N-terminus removes cationic charge, which is the descriptor these candidates were generated around. The saved residue counts give 4 Lys and 1 Arg for 003 and 4 Lys and 0 Arg for 004, though not the positions, so which residues are coupling-competent should be read from the sequence file before a chemistry is chosen. Whether the coupling is directed or random is not settled by any source read.
3. **Wash durability.** Route A has the only release test, in water and 1 M NaCl at 4 °C. The reusable-packaging review names repeated washing, detergent, abrasion and ageing as the gap. No route here has evidence for wash durability.
4. **Hydration at low water activity.** Unaddressed for all three routes; it is the question the experiments below must answer.
5. **Candidate-specific handling.** 004 carries Trp-4, and each route puts it through an oxidising or heated step: plasma exposure (A, B), 70 °C drying in the one PP precedent (A), or a PDA layer (C). Oxidation is a hypothesis to test by LC-MS of recovered peptide, not a finding. 003 has formal charge +6; the exposure review ranks it higher than 004 for loss to container walls and masking by anionic protein, a position within this pair on charge-driven axes that agree by construction. A plausible consequence is more passive uptake in the adsorption arm and more loss to PP labware during coupling, also a hypothesis.
6. **Food matrix.** Fat and anionic protein can remove a cationic peptide from where microbes are. The library's worked example is nisin in liquid milk (about 33% activity lost in skim milk, about 50% at 1.29% fat, more than 88% at 12.9% fat; J Dairy Sci 1992). It is a different peptide and a wet matrix, and it matters here only if the food carries fat. The food is not yet specified.
7. **Migration and recycling.** The reusable-packaging review lists leaching and recycling compatibility as concerns for chemically modified surfaces. A covalent route is expected to leach less than adsorption, but no leaching measurement was found for these routes. This report makes no food-contact claim.

### What is worth investigating first

Start with Route A and the adsorption reference, because A is the only route with a PP-specific precedent. Add Route B as the arm that tests the spacer hypothesis; it carries the largest mechanistic lever in the evidence found, but it rests on analogy and needs a molecular-form decision (below). Hold Route C in reserve until retention on A is known. This is a proposal for discussion; the researcher has not adopted a route.

Leads not carried forward: a plasma-plus-chitosan layer on a polylactic acid blend film with wheat-germ peptide hydrolysate ([abstract](<https://pubmed.ncbi.nlm.nih.gov/36395951/>)) uses a peptide mixture on a different polymer, and a 2026 preprint on Magainin II and CWR11 on stainless steel via plasma-polymer and silane chemistry (title read only) may inform a dry touch-surface test design. Neither was read for outcomes.

## 7. Production route

Solid-phase chemical synthesis for AMP-49b611-003 and AMP-49b611-004; no plasmid is needed. Both are 12-mers with a free N-terminus and a C-terminal amide; neither has Cys.

Order values (calculated): about 6.7 mg gross each, 13.4 mg total, covering one organism at a 128 µg/mL top well with 3 replicate sets and no hemolysis arm. A hemolysis arm adds about 10.6 mg per candidate; each further organism about 6.8 mg. Request at least 95% purity by RP-HPLC, the same acetate salt for both with residual TFA quantified, a certificate of analysis with MS and HPLC trace, and measured net peptide content by amino-acid analysis (theoretical upper bound 79% for 003 and 82% for 004; the real value will be lower).

003 has no Trp or Tyr, so A280 cannot check the stock; concentration rests on the balance and amino-acid analysis. 004 has Trp-4 (oxidation-prone; scavenger-containing cleavage cocktail, Reagent K is the published composition) and Asp-7 (ask for the LC-MS trace by name because purity figures do not exclude aspartimide by-products). Stock of 004 at about 935 µM should read about 0.26 at A280 after a 1:20 dilution.

If Route B is pursued with a peptide-side linker, that is a different molecule from the one evaluated here: its mass, charge and every model estimate would need re-evaluation before ordering. Ordering the unmodified peptides first keeps the current specification.

## 8. Experiment plan

**Question 1: does the peptide stay on PP after washing, and in what form?** Coupons: untreated PP; plasma-only PP; Route A with 003 and with 004; adsorption-only with 003 and with 004; Route B with 003 and 004 if the linker question is settled. Readouts: peptide not bound (RP-HPLC of the coupling solution against a reference), peptide recovered after a defined wash series, and LC-MS of recovered material (004 oxidation, Asp-7 products). Independent units: separately prepared coupon batches (at least three); wells or injections of one batch are technical repeats. Interpretation: lower retention on adsorption-only than on plasma-activated coupons supports needing activation; equal retention does not. Recovery alone does not show accessible peptide.

**Question 2: is activity retained on the dry surface, and how much is lost to immobilisation?** Run the soluble peptide MIC on the same organism beside the bound-peptide coupon, so the bound-versus-soluble gap can be compared with the roughly 100-fold figure in the library note. Dry-inoculated coupons held at defined relative humidity (values to be set by the lab, since the food's water activity is unstated), with recovery by neutralising rinse plus carryover and recovery controls, and a viability readout normalised to the attached population so that fewer attached cells are not read as killing. Controls: plasma-only PP, untreated PP, soluble-peptide MIC with growth, sterility and vehicle controls. Interpretation: loss of activity with intact recovered peptide points toward hydration, orientation or accessibility; these are separated by varying humidity and, if Route B is run, spacer, not assumed.

**Question 3: do washing and the food matrix change the result?** Repeat Question 2 after a wash series that matches the container regime (to be defined by the lab, including detergent and drying if used) and with the real food or a defined powder in contact, plus food-only and peptide-free controls, since food components can adsorb peptide or add background counts. If the food contains fat, add a defatted arm.

Not yet set: target organism and strain, food, humidity levels, wash regime, top peptide concentration for the coupling solution, whether Route B is run, and whether a scrambled-sequence control of 003/004 is wanted.

## 9. What would change this recommendation

If peptide recovery from plasma-activated PP is no higher than from adsorption-only coupons, Route A loses its rationale and the choice between B and C becomes the question. If bound peptide shows a large activity gap against the soluble peptide and recovered peptide is intact, accessibility, orientation, hydration and assay effects remain competing explanations; varying humidity and, if the linker question is settled, adding a spacer arm would help separate them, and Route B remains an optional comparison rather than a required change of molecular form. If no activity is seen at any humidity tested while recovered peptide is intact, a release-based formulation could be compared. If 004 is oxidised after plasma or the 70 °C step, the coupling conditions or the choice of 004 would need revisiting. If wash series strip the peptide, none of the three routes is adequate for reusable containers as tested.

## 10. Limitations and open items

No candidate has a measured value. The endpoint models are exploratory; none passed the validation gate. The route comparison rests on one PP-specific primary precedent (one publication, whose numerical results were not read), one abstract-level PDA study on a different substrate, two reviews (one read as full-text excerpts, one as an abstract), search snippets for the amine and PEG route, and a library note for the immobilisation penalty whose underlying paper was not read. The formulation review is a heuristic context review and its indexed tags do not measure how much was published. Migration, regulatory suitability, food-contact safety and consumer use were not assessed.

Open items: target organisms, water activity and fat content of the food, wash regime, surface-analysis access (XPS or contact angle would help confirm attachment; not assumed available), the positions of Lys/Arg in 003 and 004 and the resulting coupling chemistry, and whether a linker-modified peptide is acceptable for Route B.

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

**Purpose：** Research-only comparison of two C-terminally amidated 12-mer peptides immobilised on polypropylene coupons by two or three routes, testing retention, chemical integrity and activity under dry/low-humidity conditions after washing.

**Candidates：** AMP-49b611-003, AMP-49b611-004

**Proposed molecular form：** Both peptides as evaluated: free N-terminus, C-terminal amide, no modifications, no Cys. Free-base mass terms and salt form (acetate, TFA quantified) to be confirmed on the certificate of analysis. A linker-modified peptide for Route B would be a different molecule and is not specified.

**Proposed formulation/comparison：** Three comparable surface-retained routes on PP, each with an adsorption-only reference arm. A: plasma activation then direct covalent attachment (one PP precedent with 1018K6 on fish at 4 °C; 70 °C step untested on Trp). B: plasma amine layer plus spacer-tethered peptide (analogy only; tests the spacer hypothesis from the AAC 2009 library note; needs a molecular-form decision). C: PDA primer then coupling (abstract-level analogy on PEEK; held in reserve). Differences that matter: accessibility on the surface, cationic charge consumed by coupling, wash durability, hydration at low water activity, Trp-4 oxidation in 004, charge-driven loss to surfaces for 003, food fat and protein, leaching. No route is validated for dry food.

### Proposed comparison 1 · Which route retains the most intact, accessible peptide on PP after washing?

- Comparison：Route A vs Route B (if linker question settled) vs adsorption-only reference, for 003 and 004; Route C only if A retains little
- Controls：Untreated PP; Plasma-only PP without peptide; Reference solution at the starting coupling concentration for HPLC; Wash-only blank for carryover; Peptide-free PDA-primed coupon if Route C is run
- Readout：RP-HPLC of unbound and washed-off peptide; LC-MS of recovered peptide for 004 oxidation and Asp-7 products; surface analysis only if the lab has access
- Decision criteria and interpretation：Similar retention on activated and adsorption-only coupons removes the rationale for activation. Recovery does not show accessible peptide, so Question 2 is needed before any route is ranked. Differences between A and B cannot be assigned to the spacer alone because plasma gas, PEG layer and linker change together.
- Conditions to confirm：Coupling concentration and temperature (precedent used 50-200 µM and 70 °C; 70 °C untested for Trp); Wash series type and number, including detergent and drying if used in the container regime; At least three independently prepared coupon batches; Residue positions of Lys/Arg in 003 and 004 and the coupling chemistry they allow
- Basis (check transferability): [Source 1](<https://doi.org/10.3390/foods11030338>), [Source 2](<https://doi.org/10.3390/foods11030338>), [Source 3](<https://doi.org/10.3390/foods11030338>), [Source 4](<https://pubmed.ncbi.nlm.nih.gov/33103697/>)

### Proposed comparison 2 · How much activity is lost on immobilisation, and does it persist at low humidity?

- Comparison：Soluble peptide MIC vs bound peptide on dry coupons at two or more relative humidities, 003 vs 004, each retained route vs plasma-only and untreated coupons
- Controls：Growth, sterility and vehicle controls; Soluble-peptide MIC on the same organism and strain; Recovery and neutralisation/carryover controls; Peptide-free plasma-only coupon; Attached-population count so fewer attached cells are not read as killing
- Readout：Viable count recovered from the coupon, normalised to the attached population; soluble MIC for the bound-versus-soluble gap
- Decision criteria and interpretation：No effect with intact recovered peptide points toward hydration, orientation or accessibility, to be separated by varying humidity and, if run, spacer. A large bound-versus-soluble gap can be compared with the roughly 100-fold figure in the library note, a different study whose peptides and surfaces were not inspected. Fewer attached cells alone is not killing.
- Conditions to confirm：Target organism and strain; Relative humidity values; Inoculum density and contact time
- Basis (check transferability): [Source 1](<https://europepmc.org/article/MED/43010157>), [Source 2](<https://europepmc.org/article/MED/42700108>), [Source 3](<https://pubmed.ncbi.nlm.nih.gov/33103697/>)

### Proposed comparison 3 · Do the container wash regime and the real food change the result?

- Comparison：Retained routes before and after the wash series, with and without food or powder contact; defatted arm if the food carries fat
- Controls：Food-only and peptide-free coupon controls; Plasma-only PP after the same wash series; Recovery control for food background counts
- Readout：Residual peptide by HPLC/LC-MS and viable count after wash and food contact
- Decision criteria and interpretation：Activity falling with retained peptide intact points to masking by food components or loss of accessibility; both falling points to peptide removal. Matrix loss reported for nisin in liquid milk is a different peptide and a wet matrix, so it motivates the fat arm and does not predict its size.
- Conditions to confirm：Food and its fat and protein content; Water activity range; Wash regime and detergent; Migration or leaching measurement if the lab can run one
- Basis (check transferability): [Source 1](<https://europepmc.org/article/MED/42700108>), [Source 2](<https://europepmc.org/article/MED/43010157>)

- Target organisms and strains not stated · researcher · State organism(s) and strain collection numbers

- Food, its water activity and fat content not stated · researcher · State the food and its water activity range and fat content

- Whether a linker-modified peptide is acceptable for Route B · researcher · Decide whether to evaluate an N-terminal linker variant, which changes the molecular form and needs re-evaluation, or run Route B later

- Positions of Lys/Arg in 003 and 004 and coupling chemistry · researcher · Read residue positions from the candidate file and pick a coupling chemistry that does not remove the charge the design relies on

- Surface-analysis access (XPS, contact angle, fluorescence labelling) unknown · researcher · Confirm which attachment readouts the lab can run

- Order peptides with the listed specification and certificate of analysis · wetlab · Place order for 003 and 004 with amino-acid analysis and LC-MS trace requested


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
| Labware and diluent | any work that touches the peptide | Polystyrene plates, plain buffer as diluent | Polypropylene or Sigmacote-treated glass; dilute in 0.01% acetic acid with 0.2% bovine serum albumin; avoid cellulose acetate filters, whose negatively charged membrane absorbs peptide. Polysorbate-80 can enhance activity synergistically, so if it is used it has to be tested per peptide rather than assumed inert. | At typical assay concentrations 90% or more of a cationic peptide can be lost to the walls of glass or polypropylene containers. The plate then holds less peptide than the label says and the MIC comes out high for a handling reason, not a biological one. The most cationic candidate here carries a net charge of about 5.5, so this row is doing more work for this batch than for a neutral peptide. |
| Salt | any activity measurement in matrix-like conditions | One salt concentration, whatever the medium happens to contain | A panel: 0, 75 and 150 mM NaCl | Concentrations above 50 mM significantly reduce the efficacy of many cationic peptides, and salt sensitivity is peptide-specific within a family. A single point cannot tell a salt-tolerant candidate from a salt-sensitive one. Serum / plasma sits at about 140 mM, so include that point as well as the panel. |
| pH | any activity measurement in matrix-like conditions | pH 7.2–7.4 | The pH of the site the peptide is for | AMP activity is strongly pH-dependent: LL-37 killed 81% of C. albicans at pH 4.5 against 40% at pH 7.2. Sites differ widely -- skin 4.0-5.9, chronic wounds 7.15-8.9, phagosomes 5.0, infected urine up to 9.0 -- so a single physiological pH answers for none of them. |

These conditions come from the AMP susceptibility-testing standardization literature, not from results in this research.


## Chemical synthesis handoff · proposed

![Chemical synthesis handoff](figures/research_46c9765f243243a7b207.svg)



## Production route and order form

**Chemical synthesis** · This is the route chosen in this research.

10 fields on a synthesis order form, filled in for a first antibacterial screen. Two of them -- net peptide content and the certificate of analysis -- are usually not asked about and decide whether the MIC means anything.


### What molecule is this

Decided before anything else: every charge, mass and pI reported for these candidates assumes the answer, and so does the resin the vendor starts on.

| Form field | What to enter | Why | Cost of the default |
| --- | --- | --- | --- |
| N-terminal / C-terminal modification | AMP-49b611-003: N free_n_terminus, C c_terminal_amide; AMP-49b611-004: N free_n_terminus, C c_terminal_amide | Mass, charge and pI must describe the recorded molecular form. Amidation changes the mass and terminal charge; sequence-only activity models do not establish its effects. | Capping is not a finishing touch: amidation raises net charge, and both amidation and acetylation change activity and protease resistance in a sequence-dependent direction. A change requires a matching molecular-form evaluation before ordering. |

### What goes on the order

The first row is the one a vendor will not raise unprompted; the rest are the fields their form actually asks for.

| Form field | What to enter | Why | Cost of the default |
| --- | --- | --- | --- |
| Notes to the vendor, for these sequences | Cleavage: Met, Trp or Cys are present, so the cleavage cocktail needs scavengers -- Reagent K (82.5 % TFA / 5 % phenol / 5 % water / 5 % thioanisole / 2.5 % ethanedithiol) is the published composition for this residue set | These are readable from the sequence before the order is placed, and a vendor will not raise them unprompted -- the certificate of analysis arrives weeks later and a researcher cannot tell an aspartimide by-product from a low yield. the one-letter sequences of this batch | An unflagged difficult motif comes back as a low yield, a re-synthesis charge, or a peptide that passes a purity specification while carrying a by-product the certificate does not rule out -- the RING-OPENED aspartimide products are ISOBARIC with the target, so for those the mass spectrum matches too. The aspartimide itself and the piperidides do shift the mass, which is why the value of this very row says to ask for the LC-MS trace by name. And it is not only a yield loss: Cebrian, Domingo & Reig, Synthesis of peptide sequences related to thrombospondin: factors affecting aspartimide by-product formation, J Pept Res 62:238-244 (2003), DOI 10.1046/j.1399-3011.2003.00093.x, report that for their Asp-Gly thrombospondin fragments "the aspartimide containing sequence resulted to be more active than the linear one" -- so the contamination is not only a yield loss: an assay can return a real result that belongs to a different molecule |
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
| How the concentration will be established | 1 of 2 of these sequences have no Trp and no Tyr, so A280 cannot be used on them at all. Ask for a measured net peptide content (quantitative amino-acid analysis) on the certificate, and state in the methods which basis the concentrations are on | A280 needs an aromatic residue. Many antimicrobial peptides are Lys/Arg/Leu-rich with none, and a researcher who planned to verify the vial by absorbance finds that out after buying instrument time. Trp and Tyr counts per sequence | Without a measured net peptide content and without A280, the only basis left is gross weight -- which is the error this form exists to prevent. |
| Format and storage | Lyophilised powder, shipped at ambient, stored at -20 °C desiccated; weigh and dissolve once, then freeze single-use aliquots | A cationic peptide adsorbs to surfaces and is lost over repeated freeze-thaw, and every loss reads as reduced activity. | A stock thawed for every plate drifts downward in concentration across the experiment, so later plates give higher MICs than earlier ones for no biological reason. |

The quantity is sized from the top assay concentration assuming a net peptide content of 0.6 and a purity of 0.95. Once the certificate arrives, three numbers follow from the measured value, not one: the quantity, the volume the vial is dissolved in, and the top well.

**Acceptance checklist · RVKITKKKALAL**

| Ask for | Bar | This candidate | Vendor's answer |
| --- | --- | --- | --- |
| Analytical HPLC purity, with the trace | >= 95 % |  | [    ] |
| Chiral purity, and no pre-activation during coupling | < 1.0 % D-isomer |  | [    ] |
| MEASURED net peptide content by quantitative amino-acid analysis | a measured number, not a nominal one | theory says at most 79 % as the acetate; the stock volume above assumes that times 95 % purity | [    ] |
| Residual counter-ion QUANTIFIED on the certificate | a number, by 19F NMR or HPLC-ELSD |  | [    ] |
| Mass-spectrometry result, with the LC-MS trace | matches the expected mass | expected average mass 1367.77 Da | [    ] |

The basis for each bar, and what taking the vendor's default costs, is on the chemical-synthesis design card in the interface.

**Acceptance checklist · GIKWIADKLKAK**

| Ask for | Bar | This candidate | Vendor's answer |
| --- | --- | --- | --- |
| Analytical HPLC purity, with the trace | >= 95 % |  | [    ] |
| Chiral purity, and no pre-activation during coupling | < 1.0 % D-isomer |  | [    ] |
| MEASURED net peptide content by quantitative amino-acid analysis | a measured number, not a nominal one | theory says at most 82 % as the acetate; the stock volume above assumes that times 95 % purity | [    ] |
| Residual counter-ion QUANTIFIED on the certificate | a number, by 19F NMR or HPLC-ELSD |  | [    ] |
| Mass-spectrometry result, with the LC-MS trace | matches the expected mass | expected average mass 1369.70 Da | [    ] |

The basis for each bar, and what taking the vendor's default costs, is on the chemical-synthesis design card in the interface.


---

## Appendix · saved records

Everything below is generated from saved results rather than written for this report: candidate tables, per-candidate evidence, the decision record, sources, sequence maps and provenance. The argument ends here.


### Candidate review choices

Choices below are explicit report entries. Entries without a linked researcher decision remain proposals; missing entries are not inferred from conversation history.

| Candidate | Review choice | Reason |
| --- | --- | --- |
| AMP-49b611-001 | Not selected · proposed | Not taken forward in the researcher's pairing. Lowest hydrophobic fraction (0.17) and lowest Macrel score (0.22); retained as a possible low-hydrophobicity comparator. Not a safety or inactivity finding. |
| AMP-49b611-002 | Not selected · proposed | Not taken forward in the researcher's pairing. Only 16-mer, no database neighbours, Asn/Gln deamidation sites, longer synthesis. Not a safety or inactivity finding. |
| AMP-49b611-003 | Selected · proposed | Chosen by the researcher for synthesis as a +6, 12-residue, no-aromatic member of a descriptor contrast with 004. No activity or safety ranking is implied; no Trp/Tyr so A280 cannot quantify it. In the formulation review it is flagged for surface adsorption, matrix and protease context like 004. |
| AMP-49b611-004 | Selected · proposed | Chosen by the researcher for synthesis as a +4, 12-residue member with one Trp and hydrophobic moment 0.50. Trp-4 oxidation and Asp-7 are synthesis and coating-step liabilities to check across all three routes. |


### Focused candidate evidence · saved results

| Candidate | Predictive model results | Risk signals / evidence gaps |
| --- | --- | --- |
| AMP-49b611-001 | predicted MIC uM · mic_random_forest_baseline: 25.892 (exploratory baseline, validation incomplete); HC50 (µM) · hc50_random_forest_baseline: 294.026 (exploratory baseline, validation incomplete); IC50 (µM) · cytotoxicity_ic50_random_forest_baseline: 59.739 (exploratory baseline, validation incomplete); predicted percent hemolysis by concentration · hemolysis_percent_random_forest_baseline: at_25_uM: 10.720, at_50_uM: 10.720, at_100_uM: 10.720 (exploratory baseline, validation incomplete); HC50 (µM) · hemopi2_hc50_external: 174.919 (exploratory baseline, validation incomplete); AMP probability (Macrel) · macrel_amp_classifier_external: amp_probability: 0.218, is_amp: no, amp_family: CLP, hemolytic_probability: 0.178, hemolysis_note: Macrel's own hemolysis call, a classification score and not an HC50. It is a second published opinion beside HemoPI2's concentration; neither converts into the other. (exploratory baseline, validation incomplete) | Salt robustness remains an evidence gap.; Measured hemolysis or cytotoxicity evidence is not attached to this candidate.; Salt-condition activity is not validated by this evaluation.; Formulation compatibility remains a context review, not performance evidence.; Asp isomerization review (positions 6): Asp residues present. |
| AMP-49b611-002 | predicted MIC uM · mic_random_forest_baseline: 4.167 (exploratory baseline, validation incomplete); HC50 (µM) · hc50_random_forest_baseline: 64.439 (exploratory baseline, validation incomplete); IC50 (µM) · cytotoxicity_ic50_random_forest_baseline: 16.430 (exploratory baseline, validation incomplete); predicted percent hemolysis by concentration · hemolysis_percent_random_forest_baseline: at_25_uM: 13.860, at_50_uM: 13.860, at_100_uM: 13.860 (exploratory baseline, validation incomplete); HC50 (µM) · hemopi2_hc50_external: 163.196 (exploratory baseline, validation incomplete); AMP probability (Macrel) · macrel_amp_classifier_external: amp_probability: 0.647, is_amp: yes, amp_family: CLP, hemolytic_probability: 0.812, hemolysis_note: Macrel's own hemolysis call, a classification score and not an HC50. It is a second published opinion beside HemoPI2's concentration; neither converts into the other. (exploratory baseline, validation incomplete) | Salt robustness remains an evidence gap.; Model disagreement is high for at least one safety-related task.; Measured hemolysis or cytotoxicity evidence is not attached to this candidate.; Salt-condition activity is not validated by this evaluation.; Formulation compatibility remains a context review, not performance evidence.; Resolve model disagreement with measured safety evidence before shortlist confidence is raised.; Deamidation review (positions 5, 16): Asn or Gln present. |
| AMP-49b611-003 | predicted MIC uM · mic_random_forest_baseline: 9.042 (exploratory baseline, validation incomplete); HC50 (µM) · hc50_random_forest_baseline: 218.411 (exploratory baseline, validation incomplete); IC50 (µM) · cytotoxicity_ic50_random_forest_baseline: 49.283 (exploratory baseline, validation incomplete); predicted percent hemolysis by concentration · hemolysis_percent_random_forest_baseline: at_25_uM: 14.920, at_50_uM: 14.920, at_100_uM: 16.940 (exploratory baseline, validation incomplete); HC50 (µM) · hemopi2_hc50_external: 196.833 (exploratory baseline, validation incomplete); AMP probability (Macrel) · macrel_amp_classifier_external: amp_probability: 0.485, is_amp: no, amp_family: CLP, hemolytic_probability: 0.762, hemolysis_note: Macrel's own hemolysis call, a classification score and not an HC50. It is a second published opinion beside HemoPI2's concentration; neither converts into the other. (exploratory baseline, validation incomplete) | Salt robustness remains an evidence gap.; Model disagreement is high for at least one safety-related task.; Measured hemolysis or cytotoxicity evidence is not attached to this candidate.; Salt-condition activity is not validated by this evaluation.; Formulation compatibility remains a context review, not performance evidence.; Resolve model disagreement with measured safety evidence before shortlist confidence is raised. |
| AMP-49b611-004 | predicted MIC uM · mic_random_forest_baseline: 10.669 (exploratory baseline, validation incomplete); HC50 (µM) · hc50_random_forest_baseline: 173.250 (exploratory baseline, validation incomplete); IC50 (µM) · cytotoxicity_ic50_random_forest_baseline: 50.820 (exploratory baseline, validation incomplete); predicted percent hemolysis by concentration · hemolysis_percent_random_forest_baseline: at_25_uM: 15.550, at_50_uM: 15.550, at_100_uM: 16.260 (exploratory baseline, validation incomplete); HC50 (µM) · hemopi2_hc50_external: 222.807 (exploratory baseline, validation incomplete); AMP probability (Macrel) · macrel_amp_classifier_external: amp_probability: 0.624, is_amp: yes, amp_family: CLP, hemolytic_probability: 0.624, hemolysis_note: Macrel's own hemolysis call, a classification score and not an HC50. It is a second published opinion beside HemoPI2's concentration; neither converts into the other. (exploratory baseline, validation incomplete) | Salt robustness remains an evidence gap.; Model disagreement is high for at least one safety-related task.; Measured hemolysis or cytotoxicity evidence is not attached to this candidate.; Salt-condition activity is not validated by this evaluation.; Formulation compatibility remains a context review, not performance evidence.; Resolve model disagreement with measured safety evidence before shortlist confidence is raised.; Oxidation-sensitive residue review (positions 4): Met, Trp, or Cys present.; Asp isomerization review (positions 7): Asp residues present. |

These are stored computational results and heuristics, not measurements or a validated ranking. The original generated sequences remain available in the attached candidate CSV; model-context redaction does not make the sequences missing.


### Candidate properties · calculated

![Candidate design space](figures/research_e55bc97848e04e45a7e0.svg)

| Candidate | Length (aa) | Charge | pH | Average mass (Da) | Local nearest identity (%) |
| --- | ---: | ---: | ---: | ---: | ---: |
| AMP-49b611-001 | 12 | 3.60 | 7.4 | 1343.54 | 41.7 |
| AMP-49b611-002 | 16 | 5.54 | 7.4 | 1894.35 | Not available |
| AMP-49b611-003 | 12 | 5.55 | 7.4 | 1367.77 | 50.0 |
| AMP-49b611-004 | 12 | 3.55 | 7.4 | 1369.70 | 46.1 |

All values above are calculated descriptors, not measurements. Mass and charge use each candidate's recorded molecular form; unspecified termini default to free termini. Sequence-only models do not establish the activity of a modified molecule. Full methods and limitations are in the saved candidate dossiers.


### Multi-axis comparison

| Candidate | Length (aa) | Net charge | Alpha moment | GRAVY | Aliphatic index | K/R sites (trypsin-like) | Elastase sites (neutrophil) | e280 | Neighbour measured MIC (uM) | Predicted MIC (uM) | Lysis % at 50 uM | HC50/MIC | IC50/MIC |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| AMP-49b611-001 | 12 | 3.60 | 0.17 | -1.93 | 32.5 | 4 | 4 | 0 | 20.00 | 25.89 | 10.7 | 11.36 | 2.31 |
| AMP-49b611-002 | 16 | 5.54 | 0.47 | -0.42 | 115.0 | 5 | 3 | 1490 | Not available | 4.17 | 13.9 | 15.46 | 3.94 |
| AMP-49b611-003 | 12 | 5.55 | 0.27 | -0.07 | 138.3 | 5 | 4 | 0 | 12.00 | 9.04 | 14.9 | 24.15 | 5.45 |
| AMP-49b611-004 | 12 | 3.55 | 0.50 | -0.33 | 114.2 | 3 | 5 | 5500 | 15.62 | 10.67 | 15.6 | 16.24 | 4.76 |

Columns run from measured readings and exact counts through calculated values and heuristics to model predictions; a measured reading supersedes any computed value for the same endpoint. Predicted MIC depends on medium, inoculum, plate material and reading rule and is not comparable between laboratories, so it is one axis here rather than the ranking. An e280 of 0 means no Trp/Tyr/Cys, so A280 cannot quantify the peptide; weigh it out or use amino-acid analysis instead.


### Predicted selectivity margin

| Candidate | Predicted MIC (µM) | Predicted HC50 (µM) | HC50 / MIC |
| --- | ---: | ---: | ---: |
| AMP-49b611-003 | 9.04 | 218.41 | 24.15 |
| AMP-49b611-004 | 10.67 | 173.25 | 16.24 |
| AMP-49b611-002 | 4.17 | 64.44 | 15.46 |
| AMP-49b611-001 | 25.89 | 294.03 | 11.36 |

Highest ratio in this batch: 24.15. Ratios at or above 1: 4 of 4.

A ratio below 1 means these models expect red-cell lysis at a lower concentration than growth inhibition. Both values are exploratory predictions, not measurements.
The MIC column comes from mic_random_forest_baseline. The hemolysis side comes from hc50_random_forest_baseline, whose held-out rank correlation is 0.433: it orders candidates better than chance, but its absolute concentrations are not what an assay would return (median error about 2-fold). Use it to order and compare candidates; do not quote a µM figure from it as a measured HC50.


### Reference peptide · published measurements

**Pleurocidin-like peptide AP2 (NRC-12; fish, chordates, animals; Predicted)** · GWKKWFNRAKKVGKTVGGLAVDHYLG

| Axis | Reference | This batch | What the two numbers are |
| --- | ---: | ---: | --- |
| Length (aa) | 26 | 12–16 | both calculated from sequence; directly comparable |
| Cysteines | 0 | 0 | both counted from sequence |
| Net charge (pH 7.4) | 4.58 | 3.55–5.55 | both calculated from sequence; directly comparable |
| GRAVY | -0.515 | -1.933 to -0.075 | both calculated from sequence; directly comparable |
| Lowest MIC (µM) | 0.491 (Pseudomonas aeruginosa) · 16 records / 8 organisms | 4.17–25.89 | measured on the left, model-predicted on the right; not the same scale |
| HC50 (µM) | Not available | 64.44–294.03 | measured on the left, model-predicted on the right; not the same scale |
| Selectivity (HC50/MIC) | Not available | 11.36–24.15 | measured on the left, model-predicted on the right; not the same scale |

Measured MIC by organism (partial): Pseudomonas aeruginosa 0.343 µM; Escherichia coli 0.686 µM; Aeromonas salmonicida 0.686 µM; Salmonella typhimurium 1.000 µM. The table's lowest MIC is the minimum across every organism tested, which is not necessarily the one for your pathogen.

Measured values are dataset-reported and pooled across laboratories: assay medium, inoculum, red-cell source and reading rules differ between the underlying studies. A measured value and a predicted value are not on the same scale -- read the reference as the anchor the predictions should be judged against, not as another row of output.

Catalog record: explorer:87f9c8c41b5ca74f:AMPILOT-06098
**SP4** · KKKAARALKRAL

| Axis | Reference | This batch | What the two numbers are |
| --- | ---: | ---: | --- |
| Length (aa) | 12 | 12–16 | both calculated from sequence; directly comparable |
| Cysteines | 0 | 0 | both counted from sequence |
| Net charge (pH 7.4) | 5.55 | 3.55–5.55 | both calculated from sequence; directly comparable |
| GRAVY | -0.817 | -1.933 to -0.075 | both calculated from sequence; directly comparable |
| Lowest MIC (µM) | 14.800 (Pseudomonas syringae) · 10 records / 8 organisms | 4.17–25.89 | measured on the left, model-predicted on the right; not the same scale |
| HC50 (µM) | Not available | 64.44–294.03 | measured on the left, model-predicted on the right; not the same scale |
| Selectivity (HC50/MIC) | Not available | 11.36–24.15 | measured on the left, model-predicted on the right; not the same scale |

Measured MIC by organism (partial): Pseudomonas syringae 7.387 µM; Cladosporium herbarum 29.548 µM; Clavibacter michiganensis 29.548 µM; P. corrugata 29.548 µM. The table's lowest MIC is the minimum across every organism tested, which is not necessarily the one for your pathogen.

Reported molecular form includes: C-Terminus: AMD; C-term: AMD. Measurements may belong to the modified molecule, while the calculated values above assume the plain sequence.

Measured values are dataset-reported and pooled across laboratories: assay medium, inoculum, red-cell source and reading rules differ between the underlying studies. A measured value and a predicted value are not on the same scale -- read the reference as the anchor the predictions should be judged against, not as another row of output.

Catalog record: explorer:87f9c8c41b5ca74f:AMPILOT-07818


### Dose feasibility and in-vivo liabilities · computed

Arithmetic and sequence counts, not a prediction of outcome. The first answers whether the concentration the MIC implies can be reached in a product at all; the second lists which of this class's documented in-vivo failure modes the sequence already carries.

| Candidate | MIC (µg/mL) | That MIC is | Loading for 10x MIC | Liabilities already carried |
| --- | ---: | --- | ---: | --- |
| AMP-49b611-001 | 34.79 | predicted | 0.0348 % | fast renal clearance (1343.5 Da), serum protease sites (4), wound protease sites (4), protein binding (4.74) |
| AMP-49b611-002 | 7.89 | predicted | 0.0079 % | fast renal clearance (1894.4 Da), serum protease sites (5), wound protease sites (3) |
| AMP-49b611-003 | 12.37 | predicted | 0.0124 % | fast renal clearance (1367.8 Da), serum protease sites (5), wound protease sites (4) |
| AMP-49b611-004 | 14.61 | predicted | 0.0146 % | fast renal clearance (1369.7 Da), serum protease sites (3), wound protease sites (5) |

Anchor: the only topical antimicrobial peptide to reach phase 3, pexiganan cream, was loaded at 0.8 % against a measured MIC of 16 µg/mL for Staphylococcus aureus -- about 500x the MIC in the product -- and still did not separate from its own vehicle. **Reaching the concentration is necessary and nowhere near sufficient**: matrix protein binding, adsorption, proteolysis and diffusion all take from it, and the exposure review estimates those separately.
The liabilities are this class's documented in-vivo failure modes -- renal clearance, serum and wound proteases, albumin binding, the selectivity window -- counted from the sequence: **questions to answer before animal work, not a verdict**. Pharmacokinetics, half-life, tolerated dose and in-vivo efficacy are not computed anywhere here.


### Researcher decision record

Researcher records at the time this draft was saved. Explicit choices record design intent, not experimental validation. Legacy question answers retain their original wording and are identified separately; they do not by themselves establish adoption. Long answers are excerpted; the complete originals remain in research history.


#### 003 \+ 004 (two 12-mers)

> 003 \+ 004 (two 12-mers)

Record: decision_8d01f89c8c4145ed9060 · saved 2026-11-13T22:53:53.656738+00:00

Original researcher message: msg_6f71abf622a34715bbf1

#### Compare coating options, then report

> Compare coating options, then report

Record: decision_b3df2640761f47b8bb79 · saved 2026-11-13T22:58:14.192979+00:00

Original researcher message: msg_478bbd23bd2e482bb3c6


### Open questions

- Which peptide-immobilisation chemistry on polypropylene (adsorption, plasma/PDA priming, covalent tether) preserves activity at low water activity?
- Does a surface-bound peptide have enough hydration to act on microbes at low water activity?
- Target organisms for dry food contact surfaces are not stated

### Source notes

- [Cold plasma treatment to prepare active polylactic acid/ethyl cellulose film using wheat germ peptides and chitosan.](<https://pubmed.ncbi.nlm.nih.gov/36395951/>) · excerpt. Metadata/abstract-derived evidence only; no executable preparation guidance, operating parameter, or compatibility guarantee.
    - Scope · This source names no specific organism. It may still hold, but what it supports is not a number on any particular organism.
- [KR-12 coating of polyetheretherketone (PEEK) surface via polydopamine improves osteointegration and antibacterial activity in vivo.](<https://pubmed.ncbi.nlm.nih.gov/33103697/>) · excerpt. Metadata/abstract-derived evidence only; no executable preparation guidance, operating parameter, or compatibility guarantee.
    - Scope · This source names no specific organism. It may still hold, but what it supports is not a number on any particular organism.
- [Next Generation Antimicrobial Coatings for High Touch Surfaces: Application, Benefits, Risks, Environmental Impacts and Sustainability Aspects.](<https://europepmc.org/article/MED/43010157>) · abstract. Full text, experimental conditions, and original data have not been verified.
    - Scope · This source names no specific organism. It may still hold, but what it supports is not a number on any particular organism.
- [An Active Peptide-Based Packaging System to Improve the Freshness and Safety of Fish Products: A Case Study.](<https://doi.org/10.3390/foods11030338>) · excerpt. Imported source excerpt; publication type, methods and results must be checked in context. Similarity is not independent validation.
    - Scope · This source names no specific organism. It may still hold, but what it supports is not a number on any particular organism.
- [Antimicrobial Surfaces for Reusable Food Packaging: A Comprehensive Review of Functionality and Suitability.](<https://europepmc.org/article/MED/42700108>) · full text excerpts. Only the returned passages were reviewed. Numeric conditions describe the published study, not a validated recipe for this project. Figures and supplements were not read. Raw sequence strings stay hidden; molecular identity still requires exact record and chemistry verification.
- [An Active Peptide-Based Packaging System to Improve the Freshness and Safety of Fish Products: A Case Study.](<https://doi.org/10.3390/foods11030338>) · excerpt. Imported source excerpt; publication type, methods and results must be checked in context. Similarity is not independent validation.
- [An Active Peptide-Based Packaging System to Improve the Freshness and Safety of Fish Products: A Case Study.](<https://doi.org/10.3390/foods11030338>) · excerpt. Imported source excerpt; publication type, methods and results must be checked in context. Similarity is not independent validation.
    - Scope · This source names no specific organism. It may still hold, but what it supports is not a number on any particular organism.


### Analysis provenance

- Candidate evaluation · pH 7.4 · version 1 · research_431d65ce4e4144dfb793
- Formulation review · Peptide immobilisation on reusable polypropylene food containers… · version 1 · research_633f0de1dd554b1ebb44

## Document review record

**Research changes to review.** 10 saved research changes await review. 

Review of this saved document and available research context; not experimental validation or approval to build.

- Saved analysis · Formulation review · Peptide immobilisation on reusable polypropylene food containers… — added.

- Saved analysis · Research-only antimicrobial coating concept for reusable polypropylene containers for dry, low-moisture food: compare four short C-terminall — updated (version 6 → 10).

- Cited source · Cold plasma treatment to prepare active polylactic acid/ethyl cellulose film using wheat germ peptides and chitosan. — added.

- Cited source · Next Generation Antimicrobial Coatings for High Touch Surfaces: Application, Benefits, Risks, Environmental Impacts and Sustainability Aspects. — added.

- Cited source · Antimicrobial Surfaces for Reusable Food Packaging: A Comprehensive Review of Functionality and Suitability. — updated (full text excerpts → full text excerpts).

- Cited figure · Chemical synthesis handoff — added.

- Cited figure · Candidate design space — added.

- Research direction · Latest researcher message — updated.

- Cited figure · Candidate design space — removed.

- Cited figure · Chemical synthesis handoff — removed.
