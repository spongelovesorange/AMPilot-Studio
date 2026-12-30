import pytest

from runtime.deliverable_language import chat_is_chinese
from runtime.studio_store import StudioStore
from studio.agent import context_messages
from studio.tools import StudioTools, _plain_question


def workspace(tmp_path, text="Help me compare packaging films."):
    store = StudioStore(tmp_path / "language.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, text, "language-test", [])
    store.start(task["id"])
    return store, thread, task["id"]


def test_saved_chinese_option_does_not_change_an_english_conversation(tmp_path):
    store, thread, task = workspace(tmp_path)
    question = store.ask_question(thread, task, "Choose a route?", "It changes the handoff.",
        [{"label": "化学合成", "description": "Synthesis"}, {"label": "重组表达", "description": "Expression"}])
    store.submit(thread, "化学合成", "answer-test", [], question["id"])
    snapshot = store.snapshot(thread)
    assert snapshot["messages"][-1]["is_option_response"]
    assert not chat_is_chinese(snapshot["messages"])
    assert "Conversation language: English." in context_messages(snapshot)[0]["content"]
    assert snapshot["questions"][0]["response"] == "化学合成"


def test_free_text_answer_can_still_establish_chinese(tmp_path):
    store, thread, task = workspace(tmp_path)
    question = store.ask_question(thread, task, "Choose?", "Why", [{"label": "化学合成"}])
    store.submit(thread, "我想先比较两种路线", "answer-test", [], question["id"])
    snapshot = store.snapshot(thread)
    assert not snapshot["messages"][-1].get("is_option_response")
    assert chat_is_chinese(snapshot["messages"])


@pytest.mark.parametrize("note,chinese", [("Please keep the current scope.", False), ("请保留目前范围。", True)])
def test_option_plus_free_text_uses_only_the_researchers_own_words(tmp_path, note, chinese):
    store, thread, task = workspace(tmp_path)
    question = store.ask_question(thread, task, "Choose?", "Why", [{"label": "化学合成"}])
    response = "化学合成\n\n" + note
    store.submit(thread, response, "answer-test", [], question["id"])
    snapshot = store.snapshot(thread)
    assert snapshot["messages"][-1]["text"] == response
    assert snapshot["messages"][-1]["language_text"] == note
    assert chat_is_chinese(snapshot["messages"]) == chinese


def test_next_step_and_stage_questions_receive_the_conversation_language(tmp_path, monkeypatch):
    from studio import next_step
    seen = []
    def capture(*args, **kwargs):
        seen.append(kwargs["chinese"])
        return None
    monkeypatch.setattr(next_step, "next_step", capture)
    monkeypatch.setattr(next_step, "stage_questions", capture)
    store, thread, _ = workspace(tmp_path)
    store.snapshot(thread)
    assert seen == [False, False]


def test_chinese_card_is_rejected_as_one_fixable_error_before_saving(tmp_path):
    store, thread, task = workspace(tmp_path)
    tools = StudioTools(store, thread, task)
    with pytest.raises(ValueError, match="conversation is in English") as error:
        tools.ask_researcher("这三条走哪种路线？", "这决定交接内容。",
            [{"label": "化学合成", "description": "先订肽。"},
             {"label": "重组表达", "description": "先做构建。"}], recommendation="先从化学合成开始。")
    for field in ["question", "why_it_matters", "recommendation", "options[0].description"]:
        assert field in str(error.value)
    assert not store.snapshot(thread)["questions"]
    tools.ask_researcher("Which route?", "This determines the handoff.",
        [{"label": "Synthesis", "description": "Order peptides."},
         {"label": "Expression", "description": "Plan a construct."}],
        recommendation="Start with synthesis for speed.")
    assert len(store.snapshot(thread)["questions"]) == 1


def test_chinese_conversation_still_accepts_a_chinese_card(tmp_path):
    store, thread, task = workspace(tmp_path, "帮我比较食品包装膜。")
    StudioTools(store, thread, task).ask_researcher("用在哪种食品？", "食品决定后续方案。",
        [{"label": "干燥食品", "description": "低含水量。"},
         {"label": "冷藏食品", "description": "低温储藏。"}], recommendation="先明确食品类型。")
    assert len(store.snapshot(thread)["questions"]) == 1


def test_question_entities_are_plain_text():
    assert _plain_question("&#x9002;合 12 aa **短肽**") == "适合 12 aa 短肽"


@pytest.mark.parametrize("suffix", ["मह", "привет", "확인", "مرحبا", "&#x092E;&#x0939;"])
def test_english_option_cannot_contain_stray_non_latin_prose(tmp_path, suffix):
    store, thread, task = workspace(tmp_path)
    with pytest.raises(ValueError, match=r"options\[0\].label"):
        StudioTools(store, thread, task).ask_researcher("Which route?", "This determines the handoff.",
            [{"label": "Proceed " + suffix, "description": "Use the current scope."},
             {"label": "Revise", "description": "Change the scope."}],
            recommendation="Start with the current scope.")
    assert not store.snapshot(thread)["questions"]


def test_english_scientific_symbols_are_not_language_errors():
    from runtime.deliverable_language import has_non_english_script
    assert not has_non_english_script("α-helix, β-sheet, Bjellqvist pKₐ, µM, μg/mL, 37 °C, ≥ 95%, café")
