"""Two fixes in reports.py that nothing in the suite was holding down.

Both were verified by hand and then found to have no guard at all: reverting either left the
whole backend suite green, so main's own divergent code could reintroduce them freely.

The first is the backbone warning, which named the wrong file. It compares the vector names the
researcher gave against the backbone this construct was assembled on, and it used to read the
ATTACHMENT's name -- which for a designed insert is the construct's own output file. A vector
name can never be a substring of that, so the comparison was structurally always False: the
warning fired on every designed construct whenever any vector had been named, and told the
researcher to redo the work against a "reference backbone" that was their own result.

The second is one reading in the dose section -- the one saying a candidate needs more drug than
the furthest-developed product in its class -- which was published in English inside Chinese
reports because only the English key was read.
"""
import inspect
import re

from studio import reports
from amp.bench import translation_risk

SOURCE = inspect.getsource(reports)


def test_the_backbone_warning_names_the_backbone_and_not_the_output_file():
    body = SOURCE[SOURCE.find("注意骨架") - 2000:SOURCE.find("注意骨架")]
    assert "_backbone_name(" in body, "the warning reads the backbone's own name"
    # Pinned against the shape it had: comparing vector names to the attachment's name alone.
    assert not re.search(r"backbone\s*=\s*str\(attachment\.get\(.name.\)", body), \
        "the attachment is the construct's own file, so no vector name can ever match it"
    resolver = inspect.getsource(reports._backbone_name)
    assert "backbone_attachment_id" in resolver, "resolved through the provenance, not the file"
    assert "store.attachment(" in resolver or ".attachment(" in resolver


def test_the_reading_is_resolved_in_the_language_the_report_is_written_in():
    producer = inspect.getsource(translation_risk)
    assert 'result["past_the_anchor_zh"]' in producer, "the reading carries a Chinese twin"
    assert 'past_the_anchor_zh' in SOURCE, "and the report reads it"
    # The whole point: the Chinese branch must not fall through to the English string while a
    # Chinese twin exists. Written against the resolution itself, because the payload shape the
    # report needs to reach this line is gated on a MIC above the class anchor.
    line = next(l for l in SOURCE.splitlines() if "past_the_anchor_zh" in l and "dose.get" in l)
    assert "if chinese" in line and 'dose["past_the_anchor"]' in line, \
        "Chinese first, English only as the fallback"
