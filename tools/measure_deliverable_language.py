"""How much English is left in the deliverables a Chinese researcher reads?

    cd <repo> && .venv/bin/python tools/measure_deliverable_language.py --thread thread_xxxx

A Chinese thread produces a Chinese report. It did not produce a Chinese report: the
headings and the model's own prose were Chinese, and 42 fragments underneath them were
not -- the evidence-gap lines, the residue-review signals, the source footnotes, the
display labels on every predicted endpoint. Those are the sentences the reader most needs
("this is not a measurement", "this evidence is missing", "this number cannot be compared
across labs"), and they were the ones in the other language.

This counts them, so that "fixed" is a number and not an impression. It reads a saved
thread out of the studio database and reports, per surface and per source:

    raw         every English-only fragment
    exempt      the ones that are correctly English (see EXEMPTIONS)
    leaks       raw - exempt, the number that has to come down

An exemption is a claim about the fragment, not a way to make the number smaller, so each
one carries the reason it is not a leak and the count it accounts for is printed next to
it. A published paper's title stays in the language it was published in; a model name is
an identifier; a sequence is a sequence.

The judgement is deliberately crude and deliberately fixed: a fragment is English if it
holds at least MIN_WORDS Latin words and no CJK character at all. A sentence that mixes
the two is not counted, because a Chinese sentence naming GRAVY or MIC is written that way
on purpose. What this measures is the passage that a Chinese reader cannot read at all.

Surfaces are declared in SURFACES below. They are what the researcher sees: the report
document, and the title and summary of each research card. Adding one means adding it
there, not widening the English test.

    --thread ID       the thread to measure (required unless --markdown)
    --db PATH         studio.sqlite; default resolves from AEGIS_RUNTIME_ROOT
    --markdown PATH   measure one markdown file instead of a thread (for tests)
    --max N           exit 1 if the leak count exceeds N
    --quiet           counts only, no fragment listing
    --json            machine-readable summary on stdout
"""
import argparse
import json
import os
import pathlib
import re
import sqlite3
import sys

MIN_WORDS = 5

CJK = re.compile(r"[一-鿿]")
LATIN_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]+")

# A surface is one thing the researcher looks at. The report is the deliverable; the two
# research-card fields are the first thing seen on the workspace and are written by the
# server, not by the model, so an English one is always a bug rather than a choice.
SURFACES = (
    ("report", "select content from artifacts where thread_id=? and kind='document' order by updated"),
    ("item_title", "select title from research_items where thread_id=? order by created"),
    ("item_summary", "select summary from research_items where thread_id=? order by created"),
)

# Where a fragment comes from, matched in order. The point of the grouping is that one fix
# clears a whole row: these are not 42 separate strings, they are a handful of places in
# the code. `section` matches the markdown heading the fragment sits under, which is the
# only way to tell the model's own English prose (an open question it wrote in the wrong
# language) from a string the server emitted.
SOURCES = (
    ("evidence_gap", re.compile(
        r"evidence gap|is not attached to this candidate|is not validated by this evaluation"
        r"|remains a context review|No researcher-submitted wetlab measurements"), None),
    ("residue_review", re.compile(
        r"residue review|Deamidation review|oxidation-state review|isomerization review"
        r"|cyclization review|stretch review|Manufacturability review|Review signal"), None),
    ("source_footnote", re.compile(
        r"the returned passages were reviewed|Scope · |names no specific organism"
        r"|No public link is saved|excerpt\.|full text"), None),
    ("decision_record", re.compile(
        r"Researcher records at the time|Original researcher message|^Record:"
        r"|Historical question answer|Replaces earlier decision|Adopted in the conversation"), None),
    ("prediction_label", re.compile(
        r"predicted percent hemolysis|predicted MIC|hemolysis risk|cytotoxicity risk"
        r"|prediction, not measured|exploratory baseline|: unavailable"), None),
    ("external_model_note", re.compile(r"[Mm]acrel|amp_probability|hemolytic_probability"), None),
    # Written by the model, not by the server. No string table reaches these: the model has
    # to be told, and the guard that tells it is the fix.
    ("model_prose", None, re.compile(r"Open questions|待解决的问题")),
    ("report_unclassified", None, re.compile(r".")),
)


def _is_identifier_token(token):
    """A token nobody translates: an ID, a model name, a sequence, a unit, an acronym."""
    bare = token.strip("()[]{}.,;:·*_`\"'")
    if not bare:
        return True
    if re.search(r"[\d_:/#@]", bare):
        return True
    if bare.isupper():                       # MRSA, GRAVY, DNA
        return True
    return len(bare) <= 2                    # aa, pH fragments, stray letters


def _is_identifier(fragment):
    return all(_is_identifier_token(t) for t in fragment.split())


# Each exemption says why the fragment is correctly English. They are checked before the
# sources, and the count each accounts for is printed, so an exemption that starts hiding a
# real leak shows up as a number that grew. `identifier` was a regex over the whole
# fragment once, and `[A-Za-z .]+` matched "Salt robustness remains an evidence gap." --
# an exemption that exempted the thing it existed to count. It is a per-token test now.
EXEMPTIONS = (
    ("published_title",
     "a paper keeps the title it was published under",
     lambda f: bool(re.match(r"^-?\s*\[.+\]\(source:s_[a-f0-9]{12}\)$", f))),
    ("figure_reference",
     "a markdown image target names the stored figure; it is not shown as text",
     lambda f: bool(re.match(r"^!\[.*\]\(figure:research_[a-f0-9]{20}\)$", f))),
    ("sequence_link",
     "the link text is a construct name and the target is a route, neither is prose",
     lambda f: bool(re.match(r"^\[?[^\]]*\]?\(?/#sequence/", f)) or "](/#sequence/" in f),
    ("identifier",
     "every token is an identifier, a unit or an acronym, so there is no prose to translate",
     _is_identifier),
)


def fragments(text):
    """Split the way the reader's eye does: a line, a table cell, a joined clause.

    Carries the markdown heading each fragment sits under, because what a fragment is
    depends on where it is: the same sentence under "Open questions" was written by the
    model and under "Source notes" was written by the server.
    """
    out = []
    section = ""
    for line in str(text or "").split("\n"):
        stripped = line.strip()
        heading = re.match(r"^#{1,6}\s+(.*)$", stripped)
        if heading:
            section = heading[1].strip()
            continue
        cells = ([c.strip() for c in stripped.strip("|").split("|")]
                 if stripped.startswith("|") else [stripped])
        for cell in cells:
            for piece in re.split(r";\s+|\s+·\s+", cell):
                piece = piece.strip()
                if piece:
                    out.append((piece, section))
    return out


def readable_part(fragment):
    """What is actually rendered. A link target and a code span are not read as words."""
    text = re.sub(r"\]\([^)]*\)", "]", fragment)
    text = re.sub(r"`[^`]*`", " ", text)
    text = re.sub(r"https?://\S+", " ", text)
    return text


def is_english_only(fragment, min_words=MIN_WORDS):
    text = readable_part(fragment)
    return not CJK.search(text) and len(LATIN_WORD.findall(text)) >= min_words


def exemption_for(fragment):
    for name, _reason, test in EXEMPTIONS:
        if test(fragment):
            return name
    return None


def source_of(fragment, section=""):
    for name, pattern, section_pattern in SOURCES:
        if pattern is not None and pattern.search(fragment):
            return name
        if section_pattern is not None and section_pattern.search(section):
            return name
    return "other"


def measure(texts, min_words=MIN_WORDS):
    """texts: {surface: [str, ...]} -> one record per English-only fragment."""
    found = []
    for surface, blocks in texts.items():
        for block in blocks:
            for fragment, section in fragments(block):
                if not is_english_only(fragment, min_words):
                    continue
                found.append({"surface": surface, "fragment": fragment, "section": section,
                              "exempt": exemption_for(fragment),
                              "source": source_of(fragment, section)})
    return found


def database_path(explicit):
    if explicit:
        return pathlib.Path(explicit)
    root = os.getenv("AEGIS_RUNTIME_ROOT")
    if not root:
        raise SystemExit("No --db and no AEGIS_RUNTIME_ROOT; say which database to read.")
    direct = pathlib.Path(root) / "studio.sqlite"
    if direct.exists():
        return direct
    users = sorted((pathlib.Path(root) / "users").glob("*/studio.sqlite"))
    if len(users) == 1:
        return users[0]
    raise SystemExit(f"{len(users)} per-user databases under {root}; pass --db.")


def read_thread(path, thread_id):
    # Read-only: this is usually the live database of a running server.
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        texts = {}
        for surface, query in SURFACES:
            texts[surface] = [row[0] for row in connection.execute(query, (thread_id,))]
        if not any(texts.values()):
            raise SystemExit(f"Thread {thread_id} has no deliverable in {path}.")
        return texts
    finally:
        connection.close()


def report(found, quiet):
    leaks = [f for f in found if not f["exempt"]]
    by_source = {}
    for f in leaks:
        by_source.setdefault(f["source"], []).append(f)
    by_exemption = {}
    for f in found:
        if f["exempt"]:
            by_exemption.setdefault(f["exempt"], []).append(f)

    print(f"raw English-only fragments : {len(found)}")
    print(f"exempt (correctly English) : {len(found) - len(leaks)}")
    print(f"LEAKS                      : {len(leaks)}")
    print()
    print("by source")
    for name in [s[0] for s in SOURCES] + ["other"]:
        rows = by_source.get(name, [])
        if rows:
            print(f"  {len(rows):3d}  {name}")
    print()
    print("by surface")
    for surface, _query in SURFACES:
        rows = [f for f in leaks if f["surface"] == surface]
        if rows:
            print(f"  {len(rows):3d}  {surface}")
    if by_exemption:
        print()
        print("exemptions used")
        for name, reason, _test in EXEMPTIONS:
            rows = by_exemption.get(name, [])
            if rows:
                print(f"  {len(rows):3d}  {name} — {reason}")
    if not quiet and leaks:
        print()
        print("leaks")
        for i, f in enumerate(leaks, 1):
            print(f"  {i:3d}  [{f['source']}/{f['surface']}] {f['fragment'][:140]}")
    return len(leaks)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--thread")
    parser.add_argument("--db")
    parser.add_argument("--markdown")
    parser.add_argument("--max", type=int)
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--json", action="store_true")
    # The headline number uses MIN_WORDS, which is what a whole unreadable sentence costs.
    # Lowering it shows the display labels underneath ("predicted MIC uM", "HC50 (µM)"):
    # real leaks, too short to count here, and worth looking at after a fix.
    parser.add_argument("--min-words", type=int, default=MIN_WORDS)
    args = parser.parse_args(argv)

    if args.markdown:
        texts = {"report": [pathlib.Path(args.markdown).read_text(encoding="utf-8")]}
    elif args.thread:
        texts = read_thread(database_path(args.db), args.thread)
    else:
        raise SystemExit("Pass --thread ID or --markdown PATH.")

    found = measure(texts, args.min_words)
    leaks = [f for f in found if not f["exempt"]]
    if args.json:
        print(json.dumps({"raw": len(found), "exempt": len(found) - len(leaks),
                          "leaks": len(leaks), "fragments": found},
                         ensure_ascii=False, indent=2))
    else:
        report(found, args.quiet)
    if args.max is not None and len(leaks) > args.max:
        print(f"\nFAIL: {len(leaks)} leaks, limit is {args.max}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
