"""Which broad class a tested organism belongs to.

"MIC" pooled across every organism anyone ever tested is the endpoint a reviewer
distrusts first, and rightly: the same peptide's value against Escherichia coli and
against Candida albicans are answers to different questions. The catalogue records
the organism for every reading, so the readings can be split into classes that are
at least internally comparable.

Classification is by genus, with named exceptions for the abbreviations and older
names the source databases use. Anything unrecognised is returned as "other" and is
counted, never guessed into a class: a wrong class is worse than an absent one,
because it would be averaged into a number someone reads as specific.
"""
from __future__ import annotations

import re


def target_term_named(text: str, term: str) -> bool:
    """Match model target labels without finding Candida inside 'candidates'."""
    term = str(term or "").casefold().strip()
    if not term:
        return False
    # English labels need token boundaries; Chinese names may be embedded in prose.
    pattern = re.escape(term)
    if term == "candida":
        pattern = r"(?:anti[- ]?)?candida(?:l|s)?"
    elif term == "fungal":
        pattern = r"(?:anti[- ]?)?fungal"
    if re.search(r"[a-z]", term):
        pattern = r"(?<![a-z])" + pattern + r"(?![a-z])"
    return bool(re.search(pattern, str(text or "").casefold()))


def antimicrobial_target_context(text: str) -> str:
    """Exclude explicitly labelled production-host mentions from assay targets.

    Preserve the original research context elsewhere. This only removes the host
    phrase, so a separate 'against E. coli' mention still names an assay target.
    """
    text = str(text or "")
    ecoli = r"(?:E\.?\s*coli|Escherichia\s+coli)"
    modifiers = r"(?:(?:standard|non-pathogenic|laboratory|lab|strain|a|an)\s+){0,6}"
    prefix = r"(?:\b(?:recombinant\s+)?(?:production|expression)\s+(?:host\s*[:=]?\s*|in\s+)|\bhost\s*[:=]\s*)"
    text = re.sub(prefix + modifiers + ecoli, "[production host omitted from assay target]", text, flags=re.I)
    text = re.sub(ecoli + r"\s+(?:(?:is|as|only|the|a|an)\s+)*(?:production|expression)\s+host\b",
                  "[production host omitted from assay target]", text, flags=re.I)
    return text

GRAM_NEGATIVE_GENERA = {
    "escherichia", "shigella", "salmonella", "klebsiella", "enterobacter", "citrobacter",
    "cronobacter", "serratia", "proteus", "providencia", "morganella", "yersinia",
    "pseudomonas", "acinetobacter", "stenotrophomonas", "burkholderia", "ralstonia",
    "achromobacter", "alcaligenes", "moraxella", "neisseria", "haemophilus", "pasteurella",
    "mannheimia", "bordetella", "brucella", "legionella", "campylobacter", "helicobacter",
    "vibrio", "aliivibrio", "listonella", "photobacterium", "aeromonas", "plesiomonas",
    "edwardsiella", "xanthomonas", "xylella", "erwinia", "pectobacterium", "dickeya",
    "pantoea", "agrobacterium", "rhizobium", "sinorhizobium", "chromobacterium",
    "psychrobacter", "elizabethkingia", "flavobacterium", "sphingomonas", "zymomonas",
    "bacteroides", "parabacteroides", "prevotella", "porphyromonas", "fusobacterium",
    "veillonella", "akkermansia", "lelliottia", "kluyvera", "raoultella", "franconibacter",
    "paraburkholderia", "methylobacterium", "shewanella", "lysobacter", "borreliella",
}
GRAM_POSITIVE_GENERA = {
    "staphylococcus", "streptococcus", "enterococcus", "lactococcus", "leuconostoc",
    "pediococcus", "weissella", "lactobacillus", "lacticaseibacillus", "latilactobacillus",
    "limosilactobacillus", "ligilactobacillus", "loigolactobacillus", "lapidilactobacillus",
    "companilactobacillus", "levilactobacillus", "lactiplantibacillus", "carnobacterium",
    "bacillus", "niallia", "cytobacillus", "alkalihalobacillus", "geobacillus",
    "parageobacillus", "paenibacillus", "brevibacillus", "lysinibacillus", "listeria",
    "micrococcus", "kocuria", "rothia", "aerococcus", "planococcus", "brochothrix",
    "clostridium", "clostridioides", "corynebacterium", "cutibacterium", "propionibacterium",
    "propionibacteria", "clavibacter", "curtobacterium", "microbacterium", "arthrobacter",
    "trueperella", "gardnerella", "actinomyces", "aggregatibacter", "streptomyces",
    "bifidobacterium", "blautia", "eubacterium", "collinsella", "roseburia", "ruminococcus",
    "exiguobacterium", "rhodococcus", "gemella", "leifsonia",
}
FUNGAL_GENERA = {
    "candida", "saccharomyces", "cryptococcus", "aspergillus", "penicillium", "fusarium",
    "trichoderma", "trichophyton", "trichosporon", "microsporum", "epidermophyton",
    "malassezia", "rhodotorula", "pichia", "yarrowia", "kluyveromyces", "debaryomyces",
    "zygosaccharomyces", "schizosaccharomyces", "meyerozyma", "goffeauzyma", "geotrichum",
    "neurospora", "botrytis", "sclerotinia", "alternaria", "cladosporium", "curvularia",
    "bipolaris", "colletotrichum", "verticillium", "rhizoctonia", "rhizopus", "mucor",
    "lichtheimia", "ustilago", "magnaporthe", "pyricularia", "gaeumannomyces", "nectria",
    "histoplasma", "paracoccidioides", "sporothrix", "lomentospora", "scedosporium",
    "aureobasidium", "beauveria", "metarhizium", "zymoseptoria", "mycosphaerella",
    "batrachochytrium", "eurotium", "syspastospora", "arthroderma", "phytophthora", "pythium",
}
# Acid-fast bacteria, wall-less bacteria, protozoa and parasites. They are named so a
# reader can see they were excluded on purpose rather than missed.
EXCLUDED_GENERA = {
    "mycobacterium", "nocardia", "mycoplasma", "acholeplasma", "spiroplasma", "ureaplasma",
    "chlamydia", "treponema", "leishmania", "trypanosoma", "plasmodium", "trichomonas",
    "perkinsus", "philasterides", "miamiensis", "caenorhabditis", "spodoptera", "rhodnius",
}
# Abbreviations and retired names the source databases still carry.
# Naming the class outright, which is how a drug record states an indication when it is not
# organism-specific: a launched lipopeptide's indications read "Gram-positive bacterial
# infection" and no genus lookup can catch that, so it classified as "other".
CLASS_NAMED = {
    "gram-positive bacterial infection": "gram_positive", "gram positive bacterial infection": "gram_positive",
    "gram-positive infection": "gram_positive", "gram positive infection": "gram_positive",
    "gram-negative bacterial infection": "gram_negative", "gram negative bacterial infection": "gram_negative",
    "gram-negative infection": "gram_negative", "gram negative infection": "gram_negative",
}

ALIASES = {
    "mrsa": "gram_positive", "mssa": "gram_positive", "mrsp": "gram_positive",
    "vref": "gram_positive", "m. lysodeikticus": "gram_positive", "s. lutea": "gram_positive",
    "m. luteus": "gram_positive", "s.aureus": "gram_positive", "s. aureus": "gram_positive",
    "b. subtilis": "gram_positive", "s. faecalis": "gram_positive", "s. fecalis": "gram_positive",
    "l. lactis": "gram_positive", "s. lactis": "gram_positive", "s. bovis": "gram_positive",
    "s. sanguis": "gram_positive", "d. pneumoniae": "gram_positive", "m. citreus": "gram_positive",
    "b. pyocyaneus": "gram_negative", "b. dysenteriae": "gram_negative",
    "e. coli": "gram_negative", "e.coli": "gram_negative", "e. aerogenes": "gram_negative",
    "e. carotovora": "gram_negative", "p. vulgaris": "other",  # Proteus or Primula; ambiguous
    "mdrpa": "gram_negative", "mdrpad": "gram_negative", "pao": "gram_negative",
    "p. maltophilia": "gram_negative", "x. maltophilia": "gram_negative",
    "s. typhi": "gram_negative", "s. typhimurium": "gram_negative", "s. paratyphi": "gram_negative",
    "s. typhosa": "gram_negative", "s. newport": "gram_negative", "s. minnesota": "gram_negative",
    "staphylococcus typhi": "other",  # a source's own contradiction; not resolved here
    "c. albicans": "fungus", "c.albicans": "fungus", "s. cerevisiae": "fungus",
    "m. albicans": "fungus", "m. albican": "fungus", "canidia albican": "fungus",
    "s. mould": "fungus", "slime mold": "other",
}
# A reading taken against a human cell line is a cytotoxicity assay, not growth inhibition, and
# the precomputed minimum used to take the smallest value without asking which organism it came
# from. The named-tumour branches below are what separates them.
#
# The three bare initial branches that used to lead this -- ^h\.\s, ^j\.\s, ^o\.\s -- were
# structurally wrong: a genus abbreviation beginning with H, J or O says nothing about being
# human. Measured over the whole shipped catalogue, 15 of the 17 branches matched nothing at all
# and the only two that matched anything matched exclusively microbial MIC readings --
# H. parasuis (6), H. sativum (2), H. somni, H. ducreyi, H. annosum, H. pulchellus, H. in,
# H. spp and O. cayaporum, 15 readings in total. Every one was a bacterial or fungal growth
# inhibition measurement being routed out of the MIC label set and into the cytotoxicity one,
# which has 273 training rows -- so the contamination was about 5% of that model's labels, in
# the direction that matters.
#
# What the prefixes were for is the tissue abbreviations the import used to carry, "H. breast"
# and "H. colon". None survives in the current catalogue, so they are matched explicitly by
# tissue word rather than by first letter, and H. sapiens by name.
HUMAN_TISSUE = (r"breast|colon|lung|liver|kidney|cervix|cervical|prostate|ovary|ovarian|skin"
                r"|blood|bone|brain|muscle|embryo|foreskin|gingival|oral|nasal|intestin")
HUMAN_CELL_LINE = re.compile(
    rf"^h\.\s(?:{HUMAN_TISSUE}|sapiens)|^m\.\s(?:skin|cells)|^human |homo sapiens"
    r"|carcinoma|adenocarcinoma|melanoma|leukemia|lymphoblastic|myeloma|glioblastoma"
    r"|neuroblastoma|sarcoma|epidermoid|hepatocarcinoma|pheochromocytoma"
    r"|fibroblast|keratinocyte|hepatocyte|erythrocyte", re.IGNORECASE)

CLASSES = ("gram_negative", "gram_positive", "fungus")


# The catalogue now carries the curator's own classification on every MIC reading --
# grp ("bacteria" / "fungi") and gram ("+" / "-") -- with organism name variants already
# merged and human cell lines removed. That is better evidence than reading a genus off
# a string, so it is used when present; this classifier remains for a reading that
# carries neither, and for any older catalogue.
def reading_class(entry: dict) -> str:
    """The class of one MIC reading, from its own curated fields where it has them."""
    group = str((entry or {}).get("grp") or "").strip().lower()
    gram = str((entry or {}).get("gram") or "").strip()
    if group in {"fungi", "fungus", "yeast"}:
        return "fungus"
    if group == "bacteria" and gram in {"+", "-"}:
        return "gram_positive" if gram == "+" else "gram_negative"
    return organism_class(str((entry or {}).get("org") or ""))


def organism_class(name: str) -> str:
    """One of gram_negative, gram_positive, fungus, human_cell_line, or other."""
    text = " ".join(str(name or "").strip().casefold().split())
    if not text:
        return "other"
    if HUMAN_CELL_LINE.search(text):
        return "human_cell_line"
    if text in ALIASES:
        return ALIASES[text]
    if text in CLASS_NAMED:
        return CLASS_NAMED[text]
    genus = re.split(r"[\s.]+", text)[0]
    if genus in EXCLUDED_GENERA:
        return "other"
    if genus in GRAM_NEGATIVE_GENERA:
        return "gram_negative"
    if genus in GRAM_POSITIVE_GENERA:
        return "gram_positive"
    if genus in FUNGAL_GENERA:
        return "fungus"
    return "other"
