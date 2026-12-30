"""What has already been tried in this kind of formulation, and what it reported.

The review this sits in used to open with per-candidate risk categories. A
researcher deciding whether to spend a month on a route asks something else
first: has anyone done this, with what carrier, and what happened? That question
is answerable from the indexed literature, and answering it is what actually
removes attempts from someone's schedule.

Two honest limits shape everything here.

The indexed cards carry a templated `claim` -- every literature record says some
variant of "discusses AMP formulation, carrier, delivery or material-context
evidence" -- so the claim text is worthless for both ranking and reading. The real
content is in `paper_title`, `evidence_snippet` (abstract opening) and the
structured tags, which is what this module reads and ranks on. The existing
FormulationSearchService scores against the claim, which is why relevant records
never surfaced.

And the tag that matters most, `activity_after_formulation`, is sparse: 547 cards
out of 17,038 carry it, 5 of the 416 ocular ones. That is a property of how the
index was tagged, not of the literature. So a route that has been used often and a
route with reported post-formulation activity are counted separately and never
merged, because presenting the first as the second would be the same mistake this
module exists to correct.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from runtime.project_paths import runtime_root

from .matrices import MATRIX_KEYWORDS, MatrixProfile
from runtime.deliverable_language import concern_label, space_cjk_and_latin

# Tags that mean the record says something about the peptide still working after
# it was formulated -- the ones worth a researcher's reading time first.
OUTCOME_TAGS = {"activity_after_formulation", "retained_activity"}

# Words that pin a record to one use environment, against words that merely say
# "a surface was involved". Scoring both alike returned 10,266 "precedents" for a
# contact lens question, most of them orthopedic implants and catheters -- a
# number that answers nothing. A distinctive hit makes a record same-environment;
# a generic one makes it same-technique, and those are reported apart.
DISTINCTIVE_WORDS = {
    "tear_film": ("contact lens", "ocular", "tear film", "tears", "cornea", "conjunctiv", "keratitis", "eye drop"),
    "wound_exudate": ("wound", "exudate", "ulcer", "burn", "dressing"),
    "serum": ("serum", "plasma", "bloodstream", "systemic"),
    "hydrogel_dressing": ("hydrogel", "alginate", "hyaluron", "carbomer", "carboxymethyl cellulose"),
    "material_surface": ("immobiliz", "immobilis", "grafted", "tethered", "covalent"),
    "saline_buffer": ("phosphate buffer", "saline"),
    "preserved_solution": ("multipurpose solution", "care solution", "contact lens case",
                           "polyhexanide", "phmb", "polyquaternium", "disinfecting solution"),
}

# Every card in this index is nominally an AMP-formulation record, but the index
# also caught reviews of ocular lubricants and implant materials that mention
# peptides in passing. Requiring the antimicrobial subject keeps the survey about
# the question being asked.
ON_TOPIC = ("antimicrobial", "antibacterial", "peptide", "amp ", "bacteri", "biofilm", "infection")

# Concerns that name a way a formulation goes wrong. A record carrying one is
# worth reading even when it reports success, because it says which failure mode
# the authors had to deal with.
FAILURE_CONCERNS = {
    "matrix_binding", "surface_adsorption", "stability_context", "protease_context",
    "serum_context", "solubility", "release_profile", "pH_context",
}


@dataclass(frozen=True)
class PrecedentRecord:
    """One published attempt at this kind of formulation."""

    evidence_id: str
    title: str
    snippet: str
    carriers: List[str]
    concerns: List[str]
    effects: List[str]
    year: str
    doi: str
    pmid: str
    url: str
    score: float
    # What the record establishes, at the level the index actually holds.
    summary_en: str
    summary_zh: str
    same_environment: bool
    reports_activity_after_formulation: bool
    # The indexed card holds a title and the opening of an abstract. The research
    # corpus holds the same paper split into passages. Only the second can be
    # opened and read, so a citation says which kind it is rather than implying
    # every one of them leads somewhere.
    source_id: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return {
            "evidence_id": self.evidence_id, "title": self.title, "snippet": self.snippet,
            "carriers": self.carriers, "concerns": self.concerns, "effects": self.effects,
            "year": self.year, "doi": self.doi, "pmid": self.pmid, "url": self.url,
            "summary_en": self.summary_en, "summary_zh": self.summary_zh,
            "same_environment": self.same_environment,
            "reports_activity_after_formulation": self.reports_activity_after_formulation,
            "source_id": self.source_id,
        }


@dataclass
class PrecedentSurvey:
    """How much this route has been travelled, and by whom."""

    matched: int = 0
    # Papers in this same use environment, against papers using the same
    # technique somewhere else. Reported apart so a catheter study is never
    # counted as precedent for an eye.
    same_environment: int = 0
    related_technique: int = 0
    # Carrier or matrix -> how many indexed papers used it for this kind of use.
    routes: List[tuple[str, int]] = field(default_factory=list)
    # The failure modes this body of work keeps having to deal with.
    recurring_concerns: List[tuple[str, int]] = field(default_factory=list)
    years: List[tuple[str, int]] = field(default_factory=list)
    closest: List[PrecedentRecord] = field(default_factory=list)
    # Counted apart from `matched` on purpose: see the module docstring.
    reporting_activity_after_formulation: int = 0
    # Two or three sentences saying what this body of work is, so the card opens
    # on a reading rather than on eight abstracts the reader has to reduce.
    digest_en: str = ""
    digest_zh: str = ""
    coverage_note_en: str = ""
    coverage_note_zh: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return {
            "matched": self.matched,
            "same_environment": self.same_environment,
            "related_technique": self.related_technique,
            "routes": [{"carrier": name, "papers": count} for name, count in self.routes],
            "recurring_concerns": [{"concern": name, "papers": count} for name, count in self.recurring_concerns],
            "years": [{"year": year, "papers": count} for year, count in self.years],
            "closest": [record.as_dict() for record in self.closest],
            "reporting_activity_after_formulation": self.reporting_activity_after_formulation,
            "digest_en": self.digest_en, "digest_zh": self.digest_zh,
            "coverage_note_en": self.coverage_note_en,
            "coverage_note_zh": self.coverage_note_zh,
        }


_CACHE: Dict[str, tuple[float, List[Mapping[str, Any]]]] = {}


def _evidence_rows(path: Optional[Path] = None) -> List[Mapping[str, Any]]:
    """Load the indexed cards as plain dicts.

    Deliberately not through the pydantic repository: this reads two text fields
    and four tag lists off 17,000 records, and validating every one of them into a
    model to do that costs more than the search.
    """
    source = Path(path) if path else runtime_root() / "formulation" / "formulation_evidence.json"
    if not source.exists():
        return []
    try:
        stamp = source.stat().st_mtime
    except OSError:
        return []
    cached = _CACHE.get(str(source))
    if cached and cached[0] == stamp:
        return cached[1]
    try:
        payload = json.loads(source.read_text(encoding="utf-8"))
    except Exception:
        return []
    rows = payload.get("evidence", []) if isinstance(payload, dict) else payload
    rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    _CACHE[str(source)] = (stamp, rows)
    return rows


# PubMed titles carry inline markup for italicised species names, and the index
# stored it verbatim: a card rendered "<i>Pseudomonas aeruginosa</i>" as those
# literal characters. Stripped once here so the model, the report and the card
# all get the same clean text.
_TAG = re.compile(r"</?[a-zA-Z][^>]{0,40}>")
_ENTITY = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'", "&apos;": "'", "&nbsp;": " "}


def _plain_text(value: Any) -> str:
    text = _TAG.sub("", str(value or ""))
    for entity, char in _ENTITY.items():
        text = text.replace(entity, char)
    return re.sub(r"\s+", " ", text).strip()


def _summary(row: Mapping[str, Any], chinese: bool) -> str:
    """What this record can honestly be said to say, at the level the index holds.

    Most of these are metadata: a title, the opening of an abstract, and tags.
    That does not contain the paper's formulation conclusion, and writing one from
    a title would be invention. So this states what the record does establish --
    the carrier, the concerns the work touches, and whether an outcome was tagged
    -- and says plainly that the conclusion needs the full text.
    """
    carriers = [_plain_text(term) for term in (row.get("carrier_or_matrix_terms") or [])][:3]
    # Named in the reader's language. The Chinese branch below used to join these English
    # words into a Chinese sentence: "涉及 surface adsorption、matrix binding".
    concerns = [concern_label(str(tag), chinese) for tag in (row.get("concern_tags") or [])
                if tag in FAILURE_CONCERNS][:3]
    outcome = bool(OUTCOME_TAGS & set(row.get("effect_tags") or []))
    if chinese:
        parts = []
        parts.append("用了 " + "、".join(carriers) if carriers else "索引未记录载体")
        if concerns:
            parts.append("涉及 " + "、".join(concerns))
        parts.append("索引标注它报告了制剂后的活性" if outcome else "只按载体入库，没有结果标注")
        return "；".join(parts) + "。"
    parts = []
    parts.append("Used " + ", ".join(carriers) if carriers else "No carrier recorded in the index")
    if concerns:
        parts.append("touches " + ", ".join(concerns))
    parts.append("tagged as reporting activity after formulation" if outcome
                 else "indexed by carrier only, with no outcome tag")
    return "; ".join(parts) + "."


def _text_of(row: Mapping[str, Any]) -> str:
    # The claim is left out on purpose: it is the same templated sentence on every
    # literature record, so including it scores every card equally.
    return " ".join([
        str(row.get("paper_title") or ""),
        str(row.get("evidence_snippet") or ""),
        " ".join(str(term) for term in (row.get("carrier_or_matrix_terms") or [])),
        str(row.get("formulation_type") or ""),
    ]).lower()


def _terms(free_text: str) -> List[str]:
    return [term for term in re.split(r"[^a-z0-9]+", (free_text or "").lower()) if len(term) > 3]


def _on_topic(blob: str) -> bool:
    return any(word in blob for word in ON_TOPIC)


def _distinctive_words(matrices: Sequence[MatrixProfile]) -> List[str]:
    """The words that say a record is in the same place, not just doing the same thing.

    Only use environments contribute: "covalently grafted" describes how a coating
    was made, and taking it as an environment made a urinary-catheter study rank as
    precedent for a contact lens.
    """
    environments = [matrix for matrix in matrices if matrix.is_use_environment]
    words: List[str] = []
    for matrix in (environments or matrices):
        words.extend(DISTINCTIVE_WORDS.get(matrix.key, ()))
    return words


def _generic_words(matrices: Sequence[MatrixProfile]) -> List[str]:
    """Technique and format words. They rank a record up, but never make it precedent."""
    distinctive = set(_distinctive_words(matrices))
    words: List[str] = []
    for matrix in matrices:
        words.extend(word for word in MATRIX_KEYWORDS.get(matrix.key, ()) if word not in distinctive)
        if not matrix.is_use_environment:
            words.extend(word for word in DISTINCTIVE_WORDS.get(matrix.key, ()) if word not in distinctive)
    return words


def _dedup_key(row: Mapping[str, Any]) -> str:
    """The index holds the same paper more than once under different evidence ids.

    A survey that lists one study twice overstates how much has been tried, which
    is the one number this is for.
    """
    doi = str(row.get("doi") or "").strip().lower()
    if doi:
        return "doi:" + doi
    pmid = str(row.get("pmid") or "").strip()
    if pmid:
        return "pmid:" + pmid
    return "title:" + re.sub(r"[^a-z0-9]+", "", str(row.get("paper_title") or "").lower())[:120]


def _score(row: Mapping[str, Any], distinctive: Sequence[str], generic: Sequence[str],
           user_terms: Sequence[str], application_context: str) -> tuple[float, bool]:
    """Returns the record's score and whether it is in the same use environment."""
    blob = _text_of(row)
    if not blob.strip() or not _on_topic(blob):
        return 0.0, False
    same_environment = any(word in blob for word in distinctive)
    score = 0.0
    if same_environment:
        score += 6.0 * sum(1 for word in distinctive if word in blob)
    score += 1.0 * sum(1 for word in generic if word in blob)
    score += 1.0 * sum(1 for term in set(user_terms) if term in blob)
    if application_context and application_context != "unknown" \
            and application_context in (row.get("application_contexts") or []):
        score += 2.0
    if score <= 0:
        return 0.0, same_environment
    # A record that says something about activity after formulation answers the
    # question being asked; one that only has a title barely answers anything.
    if OUTCOME_TAGS & set(row.get("effect_tags") or []):
        score += 5.0
    snippet = str(row.get("evidence_snippet") or "")
    if len(snippet) > len(str(row.get("paper_title") or "")) + 20:
        score += 1.0
    return score, same_environment


def _record(row: Mapping[str, Any], score: float, same_environment: bool,
            readable: Optional[Mapping[str, str]] = None) -> "PrecedentRecord":
    doi = str(row.get("doi") or "").strip().lower()
    return PrecedentRecord(
        evidence_id=str(row.get("evidence_id") or ""),
        title=_plain_text(row.get("paper_title")),
        snippet=_plain_text(row.get("evidence_snippet")),
        summary_en=_summary(row, False), summary_zh=_summary(row, True),
        carriers=[_plain_text(term) for term in (row.get("carrier_or_matrix_terms") or [])],
        concerns=[str(tag) for tag in (row.get("concern_tags") or [])],
        effects=[str(tag) for tag in (row.get("effect_tags") or [])],
        year=str(row.get("publication_year") or "")[:4],
        doi=str(row.get("doi") or ""),
        pmid=str(row.get("pmid") or ""),
        url=str(row.get("source_url") or ""),
        score=round(score, 2),
        same_environment=same_environment,
        reports_activity_after_formulation=bool(OUTCOME_TAGS & set(row.get("effect_tags") or [])),
        source_id=(readable or {}).get("doi:" + doi, "") if doi else "",
    )


def _digest(survey: "PrecedentSurvey") -> tuple[str, str]:
    """What this body of work is, in the three sentences a reader would write.

    The card used to open with eight abstracts and leave the reduction to the
    reader. These are the three facts the counts already contain: how travelled
    the route is, which carriers dominate it, and what it keeps going wrong on --
    plus how little of it is tagged with an outcome, stated as a property of the
    index rather than as a verdict on the literature.
    """
    if not survey.matched:
        return "", ""
    routes = survey.routes[:3]
    concerns = survey.recurring_concerns[:3]
    route_en = ", ".join(f"{name} ({count})" for name, count in routes)
    route_zh = "、".join(f"{name} {count} 篇" for name, count in routes)
    concern_en = ", ".join(f"{concern_label(name, False)} ({count})" for name, count in concerns)
    concern_zh = "、".join(f"{concern_label(name, True)} {count} 篇" for name, count in concerns)
    scope_en = (f"{survey.same_environment} indexed papers are in this same use environment"
                if survey.same_environment else
                f"No indexed paper is in this exact environment; {survey.related_technique} use related techniques elsewhere")
    scope_zh = (f"索引里有 {survey.same_environment} 篇在同一使用环境下"
                if survey.same_environment else
                f"索引里没有完全同环境的文献，另有 {survey.related_technique} 篇是同类做法用在别处")
    english = scope_en + "."
    chinese = scope_zh + "。"
    if routes:
        english += f" The route is dominated by {route_en}."
        chinese += space_cjk_and_latin(f"主流载体是{route_zh}。")
    if concerns:
        english += f" What this work keeps having to handle is {concern_en}."
        # The carrier names are the papers' own words and stay in them; what was missing is
        # the space, so a Chinese sentence read 主流载体是wound dressing 298 篇.
        chinese += space_cjk_and_latin(f"这批工作反复要处理的是{concern_zh}。")
    english += (f" {survey.reporting_activity_after_formulation} of them carry a tag saying they reported "
                "activity after formulation, which is how sparsely the index was tagged rather than a verdict "
                "on the rest.")
    chinese += (f"其中只有 {survey.reporting_activity_after_formulation} 篇带有"
                "「报告了制剂后活性」的标注——这反映的是索引打标的稀疏度，不是说其余的都失败了。")
    return english, chinese


def survey_precedent(
    application_context: str,
    free_text: str = "",
    matrices: Sequence[MatrixProfile] = (),
    limit: int = 8,
    path: Optional[Path] = None,
    readable: Optional[Mapping[str, str]] = None,
) -> PrecedentSurvey:
    """Which routes have been tried for this use, and the closest published attempts."""
    rows = _evidence_rows(path)
    if not rows:
        return PrecedentSurvey(
            coverage_note_en="No formulation literature index is present, so no precedent could be surveyed.",
            coverage_note_zh="本地没有制剂文献索引，无法给出先例。")

    distinctive = _distinctive_words(matrices)
    generic = _generic_words(matrices)
    user_terms = _terms(free_text)
    # Without a matrix the researcher's own words are all there is to aim at.
    if not distinctive and not generic:
        generic = user_terms[:8]

    best: Dict[str, tuple[float, bool, Mapping[str, Any]]] = {}
    for row in rows:
        score, same_environment = _score(row, distinctive, generic, user_terms, application_context)
        if score <= 0:
            continue
        key = _dedup_key(row)
        if key not in best or score > best[key][0]:
            best[key] = (score, same_environment, row)

    scored = sorted(best.values(), key=lambda entry: entry[0], reverse=True)
    same_env = [entry for entry in scored if entry[1]]
    # The same-environment set is the precedent; the rest is the same technique
    # somewhere else, which is worth counting but not worth calling precedent.
    pool = same_env or scored
    routes = Counter(str(term) for _s, _e, row in pool for term in (row.get("carrier_or_matrix_terms") or []))
    concerns = Counter(str(tag) for _s, _e, row in pool for tag in (row.get("concern_tags") or [])
                       if tag in FAILURE_CONCERNS)
    years = Counter(str(row.get("publication_year") or "")[:4] for _s, _e, row in pool)
    reporting = sum(1 for _s, _e, row in pool if OUTCOME_TAGS & set(row.get("effect_tags") or []))

    survey = PrecedentSurvey(
        matched=len(pool),
        same_environment=len(same_env),
        related_technique=len(scored) - len(same_env),
        routes=routes.most_common(10),
        recurring_concerns=concerns.most_common(8),
        years=sorted((year, count) for year, count in years.items() if year.isdigit())[-6:],
        # Same-environment work leads, whatever it scored: a bone-graft study that
        # happens to carry an outcome tag is useful reading, but it is not
        # precedent for an eye, and a list that interleaves them says it is.
        closest=[_record(row, score, same_environment, readable)
                 for score, same_environment, row in sorted(
                     scored[: max(limit * 4, 40)], key=lambda e: (e[1], e[0]), reverse=True)[:limit]],
        reporting_activity_after_formulation=reporting,
    )
    survey.digest_en, survey.digest_zh = _digest(survey)
    if same_env:
        survey.coverage_note_en = (
            f"{len(same_env)} indexed papers are in this same use environment, and {len(scored) - len(same_env)} more "
            f"use the same technique elsewhere. {reporting} of the same-environment papers are tagged as reporting "
            "activity after formulation; the rest are indexed by the carrier they used, not by an outcome. That "
            "split reflects how the index was tagged, not how much was published, so read the closest few rather "
            "than counting tags.")
        survey.coverage_note_zh = (
            f"索引里有 {len(same_env)} 篇在同一使用环境下，另有 {len(scored) - len(same_env)} 篇是同类做法但用在别处。"
            f"同环境的这些里有 {reporting} 篇被标注报告了制剂后活性，其余只按所用载体入库，没有结果标注。"
            "这个比例反映的是索引的打标方式，不是文献本身的多少，所以请读最接近的几篇，而不是数标签。")
    else:
        survey.coverage_note_en = (
            f"No indexed paper is in this exact use environment. The {len(scored)} below use related techniques "
            "elsewhere, so treat them as transferable method reading, not as precedent for this matrix.")
        survey.coverage_note_zh = (
            f"索引里没有完全同环境的文献。下面 {len(scored)} 篇是同类做法用在别的场景，"
            "只能当方法参考，不能当这个基质的先例。")
    return survey
