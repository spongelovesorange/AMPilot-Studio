"""SBOL 3 for the constructs this workbench designs.

Synthetic biology has a data standard, and a tool that emits only GenBank makes every
other tool in the field re-parse a flat file to find out what it built. SBOL says what
a construct *is* -- a DNA component, with features that carry Sequence Ontology roles
and explicit strand orientation -- rather than what a text file happens to look like.

The mapping is not invented here. It follows SynBioDex's own GenBank converter
(SBOL-utilities, MIT), which is the reference implementation for this direction:

  - a record becomes a Component with types=[SBO:0000251 DNA]
    and roles=[SO:0000804 engineered_region]
  - its sequence becomes a Sequence with encoding=IUPAC DNA
  - each GenBank feature becomes a SequenceFeature holding one Range per location part
  - strand -1 becomes SO:0001031 (reverse), everything else SO:0001030 (inline)
  - a feature type with no SO term becomes SO:0000110 (sequence_feature), which is
    what their converter falls back to as well

One detail is easy to get wrong and silently shifts every coordinate by one:
**BioPython parses GenBank starts as 0-indexed and SBOL Ranges are 1-indexed.** The
conversion adds one going out and subtracts one coming back, and the round-trip test
checks the boundaries of a real vector rather than a synthetic example.

What SBOL 3 has no field for, and is therefore kept as a custom annotation rather than
dropped silently: the record's circular/linear topology, and GenBank qualifiers such as
the translation and codon_start of a CDS.
"""
from __future__ import annotations

import io
from typing import Any

import sbol3

# Derived from SBOL-utilities' so2gb.csv (SynBioDex, MIT). Where that table maps
# several SO terms onto one GenBank key, the first is used going back out.
SO_TO_GENBANK: dict[str, str] = {
    "SO:0000316": "CDS",            "SO:0000704": "gene",
    "SO:0000167": "promoter",       "SO:0000141": "terminator",
    "SO:0000139": "RBS",            "SO:0000296": "rep_origin",
    "SO:0000409": "misc_binding",   "SO:0000410": "protein_bind",
    "SO:0000298": "misc_recomb",    "SO:0005850": "primer_bind",
    "SO:0000418": "sig_peptide",    "SO:0000419": "mat_peptide",
    "SO:0000724": "oriT",           "SO:0000149": "source",
    "SO:0000001": "misc_feature",   "SO:0000110": "misc_feature",
}
GENBANK_TO_SO: dict[str, str] = {}
for _so, _gb in SO_TO_GENBANK.items():
    GENBANK_TO_SO.setdefault(_gb, _so)

UNKNOWN_FEATURE = "SO:0000110"          # sequence_feature
DEFAULT_GENBANK_TYPE = "misc_feature"
NAMESPACE = "https://ampilotlab.com/sbol"
# What a download offers. Turtle reads well and is what SynBioHub accepts; RDF/XML is
# the older interchange many tools still expect; sorted n-triples is byte-stable, which
# is what makes a diff between two versions of a construct meaningful.
SERIALIZATIONS: dict[str, tuple[str, str]] = {
    "turtle": (sbol3.TURTLE, "text/turtle", ".ttl"),
    "rdfxml": (sbol3.RDF_XML, "application/rdf+xml", ".rdf"),
    "jsonld": (sbol3.JSONLD, "application/ld+json", ".jsonld"),
    "ntriples": (sbol3.SORTED_NTRIPLES, "application/n-triples", ".nt"),
}
TOPOLOGY = "http://ampilotlab.com/sbol#topology"
QUALIFIERS = "http://ampilotlab.com/sbol#genbank_qualifiers"


def _term(so_id: str) -> str:
    return f"https://identifiers.org/{so_id}"


def _so_id(uri: str) -> str:
    return str(uri).rsplit("/", 1)[-1]


def _custom(obj, uri: str) -> str:
    """Read a property SBOL 3 has no field for.

    A TextProperty declared on an object we built is readable as an attribute; one
    parsed out of a document is not -- pySBOL3 leaves it in _properties as an rdflib
    literal, and getattr returns the default. Reading it back the wrong way is silent:
    the round trip reported success while every circular vector came back linear.
    """
    for value in (getattr(obj, "_properties", {}) or {}).get(uri, []):
        return str(value)
    return ""


def _clean(text: str) -> str:
    """An SBOL display id must be alphanumeric-or-underscore and not start with a digit."""
    out = "".join(character if character.isalnum() else "_" for character in str(text))
    return ("x_" + out) if (not out or out[0].isdigit()) else out


def record_to_sbol3(record, *, namespace: str = NAMESPACE, fmt: str = sbol3.TURTLE) -> str:
    """One BioPython SeqRecord to one SBOL 3 document."""
    sbol3.set_namespace(namespace)
    document = sbol3.Document()

    name = _clean(record.name or record.id or "construct")
    sequence = sbol3.Sequence(f"{name}_sequence", elements=str(record.seq).upper(),
                              encoding=sbol3.IUPAC_DNA_ENCODING)
    component = sbol3.Component(name, sbol3.SBO_DNA, roles=[sbol3.SO_ENGINEERED_REGION],
                                sequences=[sequence], name=str(record.id or name),
                                description=str(record.description or "") or None)
    topology = (record.annotations or {}).get("topology")
    if topology:
        component.topology = sbol3.TextProperty(component, TOPOLOGY, 0, 1)
        component.topology = str(topology)

    features = []
    for entry in record.features:
        locations = []
        for part in entry.location.parts:
            orientation = sbol3.SO_REVERSE if part.strand == -1 else sbol3.SO_FORWARD
            start, end = int(part.start), int(part.end)
            if start == end:
                locations.append(sbol3.Cut(sequence=sequence, at=start, orientation=orientation))
            else:
                # BioPython starts are 0-indexed; SBOL Ranges are 1-indexed.
                locations.append(sbol3.Range(sequence=sequence, start=start + 1, end=end,
                                             orientation=orientation))
        if not locations:
            continue
        role = _term(GENBANK_TO_SO.get(str(entry.type), UNKNOWN_FEATURE))
        label = (entry.qualifiers.get("label") or [None])[0]
        feature = sbol3.SequenceFeature(locations, roles=[role], name=label or None)
        # GenBank qualifiers SBOL has no home for -- a CDS translation, codon_start,
        # the note saying an insert is unverified -- are carried rather than dropped.
        keep = {key: value for key, value in (entry.qualifiers or {}).items() if key != "label"}
        if keep:
            feature.genbank_qualifiers = sbol3.TextProperty(feature, QUALIFIERS, 0, 1)
            feature.genbank_qualifiers = repr({"type": str(entry.type), **keep})
        else:
            feature.genbank_qualifiers = sbol3.TextProperty(feature, QUALIFIERS, 0, 1)
            feature.genbank_qualifiers = repr({"type": str(entry.type)})
        features.append(feature)
    component.features = features

    document.add(sequence)
    document.add(component)
    return document.write_string(fmt)


def sbol3_to_record(text: str, *, fmt: str = sbol3.TURTLE):
    """One SBOL 3 document back to a BioPython SeqRecord."""
    from Bio.Seq import Seq
    from Bio.SeqFeature import SeqFeature, SimpleLocation
    from Bio.SeqRecord import SeqRecord

    document = sbol3.Document()
    document.read_string(text, fmt)
    components = [obj for obj in document.objects if isinstance(obj, sbol3.Component)]
    if not components:
        raise ValueError("This SBOL document contains no Component to read as a sequence.")
    component = components[0]

    elements = ""
    for uri in component.sequences:
        found = document.find(uri)
        if found is not None and getattr(found, "elements", None):
            elements = str(found.elements)
            break
    if not elements:
        raise ValueError("This SBOL Component carries no sequence; there is nothing to build a record from.")

    record = SeqRecord(Seq(elements), id=str(component.name or component.display_id),
                       name=str(component.display_id)[:20],
                       description=str(component.description or ""))
    record.annotations["molecule_type"] = "DNA"
    record.annotations["topology"] = _custom(component, TOPOLOGY) or "linear"

    for feature in component.features:
        if not isinstance(feature, sbol3.SequenceFeature):
            continue
        carried: dict[str, Any] = {}
        raw = _custom(feature, QUALIFIERS)
        if raw:
            try:
                import ast
                carried = ast.literal_eval(str(raw))
            except (ValueError, SyntaxError):
                carried = {}
        kind = carried.pop("type", None) or SO_TO_GENBANK.get(
            _so_id(feature.roles[0]) if feature.roles else "", DEFAULT_GENBANK_TYPE)
        for location in feature.locations:
            strand = -1 if str(location.orientation) == sbol3.SO_REVERSE else 1
            if isinstance(location, sbol3.Cut):
                start = end = int(location.at)
            else:
                start, end = int(location.start) - 1, int(location.end)   # back to 0-indexed
            qualifiers = {key: list(value) if isinstance(value, list) else [value]
                          for key, value in carried.items()}
            if feature.name:
                qualifiers["label"] = [str(feature.name)]
            record.features.append(
                SeqFeature(SimpleLocation(start, end, strand=strand), type=str(kind), qualifiers=qualifiers))
    record.features.sort(key=lambda f: int(f.location.start))
    return record


def genbank_to_sbol3(text: str, *, fmt: str = "turtle", **kwargs) -> str:
    from Bio import SeqIO
    serialization = SERIALIZATIONS[fmt][0] if fmt in SERIALIZATIONS else fmt
    return record_to_sbol3(SeqIO.read(io.StringIO(text), "genbank"), fmt=serialization, **kwargs)


def sbol3_to_genbank(text: str, *, fmt: str = "turtle", **kwargs) -> str:
    from Bio import SeqIO
    serialization = SERIALIZATIONS[fmt][0] if fmt in SERIALIZATIONS else fmt
    handle = io.StringIO()
    SeqIO.write(sbol3_to_record(text, fmt=serialization, **kwargs), handle, "genbank")
    return handle.getvalue()
