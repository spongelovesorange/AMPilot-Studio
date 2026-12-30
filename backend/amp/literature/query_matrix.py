from __future__ import annotations

from typing import Iterable


AMP_CORE_QUERIES = [
    "antimicrobial peptide database",
    "antimicrobial peptide review",
    "host defense peptide antimicrobial peptide review",
    "antimicrobial peptide MIC hemolysis cytotoxicity",
    "antimicrobial peptide serum stability salt protease",
    "antimicrobial peptide antibiofilm biofilm",
    "antimicrobial peptide structure activity relationship toxicity",
    "antimicrobial peptide machine learning benchmark",
    "antimicrobial peptide APD DRAMP DBAASP database",
    "antimicrobial peptide LAMP dbAMP CAMP database",
    "antimicrobial peptide therapeutic development review",
    "antimicrobial peptide resistance mechanism review",
    "antimicrobial peptide pharmacokinetics delivery review",
    "antimicrobial peptide mechanism membrane review",
    "antimicrobial peptide peptide database curation",
    "antimicrobial peptide assay condition reproducibility",
    "antimicrobial peptide toxicity selectivity review",
    "antimicrobial peptide stability review",
    "antimicrobial peptide delivery system review",
    "antimicrobial peptide biomedical application review",
    "antimicrobial peptide preclinical formulation review",
    "antimicrobial peptide translational delivery challenge",
    "antimicrobial peptide local delivery review",
    "antimicrobial peptide biomaterial application review",
]


AMP_FORMULATION_QUERIES = [
    "antimicrobial peptide formulation hydrogel stability release",
    "antimicrobial peptide wound dressing formulation hydrogel",
    "antimicrobial peptide nanoparticle delivery stability toxicity",
    "antimicrobial peptide liposome formulation hemolysis release",
    "antimicrobial peptide polymer film coating surface activity",
    "antimicrobial peptide surface immobilization coating material",
    "antimicrobial peptide catheter coating biofilm formulation",
    "antimicrobial peptide topical formulation cream ointment",
    "antimicrobial peptide cream formulation stability solubility",
    "antimicrobial peptide cream skin serum protein binding",
    "antimicrobial peptide cream hemolysis aggregation",
    "antimicrobial peptide ointment formulation stability",
    "antimicrobial peptide ointment topical wound infection",
    "antimicrobial peptide ointment bioavailability skin penetration",
    "antimicrobial peptide semisolid formulation pH stability",
    "antimicrobial peptide chitosan hydrogel delivery",
    "antimicrobial peptide alginate hydrogel release",
    "antimicrobial peptide PLGA nanoparticle delivery",
    "antimicrobial peptide lipid nanoparticle delivery",
    "antimicrobial peptide silica nanoparticle delivery",
    "antimicrobial peptide gold nanoparticle conjugate toxicity",
    "antimicrobial peptide polymer nanoparticle formulation",
    "antimicrobial peptide electrospun nanofiber wound dressing",
    "antimicrobial peptide collagen scaffold hydrogel",
    "antimicrobial peptide cellulose dressing release",
    "antimicrobial peptide PEGylation stability formulation",
    "antimicrobial peptide peptide self assembly hydrogel",
    "antimicrobial peptide emulsion formulation topical",
    "antimicrobial peptide contact lens coating",
    "antimicrobial peptide dental material coating",
    "antimicrobial peptide implant coating material",
    "antimicrobial peptide food packaging film",
    "antimicrobial peptide agricultural formulation delivery",
    "antimicrobial peptide salt serum protease formulation stability",
    "antimicrobial peptide pH stability formulation",
    "antimicrobial peptide aggregation solubility formulation",
    "antimicrobial peptide excipient compatibility formulation",
    "antimicrobial peptide controlled release formulation",
    "antimicrobial peptide sustained release hydrogel",
    "antimicrobial peptide local delivery formulation",
    "antimicrobial peptide carrier matrix binding release",
    "antimicrobial peptide delivery system",
    "antimicrobial peptide biomaterial delivery",
    "antimicrobial peptide drug delivery system",
    "antimicrobial peptide local delivery wound infection",
    "antimicrobial peptide topical delivery skin infection",
    "antimicrobial peptide transdermal delivery",
    "antimicrobial peptide mucosal delivery formulation",
    "antimicrobial peptide oral delivery formulation",
    "antimicrobial peptide pulmonary delivery formulation",
    "antimicrobial peptide ocular delivery contact lens",
    "antimicrobial peptide buccal formulation",
    "antimicrobial peptide nasal formulation",
    "antimicrobial peptide injectable depot formulation",
    "antimicrobial peptide in situ gel formulation",
    "antimicrobial peptide thermosensitive hydrogel",
    "antimicrobial peptide self healing hydrogel",
    "antimicrobial peptide injectable hydrogel",
    "antimicrobial peptide composite hydrogel",
    "antimicrobial peptide nanocomposite hydrogel",
    "antimicrobial peptide gelatin hydrogel",
    "antimicrobial peptide hyaluronic acid hydrogel",
    "antimicrobial peptide dextran hydrogel",
    "antimicrobial peptide PEG hydrogel",
    "antimicrobial peptide PVA hydrogel",
    "antimicrobial peptide fibrin hydrogel",
    "antimicrobial peptide chitosan dressing",
    "antimicrobial peptide alginate dressing",
    "antimicrobial peptide collagen dressing",
    "antimicrobial peptide gelatin scaffold",
    "antimicrobial peptide silk fibroin scaffold",
    "antimicrobial peptide decellularized matrix scaffold",
    "antimicrobial peptide electrospun scaffold",
    "antimicrobial peptide PCL nanofiber",
    "antimicrobial peptide PLA nanofiber",
    "antimicrobial peptide polyurethane film",
    "antimicrobial peptide silicone coating",
    "antimicrobial peptide titanium implant coating",
    "antimicrobial peptide hydroxyapatite coating",
    "antimicrobial peptide orthopedic implant coating",
    "antimicrobial peptide dental implant coating",
    "antimicrobial peptide bone cement",
    "antimicrobial peptide catheter coating",
    "antimicrobial peptide catheter lock formulation",
    "antimicrobial peptide urinary catheter coating",
    "antimicrobial peptide central venous catheter coating",
    "antimicrobial peptide contact lens hydrogel",
    "antimicrobial peptide intraocular lens coating",
    "antimicrobial peptide dental resin",
    "antimicrobial peptide periodontal delivery",
    "antimicrobial peptide oral biofilm delivery",
    "antimicrobial peptide enamel coating",
    "antimicrobial peptide food packaging coating",
    "antimicrobial peptide edible film",
    "antimicrobial peptide active packaging",
    "antimicrobial peptide agricultural spray formulation",
    "antimicrobial peptide plant protection formulation",
    "antimicrobial peptide aquaculture delivery",
    "antimicrobial peptide veterinary formulation",
    "antimicrobial peptide niosome formulation",
    "antimicrobial peptide ethosome formulation",
    "antimicrobial peptide transfersome formulation",
    "antimicrobial peptide solid lipid nanoparticle",
    "antimicrobial peptide nanostructured lipid carrier",
    "antimicrobial peptide polymeric micelle",
    "antimicrobial peptide cyclodextrin complex",
    "antimicrobial peptide dendrimer delivery",
    "antimicrobial peptide carbon nanotube delivery",
    "antimicrobial peptide graphene oxide delivery",
    "antimicrobial peptide metal organic framework delivery",
    "antimicrobial peptide mesoporous silica delivery",
    "antimicrobial peptide calcium phosphate nanoparticle",
    "antimicrobial peptide magnetic nanoparticle",
    "antimicrobial peptide silver nanoparticle conjugate",
    "antimicrobial peptide gold nanoparticle delivery",
    "antimicrobial peptide exosome delivery",
    "antimicrobial peptide extracellular vesicle delivery",
    "antimicrobial peptide vesicle formulation",
    "antimicrobial peptide encapsulation efficiency",
    "antimicrobial peptide release kinetics",
    "antimicrobial peptide sustained release coating",
    "antimicrobial peptide immobilization chemistry coating",
    "antimicrobial peptide covalent immobilization surface",
    "antimicrobial peptide layer by layer coating",
    "antimicrobial peptide polydopamine coating",
    "antimicrobial peptide plasma polymerization coating",
    "antimicrobial peptide solubility excipient",
    "antimicrobial peptide excipient interaction",
    "antimicrobial peptide preservative compatibility",
    "antimicrobial peptide buffer stability",
    "antimicrobial peptide lyophilization formulation",
    "antimicrobial peptide spray drying formulation",
    "antimicrobial peptide protease resistant delivery",
    "antimicrobial peptide serum protein binding formulation",
    "antimicrobial peptide endotoxin binding formulation caveat",
    "antimicrobial peptide hemocompatibility formulation",
    "antimicrobial peptide immunogenicity formulation review",
    "antimicrobial peptide cytotoxicity carrier formulation",
    "antimicrobial peptide antibiofilm coating review",
    "antimicrobial peptide MRSA wound dressing",
    "antimicrobial peptide burn wound dressing",
    "antimicrobial peptide diabetic wound dressing",
    "antimicrobial peptide chronic wound hydrogel",
]


FORMULATION_CONCERN_TERMS = [
    "release",
    "stability",
    "aggregation",
    "solubility",
    "hemolysis",
    "cytotoxicity",
    "serum",
    "salt",
    "protease",
    "biofilm",
    "surface adsorption",
    "matrix binding",
    "encapsulation",
    "immobilization",
    "hemocompatibility",
    "local tolerance",
    "protein binding",
    "excipient interaction",
]


SOURCE_ALIASES = {
    "all": ["pubmed", "europe_pmc", "crossref", "semantic_scholar", "openalex", "biorxiv", "medrxiv"],
    "official": ["pubmed", "europe_pmc", "crossref", "openalex", "biorxiv", "medrxiv"],
    "broad": ["pubmed", "europe_pmc", "crossref", "semantic_scholar", "openalex", "biorxiv", "medrxiv"],
    "fast": ["pubmed", "europe_pmc", "crossref", "openalex"],
}


def dedupe_queries(queries: Iterable[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for query in queries:
        cleaned = " ".join(str(query or "").split())
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            out.append(cleaned)
    return out


def select_query_budget(queries: Iterable[str], budget: int | None = None) -> list[str]:
    deduped = dedupe_queries(queries)
    if budget is None or int(budget or 0) <= 0:
        return deduped
    return deduped[: max(1, int(budget))]


def amp_literature_queries(*, include_formulation_context: bool = True, budget: int | None = None) -> list[str]:
    queries = list(AMP_CORE_QUERIES)
    if include_formulation_context:
        queries.extend(AMP_FORMULATION_QUERIES)
    return select_query_budget(queries, budget)


def formulation_literature_queries(*, budget: int | None = None) -> list[str]:
    return select_query_budget(AMP_FORMULATION_QUERIES, budget)


def resolve_literature_sources(sources: Iterable[str] | None, default: str = "fast") -> list[str]:
    raw = [str(item or "").strip().lower() for item in (sources or []) if str(item or "").strip()]
    if not raw:
        raw = [default]
    resolved: list[str] = []
    for source in raw:
        resolved.extend(SOURCE_ALIASES.get(source, [source]))
    return dedupe_queries(resolved)


def query_matrix_summary() -> dict[str, object]:
    return {
        "schema": "ampilot_literature_query_matrix_v1",
        "amp_core_query_count": len(dedupe_queries(AMP_CORE_QUERIES)),
        "formulation_query_count": len(dedupe_queries(AMP_FORMULATION_QUERIES)),
        "formulation_concerns": list(FORMULATION_CONCERN_TERMS),
        "source_aliases": {key: list(value) for key, value in SOURCE_ALIASES.items()},
        "policy": "metadata and abstract only; no restricted full text or operational protocols",
    }
