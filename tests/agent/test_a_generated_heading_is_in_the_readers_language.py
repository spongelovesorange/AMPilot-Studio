"""Every heading the report generates itself reaches a Chinese reader in Chinese.

_heading localises the headings the MODEL writes. The headings assemble_report appends
itself never pass through it: they are written in English and turned into Chinese by the
translation table at the end of the same function. Four of them were never added to that
table, so they shipped in English inside Chinese reports -- and "## Open questions" is in 17
real Chinese reports on this deployment, between 研究者决定记录 and 来源与阅读范围, both of
which the same table translated in the same document.

The check is on the source, not on a rendered report: a fixture exercises only the sections
it happens to populate, which is how four of them stayed English while the reports being
read were Chinese. The extraction is asserted to find something first -- an earlier version
of this test matched nothing at all and passed.
"""
import pathlib
import re

REPORTS = (pathlib.Path(__file__).resolve().parents[2]
           / "backend" / "studio" / "reports.py").read_text(encoding="utf-8")
BODY = REPORTS[REPORTS.find("def assemble_report("):]
# '\n\n## Heading\n\n' as it appears in the source: a literal backslash, then n. Both heading
# levels: the first version of this read only ## and so never saw the two ### headings in the
# construct review, while its docstring said it covered every heading the report generates.
HEADING = re.compile(r'"(?:\\n)+(#{2,3}) ([^"#\\][^"\\]*?)(?:\\n)')


def generated():
    return {match.group(1) + " " + match.group(2) for match in HEADING.finditer(BODY)}


def translated_by_the_table():
    return set(re.findall(r'"(#{2,3} [^"]+)":"', BODY))


def paired_in_place():
    """Headings written as ("## 中文" if chinese else "## English")."""
    return {"## " + english for _, english in re.findall(
        r'\("(?:\\n)+## ([^"\\]+?)(?:\\n)+" if chinese\s*\n?\s*else "(?:\\n)+## ([^"\\]+?)(?:\\n)', BODY)}


def test_the_extraction_finds_the_headings_it_is_meant_to_check():
    found = generated()
    assert len(found) >= 12, f"only found {found} -- the extraction is broken, not the code"
    assert "## Open questions" in found
    # Both levels, named so a regex that silently stops matching one of them is caught here
    # rather than reported as "every generated heading is covered".
    assert "### DNA record used in this review" in found


def test_every_generated_heading_has_a_chinese_rendering():
    table, paired = translated_by_the_table(), paired_in_place()
    gaps = sorted(heading for heading in generated()
                  if not re.search(r"[\u4e00-\u9fff]", heading)
                  and heading not in table and heading not in paired)
    assert not gaps, "generated headings a Chinese reader sees in English:\n  " + "\n  ".join(gaps)


def test_one_heading_has_one_chinese_rendering():
    """Two mechanisms for one heading is how 未决问题 and 待解决的问题 both got written."""
    table, paired = translated_by_the_table(), paired_in_place()
    both = sorted(set(table) & paired)
    assert not both, f"these are translated twice, by the table and in place: {both}"
