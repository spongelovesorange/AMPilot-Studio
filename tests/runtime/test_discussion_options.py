"""Use only synthetic layout choices. No generated labels or inferred recommendations."""
import pytest

from runtime.discussion_options import discussion_options

TABLE = "| Option | Notes |\n|---|---|\n| Serif | Print |\n| Sans | Screen |"


@pytest.mark.parametrize("header", ["**Options**", "Choice", "choices", "选项", "选择"])
def test_read_the_only_explicit_table_in_order(header):
    text = "An overview.\n\n" + TABLE.replace("Option", header) + "\n\nPlease reply."
    assert discussion_options(text) == [
        {"label": "Serif", "description": "Print"},
        {"label": "Sans", "description": "Screen"},
    ]


def test_multiple_columns_emphasis_escaped_pipe_and_crlf():
    text = ("选项 | 适用 | 限制\r\n:--- | ---: | :---:\r\n"
            "**打印稿**（黑白） | **纸质** | 无彩色\r\n"
            "*电子版* \\| 彩色 | 屏幕 | 需要显示器")
    assert discussion_options(text) == [
        {"label": "打印稿（黑白）", "description": "纸质 · 无彩色"},
        {"label": "电子版 | 彩色", "description": "屏幕 · 需要显示器"},
    ]


@pytest.mark.parametrize("note", [
    "[Source](https://example.org)", "Read https://example.org", "<em>Print</em>",
    "Print " * 60, "~~Print~~", "Print\u202e",
])
def test_unsafe_or_long_description_stays_only_in_original_table(note):
    assert discussion_options(TABLE.replace("Print", note)) == [
        {"label": "Serif", "description": ""},
        {"label": "Sans", "description": "Screen"},
    ]


@pytest.mark.parametrize("text", [
    "", "1. Serif\n2. Sans", TABLE.replace("Option", "Page"), TABLE.replace("Option", "Feature"),
    TABLE.replace("Option | Notes", "Notes | Option"), TABLE.replace("Notes", "Choice"),
    TABLE + "\n\n" + TABLE.replace("Option", "Page"), TABLE + "\n\n" + TABLE,
    "```md\n" + TABLE + "\n```", "~~~\n" + TABLE, "> " + TABLE.replace("\n", "\n> "),
    TABLE.rsplit("\n", 1)[0], TABLE + "\n| Mono | Half", TABLE + "\n| Mono |",
    TABLE + "\n| Mono | Narrow | Extra |", TABLE + "\n| Mono | |",
    TABLE + "".join(f"\n| Layout {n} | Print |" for n in range(7)),
    TABLE.replace("Sans", "  sErIF  "), TABLE.replace("Sans", "**Serif**"),
    TABLE.replace("Sans", "Ｓｅｒｉｆ"),
])
def test_reject_ambiguous_tables_and_never_offer_a_subset(text):
    assert discussion_options(text) == []


@pytest.mark.parametrize("label", [
    " ", "---", "[Sans](https://example.org)", "~~Sans~~", "`Sans`",
    "Sand…", "A" * 181, "Sans\u200b", "<b>Sans</b>", "![Sans](image.jpg)",
    "www.example.org", "javascript:alert(1)", "**Partial",
])
def test_invalid_label_rejects_whole_set(label):
    assert discussion_options(TABLE.replace("Sans", label)) == []


@pytest.mark.parametrize("text", [
    "Here are the styles.\nOptions:\n1. Serif\n2. Sans\n\nPlease reply.",
    "Choices:\r\n\r\n* Serif\r\n\r\n* Sans",
    "可选项：\n- **Serif**\n- *Sans*",
    "选项：\n1) Serif\n2) Sans",
])
def test_standalone_heading_and_one_plain_list(text):
    assert discussion_options(text) == [
        {"label": "Serif", "description": ""},
        {"label": "Sans", "description": ""},
    ]


def test_bold_list_labels_keep_their_descriptions():
    text = "选项：\n- **打印稿**——核对页边距\n- **电子版** — 预览排版"
    assert discussion_options(text) == [
        {"label": "打印稿", "description": "核对页边距"},
        {"label": "电子版", "description": "预览排版"},
    ]
    assert discussion_options("Options:\n- **Two**-column\n- **One column** - Fits mobile") == [
        {"label": "Two-column", "description": ""},
        {"label": "One column", "description": "Fits mobile"},
    ]


@pytest.mark.parametrize("text", [
    "Steps:\n- Print\n- Check", "More options:\n- Serif\n- Sans",
    "Options:\nAnother paragraph.\n- Serif\n- Sans",
    "Options:\n- Serif", "Options:\n1. Serif\n3. Sans",
    "Options:\n- Serif\n- Sans\n-", "Options:\n- Serif\n- **Sans** —",
    "Options:\n- Serif\n- Sans\n  - Narrow", "Options:\n- Serif\n- Sans\n  Narrow",
    "Options:\n- Serif\n- **SERIF** — Wider", "Options:\n- [Serif](https://example.org)\n- Sans",
    "Options:\n- Serif\n- **Sans** — [More](https://example.org)",
    "Options:\n- Serif\n- Sans\n\nSteps:\n1. Print\n2. Review",
    TABLE + "\n\nOptions:\n- Serif\n- Sans",
    "Options:\n- Serif\n- Sans\n\n" + TABLE.replace("Option", "Page"),
    "Options:\n" + "\n".join(f"- Style {i}" for i in range(9)),
    "> Options:\n> - Serif\n> - Sans", "~~~\nOptions:\n- Serif\n- Sans\n~~~",
])
def test_ambiguous_or_incomplete_lists_do_not_become_choices(text):
    assert discussion_options(text) == []
