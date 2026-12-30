"""A saved analysis must not re-send its whole text on every later request.

One formulation review in a live thread was 95,585 characters, 76,582 of them per-axis
exposure findings in two languages, and it sat in the system message of every request in that
research afterwards -- about 24k tokens re-sent each turn on a thread already at 94k prompt
tokens. Two such reviews would not have fitted in the window.
"""
import json
from studio.agent import compact_saved_analysis, context_messages


def finding(axis, verdict):
    return {"axis": axis, "verdict": verdict, "title_en": "Binding to matrix protein",
            "title_zh": "基质蛋白结合", "driver_en": "Boman binding proxy 1.87, GRAVY -0.69",
            "driver_zh": "Boman 结合代理值 1.87，GRAVY -0.69",
            "why_here_en": "Wound exudate carries roughly 35 mg/mL protein, mostly albumin. " * 8,
            "why_here_zh": "创面渗出液约含 35 mg/mL 蛋白，以白蛋白为主。" * 8}


def formulation():
    return {"id": "research_" + "a" * 20, "kind": "formulation", "title": "Formulation review · DFU",
            "precedent": {"note": "kept"}, "matrices": ["wound_exudate"],
            "exposure": [{"matrix_key": "wound_exudate", "matrix_name_en": "Wound exudate",
                          "matrix_name_zh": "创面渗出液", "recommendation": "compare a gel against the cream",
                          "candidates": [{"candidate_id": "AMP-68b710-005",
                                          "findings": [finding("protein_binding", "moderate"),
                                                       finding("proteolysis", "high")]}]}]}


def test_the_verdicts_stay_and_the_prose_comes_back_by_reading_the_record():
    before = len(json.dumps(formulation(), ensure_ascii=False))
    compact = compact_saved_analysis(formulation())
    after = len(json.dumps(compact, ensure_ascii=False))
    assert after < before / 3, f'{before} -> {after}'

    matrix = compact["exposure"][0]
    assert matrix["matrix_key"] == "wound_exudate" and matrix["recommendation"] == "compare a gel against the cream"
    assert matrix["candidates"][0]["verdict_by_axis"] == {"protein_binding": "moderate", "proteolysis": "high"}
    assert "why_here_en" not in json.dumps(compact, ensure_ascii=False), 'the prose is what was dropped'
    assert compact["precedent"] == {"note": "kept"}, 'only the exposure detail is indexed'
    assert "read_research_item(item_id='research_" + "a" * 20 + "')" in compact["exposure_detail"]


def test_an_analysis_without_exposure_is_untouched():
    evaluation = {"id": "research_b", "kind": "evaluation", "candidate_ids": ["AMP-1"], "summary": "3 candidates"}
    assert compact_saved_analysis(evaluation) is evaluation
    assert compact_saved_analysis({"id": "x", "kind": "formulation", "exposure": []})["exposure"] == []


def test_the_request_context_carries_the_indexed_form(tmp_path):
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp_path / 'isolated.sqlite')
    thread = store.create_thread()['id']
    task, _ = store.submit(thread, 'Compare formulations for a wound gel.', 'request', [])
    store.start(task['id'])
    payload = formulation()
    store.save_item(thread, task['id'], 'formulation', 'Formulation review · DFU', '1 candidate',
                    {k: v for k, v in payload.items() if k not in {'id', 'kind', 'title'}})
    system = context_messages(store.snapshot(thread))[0]['content']
    assert 'why_here_en' not in system, 'the bilingual prose never reaches the prompt'
    assert '"protein_binding": "moderate"' in system.replace("'", '"') or 'protein_binding' in system


def test_a_published_sequence_pasted_by_the_researcher_is_recognised(amp_catalog, tmp_path):
    """A researcher pasted KRIVQRIKDFLR as a peptide "we synthesised ourselves".

    It is LL-37 fragment KR-12, which this catalog holds with nine measured MIC records across
    six organisms and a row of single-substitution analogues. The whole answer was written as
    though the sequence were theirs and unpublished; the model's own lookup failed because it
    searched by a name nobody had given it. An exact sequence match is not an inference.
    """
    from runtime.studio_store import StudioStore
    from studio.agent import published_peptides_the_researcher_pasted as recognise
    store = StudioStore(tmp_path / 'isolated.sqlite')
    thread = store.create_thread()['id']
    store.submit(thread, '我们手里有一条自己合成的 KRIVQRIKDFLR，对牙龈卟啉单胞菌 MIC 大概 16 µg/mL。', 'request', [])
    found = recognise(store.snapshot(thread))
    assert [row['name'] for row in found] == ['LL-37 fragment KR-12']
    assert found[0]['written_as'] == 'KRIVQRIKDFLR' and found[0]['internal_id'] == 'AMPILOT-08595'
    assert found[0]['measured']['mic_records'] == 9 and found[0]['measured']['wet_lab_measured'] is True
    assert 'compare_reference_peptide' in found[0]['note']


def test_candidate_ids_and_unknown_sequences_recognise_nothing(tmp_path):
    from runtime.studio_store import StudioStore
    from studio.agent import published_peptides_the_researcher_pasted as recognise
    store = StudioStore(tmp_path / 'isolated.sqlite')
    thread = store.create_thread()['id']
    store.submit(thread, '把 AMP-9ba63a-010 和 AMP-9ba63a-014 都留下，序列 WWWWWWWWWWWWKKKK 先不做。', 'request', [])
    assert recognise(store.snapshot(thread)) == []
    assert recognise({'messages': []}) == []


# --- The same review, read back by the model ------------------------------------------
#
# compact_saved_analysis above fixed the system message. read_research_item was the other
# route to the same payload and had no bound at all: it returned every kind except
# evaluation whole. A live turn on 2026-09-29 died on HTTP 400 carrying 970,118
# characters -- reading one sixteen-candidate review took the request from 477 KB to
# 942 KB in a single step, and the report it was reading for had already been saved.

import pytest

from runtime.studio_store import StudioStore
from studio.research import formulation_for_reading
from studio.tools import StudioTools

AXES = ("protein_binding", "proteolysis", "divalent_cations", "ionic_strength", "biofilm_state")


def full_finding(axis, candidate, rank):
    """A finding as the reviewer writes it: the axis explained, then this candidate's place
    in the batch, then a sentence composing the two."""
    return {"axis": axis, "verdict": "moderate", "rank_in_batch": rank, "batch_size": 16,
            "title_en": "Binding to matrix protein", "title_zh": "基质蛋白结合",
            "driver_en": "Boman binding proxy 1.21, GRAVY -0.78",
            "driver_zh": "Boman 结合代理值 1.21，GRAVY -0.78",
            "why_here_en": "Wound exudate carries roughly 35 mg/mL protein, mostly albumin. "
                           "A peptide bound to albumin is not available to the target. " * 2,
            "why_here_zh": "创面渗出液中蛋白约 35 mg/mL，以白蛋白为主。结合在白蛋白上的肽对目标菌是不可用的。" * 2,
            "what_to_do_en": "Assay in the protein load the peptide will actually meet. " * 2,
            "what_to_do_zh": "在肽真正会遇到的蛋白负荷下做实验，而不是只用培养基。" * 2,
            "how_to_test_en": "Run the MIC with and without 10-50% serum. " * 2,
            "how_to_test_zh": "在有/无 10–50% 血清下各测一次 MIC，比较位移。" * 2,
            "reference": "Boman index; serum-protein binding is a documented AMP failure mode.",
            "basis": ["boman_binding_proxy", "gravy_kyte_doolittle"],
            "statement_en": f"On Binding to matrix protein in Wound exudate, {candidate} is in the "
                            f"middle of these 16 (Boman binding proxy 1.21, GRAVY -0.78). " * 2,
            "statement_zh": f"在创面渗出液的基质蛋白结合这一项上，{candidate} 在这 16 条里居中。" * 2}


def review(matrices=2, candidates=16):
    """The shape that failed: two matrices over the same sixteen candidates."""
    ids = [f"AMP-20a1dd-{n:03d}" for n in range(1, candidates + 1)]
    return {"context": {"use": "burn wound"}, "matrices": ["wound_exudate", "hydrogel_dressing"],
            "precedent": {"records": 598}, "evidence_type": "heuristic_review",
            "exposure": [{"matrix_key": f"matrix_{m}", "matrix_name_en": "Wound exudate",
                          "matrix_name_zh": "创面渗出液", "recommendation": "compare a gel first",
                          "candidates": [{"candidate_id": cid,
                                          "findings": [full_finding(a, cid, i + 1) for a in AXES]}
                                         for i, cid in enumerate(ids)]}
                         for m in range(matrices)],
            "sources": [{"id": f"s_{n:012d}", "title": "A burn wound study.", "year": "2024",
                         "coverage": "abstract", "abstract": "Long abstract text. " * 200}
                        for n in range(14)]}


def test_reading_a_review_does_not_cost_the_turn_that_reads_it():
    """The incident, as a size. 400 KB in one tool result is most of a context window."""
    raw = len(json.dumps(review(), ensure_ascii=False))
    read = len(json.dumps(formulation_for_reading(review()), ensure_ascii=False))
    assert raw > 300_000, f'the fixture has to be the size that broke it, not a toy ({raw})'
    assert read < raw / 3, f'{raw} -> {read}'


def test_every_candidate_keeps_its_own_verdict_on_every_axis():
    """The bound is repetition removed, not candidates dropped -- the review is a
    comparison, and a comparison missing rows is a different claim."""
    compact = formulation_for_reading(review())
    for matrix in compact["exposure"]:
        assert len(matrix["candidates"]) == 16
        for row in matrix["candidates"]:
            assert {a for a in AXES} <= set(row)
            for axis in AXES:
                assert row[axis]["verdict"] == "moderate"
                assert "Boman" in row[axis]["driver_en"]
                assert row[axis]["rank_in_batch"]


def test_the_axis_is_explained_once_for_the_matrix_not_once_per_candidate():
    compact = formulation_for_reading(review())
    matrix = compact["exposure"][0]
    assert {a["axis"] for a in matrix["axes"]} == set(AXES)
    assert all("35 mg/mL" in json.dumps(a, ensure_ascii=False) for a in matrix["axes"])
    rows = json.dumps(matrix["candidates"], ensure_ascii=False)
    assert "35 mg/mL" not in rows, 'the environment does not change per candidate'
    assert "what_to_do_en" not in rows and "how_to_test_en" not in rows


def test_what_it_drops_is_only_what_the_rest_composes():
    """statement_* was the largest field and says the verdict, the driver and why_here
    over again in one sentence. All three are kept."""
    compact = json.dumps(formulation_for_reading(review()), ensure_ascii=False)
    assert "statement_en" not in compact and "statement_zh" not in compact
    assert "why_here_zh" in compact and "driver_zh" in compact and "verdict" in compact


def test_sources_keep_their_identity_and_lose_only_their_abstracts():
    """The same trade the search compactor makes: a source ID still reads back in full."""
    compact = formulation_for_reading(review())
    assert [s["id"] for s in compact["sources"]] == [f"s_{n:012d}" for n in range(14)]
    assert "Long abstract text." not in json.dumps(compact["sources"], ensure_ascii=False)
    assert all(s["coverage"] == "abstract" for s in compact["sources"]), 'coverage still says what was read'
    assert "read a source ID" in compact["source_reading_note"]


def test_a_review_with_nothing_in_it_is_returned_unchanged():
    assert formulation_for_reading({"context": {}}) == {"context": {}}
    assert formulation_for_reading({"exposure": []}) == {"exposure": []}


def test_the_reader_applies_it_and_no_kind_reads_back_unbounded(tmp_path):
    """The route that actually failed. read_research_item bounded an evaluation and
    returned everything else whole; this asserts the bound where the model meets it."""
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批抗菌肽", "request-id", [])
    store.start(task["id"])
    saved = store.save_item(thread, task["id"], "formulation", "Formulation review",
                            "Two matrices over sixteen candidates", review())
    out = StudioTools(store, thread, task["id"]).read_research_item(saved["id"])
    size = len(json.dumps(out, ensure_ascii=False, default=str))
    assert size < 150_000, f'a single tool result of {size} characters is most of a window'
    assert len(out["payload"]["exposure"][0]["candidates"]) == 16


# --- And the long thread ---------------------------------------------------------------
#
# Bounding each read fixed the step. It does not fix the thread: every read stays in every
# later request for the rest of the research, so a thread simply gets heavier until it
# stops. The search compactor has done this for discovery results all along; analysis
# reads are the same shape of thing and were not covered.

from studio.agent import CompatibleEngine


def tool_message(call_id, payload):
    return {"role": "tool", "tool_call_id": call_id,
            "content": json.dumps(payload, ensure_ascii=False)}


def call(call_id, name):
    return {"role": "assistant", "tool_calls": [{"id": call_id, "function": {"name": name}}]}


def analysis(n, candidates=8):
    return {"item_id": f"research_{n}", "version": 1, "section": "comparison",
            "evidence_note": "These are saved calculations, not measurements.",
            "candidates": [{"candidate_id": f"C-{i:02d}", "summary": {"charge": 2.1},
                            "predictions": [{"value": 10 + i, "note": "x" * 600}]}
                           for i in range(candidates)]}


def thread_with(reads):
    chat = [{"role": "system", "content": "…"}, {"role": "user", "content": "设计一批抗菌肽"}]
    for n in range(reads):
        chat.append(call(f"c{n}", "read_research_item"))
        chat.append(tool_message(f"c{n}", analysis(n)))
    return chat


def sizes(chat):
    return [len(m.get("content") or "") for m in chat if m.get("role") == "tool"]


def test_older_reads_become_pointers_and_the_newest_stay_whole():
    chat = thread_with(5)
    before = sizes(chat)
    result, stats = CompatibleEngine._request_context(chat)
    after = sizes(result)
    assert stats["compacted_analysis_reads"] == 3, 'the last two are what the turn works from'
    assert after[-2:] == before[-2:], 'the newest reads are untouched'
    assert all(a < b / 4 for a, b in zip(after[:3], before[:3]))
    assert stats["saved_characters"] > 0


def test_a_pointer_still_says_which_analysis_it_was():
    """A compacted read has to be re-readable. Dropping the item_id would leave the model
    knowing something was read and not what."""
    result, _ = CompatibleEngine._request_context(thread_with(4))
    first = json.loads(result[3]["content"])
    assert first["item_id"] == "research_0" and first["version"] == 1
    assert first["section"] == "comparison"
    assert first["compacted_analysis_read"] is True
    assert "candidates" in first["fields_not_repeated"]
    assert "read it again" in first["reading_note"]


def test_it_is_a_pointer_and_never_a_summary():
    """The rule this file exists for: what is removed is recoverable by the same call, and
    nothing is invented in its place."""
    result, _ = CompatibleEngine._request_context(thread_with(4))
    first = json.loads(result[3]["content"])
    assert "candidates" not in first, 'the body is gone, not shortened into a claim'
    assert first["evidence_note"] == "These are saved calculations, not measurements.", \
        'a small field is identity or a caveat and stays verbatim'


def test_a_short_read_is_left_alone():
    """Compacting a result that has no body would cost its fidelity for nothing."""
    chat = [call("c0", "read_research_item"),
            tool_message("c0", {"item_id": "research_0", "version": 1, "readiness": "ok"}),
            call("c1", "read_research_item"), tool_message("c1", analysis(1)),
            call("c2", "read_research_item"), tool_message("c2", analysis(2)),
            call("c3", "read_research_item"), tool_message("c3", analysis(3))]
    before = sizes(chat)
    result, stats = CompatibleEngine._request_context(chat)
    assert sizes(result)[0] == before[0], 'nothing in it was a body'
    assert stats["compacted_analysis_reads"] == 1


def test_it_does_not_touch_the_tools_whose_result_is_the_reasoning():
    """A generated batch or a saved plan is what later steps refer to by position in the
    conversation, not something re-read by ID."""
    chat = [call("c0", "prepare_candidates"), tool_message("c0", analysis(0)),
            call("c1", "update_research_plan"), tool_message("c1", analysis(1)),
            call("c2", "read_research_item"), tool_message("c2", analysis(2)),
            call("c3", "read_research_item"), tool_message("c3", analysis(3)),
            call("c4", "read_research_item"), tool_message("c4", analysis(4))]
    before = sizes(chat)
    result, stats = CompatibleEngine._request_context(chat)
    assert sizes(result)[:2] == before[:2]
    assert stats["compacted_analysis_reads"] == 1


def test_searches_and_reads_are_compacted_in_the_same_pass():
    chat = [call("s0", "search_evidence"),
            tool_message("s0", {"status": "ok", "query": "burn wound",
                                "sources": [{"id": f"s_{i}", "title": "A study.",
                                             "abstract": "Long text. " * 200} for i in range(8)]}),
            call("s1", "search_evidence"), tool_message("s1", {"status": "ok", "sources": []}),
            call("s2", "search_evidence"), tool_message("s2", {"status": "ok", "sources": []}),
            call("c0", "read_research_item"), tool_message("c0", analysis(0)),
            call("c1", "read_research_item"), tool_message("c1", analysis(1)),
            call("c2", "read_research_item"), tool_message("c2", analysis(2))]
    _, stats = CompatibleEngine._request_context(chat)
    assert stats["compacted_search_messages"] == 1 and stats["compacted_analysis_reads"] == 1


def test_the_tool_hands_back_the_same_bounded_view_the_reader_gives():
    """Two routes to the same payload, and only the reader was bounded -- so a review
    arrived whole in the turn that produced it, before anyone could read it back."""
    from studio.research import formulation_result
    saved = {"id": "research_f", "title": "Formulation review · burn wound", "version": 1}
    handed = formulation_result(saved, review(), [{"id": "s_1", "title": "A study."}])
    raw = len(json.dumps(review(), ensure_ascii=False))
    out = len(json.dumps(handed, ensure_ascii=False))
    assert out < raw / 3, f'{raw} -> {out}'
    assert handed["id"] == "research_f" and handed["title"].startswith("Formulation review")
    assert "statement_en" not in json.dumps(handed, ensure_ascii=False)
    for matrix in handed["exposure"]:
        assert len(matrix["candidates"]) == 16, 'every candidate it reviewed is still there'
