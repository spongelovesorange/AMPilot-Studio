"""When the researcher names an existing drug as the template, check it against their target.

A researcher wrote "达托霉素这种环脂肽的机制很漂亮——钙依赖插膜、去极化。我想照它的思路做一条打
鲍曼不动杆菌的环脂肽". The software asked which application scenario to prioritise and never
mentioned the one fact that decides the whole plan: daptomycin does not work on Gram-negative
bacteria, because the outer membrane keeps it away from the cytoplasmic membrane it depolarises.
Its own curated record says as much -- the indications are Gram-positive -- and no tool that
would have read that record was called.

Naming an existing drug as the model is a factual claim about what that drug does, and it is a
claim this software can check, because the drug is in its library. So the check does not depend
on the model remembering to look: it keys off the researcher's own words and a row on disk.

The finding is a mismatch in organism class, never a verdict on the idea. Borrowing a mechanism
across classes is a real research strategy; the outer membrane is the part that has to be
solved, and being told which one it is at the start is the difference between a plan and a
detour.
"""
from __future__ import annotations

import re

# Clinically named peptide drugs as a Chinese researcher writes them. The catalogue's labels are
# English only, so a thread written in Chinese matches nothing without this.
DRUG_NAMES_ZH = {
    "达托霉素": "daptomycin", "多黏菌素": "polymyxin", "多粘菌素": "polymyxin",
    "黏菌素": "colistimethate", "粘菌素": "colistimethate", "可利霉素": "colistimethate",
    "万古霉素": "vancomycin", "替考拉宁": "teicoplanin", "杆菌肽": "bacitracin",
    "短杆菌肽": "gramicidin", "米卡芬净": "micafungin", "卡泊芬净": "caspofungin",
    "阿尼芬净": "anidulafungin", "尼生素": "nisin", "乳链菌肽": "nisin",
    "蜂毒肽": "melittin", "蜂毒素": "melittin", "培西加南": "pexiganan",
    "奥米加南": "omiganan", "达巴万星": "dalbavancin", "特拉万星": "telavancin",
}
# Below this a name matches inside ordinary words and the check becomes noise.
MINIMUM_NAME_LENGTH = 5
GENERIC_NAMES = {"antimicrobial", "antibacterial", "antifungal", "peptide", "peptides",
                 "antimicrobial peptide", "antimicrobial peptides",
                 "antibacterial peptide", "antibacterial peptides",
                 "antifungal peptide", "antifungal peptides"}


def drugs_named(text, library):
    """Curated drug records whose name the researcher wrote, most specific match first."""
    raw = str(text or "")
    if not raw.strip() or library is None:
        return []
    probe = raw.casefold()
    for chinese, english in DRUG_NAMES_ZH.items():
        if chinese in raw:
            probe += " " + english
    try:
        with library.connect() as db:
            rows = [dict(row) for row in db.execute(
                "SELECT id, label, klass, sub, phase_short, status FROM drugs WHERE kept=1")]
    except Exception:
        return []
    found = []
    for row in rows:
        name = str(row.get("label") or "").split(",")[0].strip()
        if len(name) < MINIMUM_NAME_LENGTH or name.casefold() in GENERIC_NAMES:
            continue
        # Nobody writes the catalogue's full name. "colistimethate sodium" is written
        # "colistimethate" or 黏菌素, and "polymyxin B" is written "polymyxin", so the leading
        # word counts as the name too when it is long enough to be distinctive on its own.
        forms = {name.casefold()}
        head = name.split()[0].casefold()
        if ":" not in name and len(head) >= MINIMUM_NAME_LENGTH and head not in GENERIC_NAMES:
            forms.add(head)
        if any(re.search(r"(?<![A-Za-z0-9])" + re.escape(form) + r"(?![A-Za-z0-9])", probe)
               for form in forms):
            treats = []
            try:
                with library.connect() as db:
                    treats = [r["value"] for r in db.execute(
                        "SELECT value FROM drug_facets WHERE drug_id=? AND field='treats'", (row["id"],))]
            except Exception:
                pass
            found.append({**row, "treats": treats, "matched_name": name})
    found.sort(key=lambda row: -len(row["matched_name"]))
    return found


def template_against_the_target(text, target_text, library, chinese=False):
    """Does a drug the researcher named as a template actually treat their target's class?"""
    from amp.literature.source_scope import target_classes
    wanted = set(target_classes(target_text or "")) or set(target_classes(text or ""))
    if not wanted:
        return None
    named = drugs_named(text, library)
    if not named:
        return None
    mismatched = []
    for row in named:
        covers = {c for treat in row["treats"] for c in target_classes(treat)}
        if covers and not (covers & wanted):
            mismatched.append({**row, "covers": sorted(covers)})
    if not mismatched:
        return None
    label = {"gram_negative": ("革兰阴性菌", "Gram-negative"), "gram_positive": ("革兰阳性菌", "Gram-positive"),
             "fungus": ("真菌", "fungal"), "human_cell_line": ("人细胞", "human cell")}

    def say(key):
        pair = label.get(key, (key, key))
        return pair[0] if chinese else pair[1]
    first = mismatched[0]
    result = {"schema": "named_template_mismatch_v1",
              "drugs": [{"label": row["label"], "matched_name": row["matched_name"],
                         "subclass": row.get("sub"), "status": row.get("status"),
                         "covers": row["covers"], "treats": row["treats"][:8]}
                        for row in mismatched],
              "target_classes": sorted(wanted),
              "not_a_refusal": ("Borrowing a mechanism across organism classes is a real strategy. "
                                "The barrier that separates them is the thing to design against, and "
                                "naming it at the start is the point of this check."),
              "basis": "The named drug's own indications in the curated catalogue, against the "
                       "organism class of this research. Indications, not a mechanism study."}
    result["reading"] = (
        ("你点名要照 " + first["matched_name"] + " 的思路做，但在这个库里它的适应症是"
         + "、".join(say(c) for c in first["covers"]) + "，而这次的目标是"
         + "、".join(say(c) for c in sorted(wanted)) + "。这不是说不能借它的机制——"
         "而是说两类菌之间那道屏障就是这次真正要解决的东西，得先摆到台面上，"
         "而不是等设计做完才发现。")
        if chinese else
        ("You named " + first["matched_name"] + " as the template, but in this catalogue its "
         "indications are " + ", ".join(say(c) for c in first["covers"]) + " while this research "
         "targets " + ", ".join(say(c) for c in sorted(wanted)) + ". That does not rule out "
         "borrowing the mechanism. It means the barrier between those classes is the thing this "
         "design has to solve, and it belongs on the table now rather than after the work."))
    if "gram_negative" in wanted and "gram_positive" in first["covers"]:
        result["the_barrier"] = (
            "革兰阴性菌的外膜（LPS 外层）会把作用于内膜的分子挡在外面，这是革兰阳性药物"
            "普遍对革兰阴性无效的原因。要跨过去，通常要么加上透膜/自促摄取的部分，"
            "要么和破外膜的药联用，而这两条都要单独验证。"
            if chinese else
            "A Gram-negative outer membrane keeps molecules that act on the cytoplasmic membrane "
            "away from it, which is why Gram-positive agents are generally inactive here. Crossing "
            "it usually means adding a permeabilising or self-promoted-uptake element, or pairing "
            "with an agent that disrupts the outer membrane, and either has to be shown separately.")
    result["required_next_action"] = (
        "Tell the researcher, before asking anything else, that the drug they named as the template "
        "is indicated for a different organism class, and name the barrier between them. Do not ask "
        "about application scenario or batch size first: this changes whether the plan makes sense, "
        "and the scenario question does not.")
    return result
