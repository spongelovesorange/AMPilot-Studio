"""Real recombinant-expression insert design: host-aware codon optimization
and splice-in-place assembly into an actual, annotated LIC-family backbone.

Scope, deliberately narrow: this only assembles a designed CDS into a backbone
that carries the real 'Lic_v1_For' / 'Lic_v1_rev' adapter features AND a
real, in-frame-verified 'His6 tag' feature upstream of them -- the family of
real MacroLab vectors this was built and checked against (bundled: the E.
coli '1S' and '14C' vectors and the S. cerevisiae '12-URA-B' vector; the
same adapter/anchor pattern also holds, checked against real fetched
sequence, across further E. coli, S. cerevisiae and baculovirus/insect
MacroLab vectors that were not bundled locally). It does not simulate LIC
single-strand annealing, does not support Golden Gate/Gibson overhangs or
LICv2-labeled vectors, and does not choose a backbone or a host.

Every claim below is verified computationally against the actual spliced
sequence before it is returned -- this never emits a frame, a cleavage
description or a scar it has not itself re-derived from real coordinates
and re-translated to check.
"""
from __future__ import annotations

import io
import re
import warnings

# The single highest-frequency codon per residue (a standard, widely
# published "preferred codon" table per organism, e.g. as used by common
# codon optimization tools). This is a majority-codon strategy: it improves
# translation-rate concerns from rare codons, not GC-content balancing or
# full codon-harmonization to the source organism's own usage bias.
HOST_CODON_TABLES = {
    "ecoli": {
        "name": "E. coli", "stop": "TAA",
        "codons": {
            "A": "GCG", "R": "CGC", "N": "AAC", "D": "GAT", "C": "TGC", "Q": "CAG",
            "E": "GAA", "G": "GGC", "H": "CAT", "I": "ATC", "L": "CTG", "K": "AAA",
            "M": "ATG", "F": "TTT", "P": "CCG", "S": "AGC", "T": "ACC", "W": "TGG",
            "Y": "TAT", "V": "GTG",
        },
    },
    "saccharomyces_cerevisiae": {
        "name": "S. cerevisiae", "stop": "TAA",
        "codons": {
            "A": "GCT", "R": "AGA", "N": "AAC", "D": "GAT", "C": "TGT", "Q": "CAA",
            "E": "GAA", "G": "GGT", "H": "CAT", "I": "ATT", "L": "TTG", "K": "AAA",
            "M": "ATG", "F": "TTT", "P": "CCA", "S": "TCT", "T": "ACT", "W": "TGG",
            "Y": "TAT", "V": "GTT",
        },
    },
}

# Recognition sequences for common cloning/MCS enzymes. All are palindromic
# except BsaI (Type IIS, Golden Gate); non-palindromic sites are searched on
# both strands. Presence inside a designed CDS does not itself break
# anything -- it only matters if a later classical digest step would use
# that same enzyme, which is why this is reported, not silently "fixed" by
# guessing a synonymous codon the researcher did not ask for.
RESTRICTION_SITES = {
    "EcoRI": "GAATTC", "BamHI": "GGATCC", "HindIII": "AAGCTT", "XhoI": "CTCGAG",
    "NdeI": "CATATG", "NcoI": "CCATGG", "XbaI": "TCTAGA", "SpeI": "ACTAGT",
    "PstI": "CTGCAG", "SalI": "GTCGAC", "KpnI": "GGTACC", "SacI": "GAGCTC",
    "NotI": "GCGGCCGC", "SmaI": "CCCGGG", "BsaI": "GGTCTC",
}

# Known promoter/expression-system labels this module can recognize and
# report by name. Anything else present in a backbone is simply not named;
# it is never guessed.
_PROMOTER_LABELS = {"T7": "T7 (IPTG-inducible)", "Gal1/10 promoter": "GAL1/10 (galactose-inducible)",
                     "Polyhedrin promoter": "Polyhedrin (baculovirus-infected insect cells)"}

_COMPLEMENT = str.maketrans("ACGT", "TGCA")


# Neutral at pH 7.4, so a scar made only of these changes the length and the mass and not the
# net charge. A handoff said a Ser-Asn scar changed "length and net charge", which is the kind
# of caveat that sounds right and is computed from nothing.
_NEUTRAL_AT_PH_7_4 = set("GAVLIPFWMSTCYNQH")


def _cleavage_note(fusion_partners, cleavage, scar):
    """What the researcher is owed about this backbone's protease, given its tag.

    SUMO's reason for existing as a fusion partner is that its own protease recognises the
    folded SUMO domain and cuts at its C-terminus, releasing the mature peptide with no residue
    left behind. A backbone that carries SUMO and cleaves with TEV keeps the bulk and loses
    that, which is a real tradeoff and was presented as none: a handoff recorded a His6-SUMO
    fusion cleaved by TEV, left an SN scar on the mature peptide, and described the scar's
    consequences without noting that the tag already on the construct has a scarless option.

    Read from what was re-derived from this vector's own sequence -- the tag signature and the
    TEV motif -- never from the vector's name. Stated as a tradeoff, not a correction: the
    backbone is what it is, and swapping protease or vector is the researcher's call.
    """
    note = {}
    if scar:
        residues = sorted(set(scar))
        note["scar_changes"] = ("length and mass" if all(r in _NEUTRAL_AT_PH_7_4 for r in residues)
                                else "length, mass and net charge")
        note["scar_residues"] = scar
    if "SUMO" in (fusion_partners or []) and "TEV" in str(cleavage):
        note["tag_and_protease"] = (
            "This backbone carries a SUMO fusion and its confirmed cleavage site is TEV, which "
            "leaves the scar above on the mature peptide. SUMO's own protease (Ulp1/SUMO "
            "protease) recognises the folded SUMO domain and cuts at its C-terminus, releasing "
            "the peptide with no added residues -- that scarless release is the usual reason "
            "for choosing SUMO over a linear-epitope tag. Using TEV here keeps SUMO's size and "
            "solubility contribution and gives up the scarless end. Worth deciding on: a vector "
            "with the SUMO site, or accepting the scar deliberately.")
    return note or None


def _revcomp(dna):
    return dna.translate(_COMPLEMENT)[::-1]


def codon_optimize(peptide: str, host: str = "ecoli") -> str:
    """Majority-codon CDS for one linear peptide in the given host, plus a stop.

    Self-verifying: translates its own output back with the standard table
    and asserts it reproduces the input exactly before returning anything.
    """
    from Bio.Seq import Seq
    if host not in HOST_CODON_TABLES:
        raise ValueError(f"Unsupported host '{host}'. Supported: {', '.join(HOST_CODON_TABLES)}.")
    table = HOST_CODON_TABLES[host]
    peptide = peptide.strip().upper()
    if not peptide:
        raise ValueError("No peptide sequence was supplied to design.")
    invalid = sorted(set(peptide) - set(table["codons"]))
    if invalid:
        raise ValueError(f"Unsupported residue(s) for standard codon optimization: {', '.join(invalid)}. Only the 20 standard amino acids are supported.")
    dna = "".join(table["codons"][residue] for residue in peptide) + table["stop"]
    check = str(Seq(dna).translate(table=1, to_stop=True))
    if check != peptide:
        raise RuntimeError("Internal codon-optimization self-check failed; refusing to return an unverified CDS.")
    return dna


def scan_restriction_sites(dna: str):
    """Every hit for the curated enzyme set, 0-based positions on the + strand.

    A palindromic site (most of this list) reads identically on both strands
    at the same physical location; that is one real cut site, not two, so it
    is reported once. A non-palindromic site (e.g. BsaI) is reported once per
    strand it actually occurs on, since those are genuinely different sites.
    """
    dna = dna.upper()
    seen = set()
    hits = []
    for enzyme, site in RESTRICTION_SITES.items():
        for strand, sequence in (("+", dna), ("-", _revcomp(dna))):
            start = sequence.find(site)
            while start >= 0:
                position = start if strand == "+" else len(dna) - start - len(site)
                key = (enzyme, position)
                if key not in seen:
                    seen.add(key)
                    hits.append({"enzyme": enzyme, "site": site, "strand": strand, "position_0based": position})
                start = sequence.find(site, start + 1)
    return sorted(hits, key=lambda h: (h["position_0based"], h["enzyme"]))


# The two vector-side LIC adapter labels this design route requires, plus
# the anchor feature used to establish -- not assume -- the reading frame.
# Their real sequence and position are never hardcoded here; both are read
# from whatever backbone GenBank record is actually supplied, so this stays
# correct across the whole real vector family, not just one bundled file.
_JUNCTION_LABELS = ("Lic_v1_For", "Lic_v1_rev")
_FRAME_ANCHOR_LABEL = "His6 tag"
_TEV_MOTIF = "ENLYFQ"


def _labeled(record, label):
    return next(((f, int(f.location.start), int(f.location.end)) for f in record.features
                 if (f.qualifiers.get("label") or [None])[0] == label), None)


def _promoter_context(record):
    found = [name for label, name in _PROMOTER_LABELS.items() if _labeled(record, label)]
    return ", ".join(found) if found else "not identified from this backbone's annotation"


def design_lic_fusion_insert(backbone_text: str, peptide: str, candidate_id: str, host: str = "ecoli"):
    """Splice a codon-optimized CDS between a backbone's own real LIC adapters.

    Requires the backbone to carry Lic_v1_For/Lic_v1_rev features immediately
    adjacent to each other, AND a 'His6 tag' feature upstream of them whose
    distance to Lic_v1_For is a whole number of codons -- this is how the
    reading frame is established, not assumed. Checked against every real,
    fetched member of this vector family available at the time this was
    written (E. coli, S. cerevisiae and baculovirus/insect variants all hold
    this same relationship). Any backbone missing either requirement raises
    a clear error naming what is missing instead of silently proceeding.
    """
    from Bio import SeqIO
    from Bio.Seq import Seq
    from Bio.SeqFeature import SeqFeature, FeatureLocation
    record = SeqIO.read(io.StringIO(backbone_text), "genbank")
    backbone_dna = str(record.seq).upper()

    located = {}
    for feature in record.features:
        label = (feature.qualifiers.get("label") or [None])[0]
        if label in _JUNCTION_LABELS and label not in located:
            located[label] = (int(feature.location.start), int(feature.location.end))
    missing = [label for label in _JUNCTION_LABELS if label not in located]
    if missing:
        raise ValueError("This backbone does not carry the required LIC junction feature(s) " + ", ".join(missing) + ". This design route only supports a backbone with real Lic_v1_For/Lic_v1_rev adapters (e.g. the bundled '1S', '14C' or '12-URA-B' vectors); import a supported reference first, or use a different production route.")
    for_start, for_end = located["Lic_v1_For"]
    rev_start, rev_end = located["Lic_v1_rev"]
    if for_end != rev_start:
        raise ValueError("The backbone's Lic_v1_For and Lic_v1_rev adapters are not immediately adjacent in this record; this splice point could not be located unambiguously, so no insert was assembled.")

    anchor = _labeled(record, _FRAME_ANCHOR_LABEL)
    if not anchor:
        raise ValueError(f"This backbone has no '{_FRAME_ANCHOR_LABEL}' feature to establish its reading frame from. This design route requires that anchor (present on the supported E. coli/S. cerevisiae/insect MacroLab vectors with an N-terminal His-tag); an untagged or differently-tagged backbone is not yet supported here.")
    _, his6_start, his6_end = anchor
    frame_offset = for_start - his6_start
    if frame_offset < 0 or frame_offset % 3:
        raise ValueError("This backbone's His6 tag and LIC junction are not a whole number of codons apart; the reading frame could not be safely established, so no insert was assembled rather than risk an out-of-frame construct.")

    insert_cds = codon_optimize(peptide, host)
    cut = for_end
    new_dna = backbone_dna[:cut] + insert_cds + backbone_dna[cut:]
    shift = len(insert_cds)

    def shifted_location(location):
        parts = []
        for part in location.parts:
            start, end = int(part.start), int(part.end)
            if start >= cut:
                start, end = start + shift, end + shift
            elif end > cut:
                raise ValueError("An existing backbone feature straddles the insertion point; this splice cannot preserve it and was refused rather than silently corrupted.")
            parts.append(FeatureLocation(start, end, strand=part.strand))
        return parts[0] if len(parts) == 1 else sum(parts[1:], parts[0])

    # Fusion-region context (His6 through the LIC junction) is read from
    # whatever is actually annotated there, never assumed from a vector name.
    # Vector authors do not always give the fusion partner its own labeled
    # feature (the bundled '1S' file names it only in a free-text COMMENT,
    # not a feature label) -- where that happens, a short, distinctive
    # sequence signature actually re-derived from a real translated fusion
    # (not merely believed from the vector's name) is used as direct
    # evidence instead, exactly like the TEV-site check below.
    fusion_labels = [(f.qualifiers.get("label") or [""])[0] for f in record.features
                      if his6_start <= int(f.location.start) < for_start]
    tag_keywords = {"sumo": "SUMO", "mbp": "MBP", "mocr": "Mocr", "thioredoxin": "Thioredoxin", "strep": "StrepII"}
    fusion_region_translation = str(Seq(backbone_dna[his6_end:for_end]).translate(table=1))
    tag_sequence_signatures = {"MSDSEVNQEAKPEVKPEVKPET": "SUMO"}  # yeast Smt3/SUMO N-terminus, confirmed by direct translation of the bundled '1S' vector
    fusion_partners = sorted({name for key, name in tag_keywords.items() if any(key in l.lower() for l in fusion_labels)}
                              | {name for signature, name in tag_sequence_signatures.items() if signature in fusion_region_translation})
    tev_match = re.search(_TEV_MOTIF, fusion_region_translation)

    new_features = []
    for feature in record.features:
        feature.location = shifted_location(feature.location)
        new_features.append(feature)
    insert_feature = SeqFeature(FeatureLocation(cut, cut + shift, strand=1), type="CDS",
        qualifiers={"label": [f"{candidate_id} (designed insert, unverified)"],
                    "codon_start": ["1"], "transl_table": ["1"],
                    "translation": [peptide],
                    "note": [f"Codon-optimized for {HOST_CODON_TABLES[host]['name']} (majority-codon table); computationally verified in-frame; not synthesized or experimentally confirmed."]})
    new_features.append(insert_feature)
    new_features.sort(key=lambda f: int(f.location.start))
    record.features = new_features
    record.seq = Seq(new_dna)
    original_name = record.name or "construct"
    record.id = (record.id or "construct") + "+" + candidate_id
    # The LOCUS name (not .id) is what sequence-viewer UIs display as the
    # record's title, so it must carry the candidate id -- otherwise every
    # designed construct built off the same backbone renders with the same
    # bare backbone name (e.g. "14S") and is indistinguishable from the
    # unmodified reference or from a sibling construct on the same vector.
    record.name = f"{candidate_id}_{original_name}"[:20]
    record.annotations["molecule_type"] = "DNA"
    record.annotations["topology"] = "circular"

    # Self-check: re-derive the fusion junction translation from the FINAL
    # spliced sequence itself (not from assumptions), bounded exactly to the
    # verified His6-tag frame through the end of the inserted stop codon.
    # Anything past that boundary is the vector's own leftover stuffer tail,
    # not part of this construct's coding frame, and is deliberately excluded
    # so it cannot be mistaken for a premature stop in the actual fusion.
    junction = str(Seq(new_dna[his6_start:cut + shift]).translate(table=1))
    if junction.count("*") != 1 or not junction.endswith("*"):
        raise RuntimeError("Internal frame self-check failed: the fusion junction does not translate to exactly one stop codon at the designed insert's end; refusing to return an unverified construct.")
    if peptide not in junction:
        raise RuntimeError("Internal frame self-check failed: the designed peptide does not translate correctly in the assembled construct; refusing to return it.")
    if not junction.startswith("HHHHHH") and not junction.startswith("MHHHHHH"):
        raise RuntimeError("Internal frame self-check failed: the anchor region does not translate as a His6 tag; refusing to return an unverified construct.")

    if tev_match:
        cleaved_at = his6_end + (tev_match.end() * 3)  # 0-based DNA position right after the Q codon
        scar = str(Seq(new_dna[cleaved_at:cut]).translate(table=1))
        cleavage = "TEV protease (ENLYFQ↓), confirmed by re-translating this backbone's own fusion region"
    else:
        scar = None
        cleavage = "Not confirmed by re-translating this backbone's fusion region (no ENLYFQ TEV motif found there); consult the vector's original documentation for its intended cleavage protease/site"

    buffer = io.StringIO()
    with warnings.catch_warnings():
        # The original ApE-authored files carry a cosmetic over-length
        # qualifier name; this is not a defect in the assembled sequence.
        warnings.simplefilter("ignore")
        SeqIO.write(record, buffer, "genbank")
    return {
        "genbank_text": buffer.getvalue(),
        "length_bp": len(new_dna),
        # The insert itself, not only its length. A researcher who said they wanted a plasmid
        # map "拿去给合成公司做基因合成" was handed a link to an interactive picture; the
        # sequence a synthesis company actually quotes on existed, annotated, inside a 5.7 kb
        # record nobody named as the thing to send. Ordering the whole backbone costs orders
        # of magnitude more than ordering the insert and cloning it in.
        "insert_cds": insert_cds,
        "insert_cds_bp": len(insert_cds),
        "insert_coordinates_0based": {"start": cut, "end": cut + shift},
        "n_terminal_fusion_scar_after_cleavage": scar,
        "cleavage_note": _cleavage_note(fusion_partners, cleavage, scar),
        "n_terminal_fusion_partners": fusion_partners or None,
        "restriction_sites_in_insert": scan_restriction_sites(insert_cds),
        "host_organism": HOST_CODON_TABLES[host]["name"],
        "expression_system": _promoter_context(record),
        "codon_strategy": f"majority-codon (single highest-frequency {HOST_CODON_TABLES[host]['name']} codon per residue), not full codon-harmonization",
        "cleavage": cleavage,
        "verification": "Translated from the final assembled sequence itself: in-frame from the backbone's own His6-tag anchor through the designed insert, no premature stop, exact peptide match.",
        "not_verified": ["synthesis", "transformation", "expression yield", "solubility", "cleavage efficiency", "mature peptide recovery", "biological activity"],
    }
