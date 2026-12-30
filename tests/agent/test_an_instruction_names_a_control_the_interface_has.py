"""A researcher cannot follow a step that names a panel the interface does not have.

The one instruction guaranteed to reach a researcher whose turn used measured numbers the
record does not hold told them to open the file "in the Files panel" / 在右侧【文件】里.
App.vue calls that panel 资料 / Materials; 所有文件 / All files is a filter inside it. The
button names in the same sentence were right, which is what made it look checked.

Nothing else published to a researcher names a panel, so the check is on this sentence
rather than a sweep: a general scan over all prose would match the word "file" everywhere
and guard nothing.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
APP = (ROOT / "frontend" / "studio" / "components" / "App.vue").read_text(encoding="utf-8")
AGENT = (ROOT / "backend" / "studio" / "agent.py").read_text(encoding="utf-8")


def test_the_import_instruction_names_the_panel_and_the_buttons_as_the_interface_does():
    sentence = next(line for line in AGENT.splitlines() if "导入为观测数据" in line)
    panel = re.search(r"【(.+?)】", sentence)
    assert panel, "the Chinese instruction names a panel"
    assert f"'{panel.group(1)}'" in APP, f"no panel labelled {panel.group(1)} in the interface"

    # The buttons it tells them to press, in both languages.
    for label in ("导入为观测数据", "Import as observations", "保存观测数据"):
        assert label in APP, f"no control labelled {label}"

    english = next(line for line in AGENT.splitlines() if "in the Materials " in line)
    named = re.search(r"in the (\w+) ", english).group(1)
    assert f": '{named}'" in APP, f"no panel labelled {named} in the interface"


def test_every_instruction_names_a_panel_that_exists():
    """Across all of them, not just the one that was wrong.

    inspect_measurements still read "saving is handled by the user in Results", and there is no
    Results panel: saving happens in Materials. One instruction was fixed while another, in the
    same prompt surface, kept sending the researcher to a place the interface does not have.
    """
    tools = pathlib.Path("backend/studio/tools.py").read_text()
    for surface, text in (("agent.py", AGENT), ("tools.py", tools)):
        for panel in re.findall(r"in (?:the )?([A-Z]\w+) panel", text):
            assert f": '{panel}'" in APP, f"{surface} names a {panel} panel the interface lacks"
        for stray in re.findall(r"handled by the user in ([A-Z]\w+)", text):
            assert f": '{stray}'" in APP, f"{surface} sends the researcher to {stray}"


def test_the_panel_it_used_to_name_is_still_not_there():
    """Pinned so the wrong name cannot come back as a plausible-looking edit."""
    assert "【文件】" not in AGENT
    # Not the literal "in the Files panel": the defective wording was split across two source
    # lines ('... in the Files "' / '"panel, choose ...'), so that clause named the defect it
    # could not see and passed in both states. Whitespace-collapsed, it sees either shape.
    collapsed = " ".join(AGENT.split())
    assert "in the Files panel" not in collapsed
    assert ": 'Files'" not in APP, "if a Files panel is ever added, this test should be revisited"
