"""A formulation-based ordering has to be checkable against the formulation review.

The pre-publication check builds its evidence packet from saved research items,
and formulation reviews were not among them. So when an answer said the
candidates were ordered by how exposed each is to protein, salt and protease
rather than by predicted MIC, the only numbers the reviewer could see were the
evaluation's predicted endpoints -- and it flagged the ordering as a numeric
contradiction because `selectivity_index` sorted them differently.

Three live turns died that way, and the last of them was the checker demanding
the potency ranking that this project spent its previous rounds removing from
the candidate table. The reviewer was not wrong to check; it had nothing else to
check against.
"""
from runtime.studio_store import StudioStore
from studio.claim_review import review_context


def formulation_payload():
    """The shape `review_formulation` saves, trimmed to what the checker needs."""
    def finding(axis, verdict, rank, driver, basis):
        return {"axis": axis, "title_en": axis.replace("_", " "), "title_zh": axis,
                "verdict": verdict, "rank_in_batch": rank, "batch_size": 3,
                "driver_en": driver, "driver_zh": driver, "basis": basis,
                "why_here_en": "tear film carries about 2.5 mg/mL protein",
                "why_here_zh": "泪液蛋白约 2.5 mg/mL",
                "what_to_do_en": "pre-soak", "what_to_do_zh": "先浸泡",
                "how_to_test_en": "0/8/24 h", "how_to_test_zh": "0/8/24 h",
                "reference": "PMC9863661", "applies_to_all": False,
                "statement_en": f"AMP-abcdef-016 is the least exposed of these 3 on {axis}. "
                                "This is a position among the 3 candidates in this batch.",
                "statement_zh": "这是本批 3 条候选之间的相对位置。"}
    def candidate(cid, verdict, rank, charge):
        return {"candidate_id": cid, "missing_descriptors": [],
                "findings": [finding("anionic_protein_masking", verdict, rank,
                                     f"net charge {charge}", ["net_charge", "charge_density"])]}
    return {
        "matrices": [{"key": "tear_film", "name_en": "Tear film / ocular surface", "name_zh": "泪液 / 眼表",
                      "notes_en": "", "notes_zh": "",
                      "conditions": [{"name_en": "Calcium", "name_zh": "钙离子", "value": "~0.36 mM",
                                      "source": "Physiological tear composition"}]}],
        "exposure": [{"matrix_key": "tear_film", "matrix_name_en": "Tear film / ocular surface",
                      "matrix_name_zh": "泪液 / 眼表",
                      "candidates": [candidate("AMP-abcdef-001", "elevated", 3, 4.55),
                                     candidate("AMP-abcdef-003", "moderate", 2, 3.5),
                                     candidate("AMP-abcdef-016", "lower", 1, 2.5)],
                      "recommendation": {"leading_candidate": "AMP-abcdef-016",
                                         "separating_axes": ["anionic_protein_masking"],
                                         "reason_en": "AMP-abcdef-016 is the least exposed of these 3.",
                                         "reason_zh": "AMP-abcdef-016 在这 3 条里暴露最小。"}}],
        "precedent": {"same_environment": 111, "related_technique": 1448,
                      "reporting_activity_after_formulation": 3, "closest": [], "routes": []},
        "assessments": [], "sources": [], "context": {"application_context": "surface_coating"},
    }


def workspace(tmp_path):
    store = StudioStore(tmp_path / "review.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "formulation", "client-abc12345", [])
    store.start(task["id"])
    store.save_item(thread, task["id"], "formulation", "Formulation review", "3 candidates",
                    formulation_payload())
    return store, thread


def test_the_reviewer_is_given_the_exposure_findings_an_ordering_came_from(tmp_path):
    store, thread = workspace(tmp_path)
    context = review_context(store, thread, "chat_answer", {
        "content": "按暴露排序：AMP-abcdef-016 先做，AMP-abcdef-003 次之，AMP-abcdef-001 放最后。"})

    evidence = context["formulation_evidence"]
    assert len(evidence) == 1
    block = evidence[0]["exposure"][0]
    assert block["recommendation"]["leading_candidate"] == "AMP-abcdef-016"
    order = {c["candidate_id"]: c["findings"][0]["rank_in_batch"] for c in block["candidates"]}
    assert order == {"AMP-abcdef-001": 3, "AMP-abcdef-003": 2, "AMP-abcdef-016": 1}


def test_the_charge_behind_a_verdict_travels_with_it(tmp_path):
    """"001 as the high-charge control" was flagged as invented because the
    evaluation payload lists only predicted MIC, HC50 and selectivity. The charge
    is a saved fact -- it is the driver of the finding."""
    store, thread = workspace(tmp_path)
    context = review_context(store, thread, "chat_answer",
                             {"content": "AMP-abcdef-001 作为高电荷对照。"})
    findings = context["formulation_evidence"][0]["exposure"][0]["candidates"]
    high = next(c for c in findings if c["candidate_id"] == "AMP-abcdef-001")
    assert "4.55" in high["findings"][0]["driver_en"]
    assert "net_charge" in high["findings"][0]["basis"]


def test_the_qualification_travels_with_the_verdict(tmp_path):
    """So the reviewer can tell a position among a batch from a property."""
    store, thread = workspace(tmp_path)
    context = review_context(store, thread, "chat_answer", {"content": "AMP-abcdef-016 暴露最小。"})
    finding = context["formulation_evidence"][0]["exposure"][0]["candidates"][0]["findings"][0]
    assert "position among" in finding["statement_en"]
    assert finding["verdict"] and finding["batch_size"] == 3


def test_the_matrix_numbers_and_precedent_counts_are_checkable(tmp_path):
    store, thread = workspace(tmp_path)
    context = review_context(store, thread, "chat_answer",
                             {"content": "泪液钙约 0.36 mM，同环境先例 111 篇。"})
    evidence = context["formulation_evidence"][0]
    assert evidence["matrix_conditions"][0]["conditions"][0]["value"] == "~0.36 mM"
    assert evidence["precedent_counts"]["same_environment"] == 111
    # Counts of indexed papers, never counts of successes.
    assert evidence["precedent_counts"]["reporting_activity_after_formulation"] == 3


def test_a_research_thread_with_no_formulation_review_carries_an_empty_list(tmp_path):
    store = StudioStore(tmp_path / "empty.sqlite")
    thread = store.create_thread()["id"]
    context = review_context(store, thread, "chat_answer", {"content": "No formulation here."})
    assert context["formulation_evidence"] == []


def test_the_rules_tell_the_reviewer_not_to_check_exposure_against_potency(tmp_path):
    """The rule that stops the specific false finding, stated where the reviewer reads it."""
    from studio.claim_review import REVIEW_RULES
    assert "formulation_evidence" in REVIEW_RULES
    assert "never against predicted MIC, HC50 or selectivity_index" in REVIEW_RULES
    # And it still refuses a rank written as a property.
    assert "causal_overclaim" in REVIEW_RULES.split("formulation_evidence", 1)[1]


def test_the_matrices_people_actually_work_in_are_modelled_and_saline_says_when_it_is_not():
    """Regression: a dairy vet asked for an intramammary infusion and the card read
    "使用环境：生理盐水 / 缓冲液（体外）". Milk is not saline, and fat partitioning and
    casein binding are exactly what decides that peptide. Milk is modelled now, along
    with the other environments that kept falling through; saline still stands in when
    nothing matches, and says so when it does.
    """
    from amp.formulation.matrices import PROFILES, environment_was_recognised, matrices_for
    expected = {
        '奶牛乳房炎乳内灌注，环境是牛奶': ['milk'],
        '囊性纤维化雾化吸入抗铜绿假单胞菌': ['respiratory_mucus'],
        # The environment leads, the technique follows.
        '长期留置导尿管涂层，反复尿路感染': ['urine', 'material_surface'],
        '牙周炎含漱液': ['saliva'],
        '口服给药的抗菌肽': ['intestinal'],
        '阴道用抗菌肽治细菌性阴道病': ['vaginal_fluid'],
        '干酪里做生物防腐，延长保质期': ['food_matrix'],
        '中重度湿疹皮肤上的金葡菌定植': ['skin_surface'],
    }
    for request, keys in expected.items():
        assert [m.key for m in matrices_for('unknown', request)] == keys, request
        assert environment_was_recognised('unknown', request) is True, request
    # Short keys must not swallow unrelated words: 尿 is inside 糖尿病, "uti" inside
    # "solution", "colon" inside "colonization", 肉 inside 肉芽组织.
    assert [m.key for m in matrices_for('wound', '糖尿病足溃疡创面，渗出多，有肉芽组织')] == ['wound_exudate']
    assert 'urine' not in [m.key for m in matrices_for('unknown', 'multipurpose lens solution with PHMB')]
    assert 'intestinal' not in [m.key for m in matrices_for('unknown', 'nasal colonization by S. aureus')]
    # 肉 has to reach 鸡胸肉 without reaching 肉芽组织, so it is a pattern, not a substring.
    assert [m.key for m in matrices_for('unknown', '即食鸡胸肉真空包装涂层防腐')] == ['food_matrix', 'material_surface']
    assert [m.key for m in matrices_for('wound', '糖尿病足溃疡，有肉芽组织')] == ['wound_exudate']
    # Where the peptide is used leads; how it is presented there follows. Which one
    # led used to depend on the order the keyword table happens to be written in.
    for request in ('即食鸡胸肉真空包装涂层防腐', '导尿管硅胶表面共价涂层，尿路感染', '隐形眼镜表面固定化涂层'):
        keys = [m for m in matrices_for('unknown', request)]
        assert keys[0].is_use_environment, request
    # Nothing recognised still falls back to saline, and still admits that it did.
    assert [m.key for m in matrices_for('unknown', '随便做个抗菌肽')] == ['saline_buffer']
    assert environment_was_recognised('unknown', '随便做个抗菌肽') is False
    # Every profile carries the fields the exposure axes read off it.
    for key, profile in PROFILES.items():
        assert profile.dominant_stressors and profile.conditions, key
        assert all(c.source for c in profile.conditions), key
        assert profile.notes_en and profile.notes_zh, key


def test_the_environment_comes_from_the_researchers_words_not_the_models_query(tmp_path):
    """Regression: a tilapia feed-additive project said "feed additive" and "fish gut"
    in its own first message; the model's query to review_formulation said neither, and
    the review ran against saline. Which environment a project is in is a property of
    the project, not of how the model phrased its search.
    """
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp_path / 'matrix.sqlite')
    tid = store.create_thread()['id']
    task, _ = store.submit(tid, 'We want an AMP as a feed additive for tilapia; it has to survive '
                                'extrusion pelleting and then the fish gut.', 'aqua', [])
    store.start(task['id'])
    # The matching itself is what this checks, with the researcher's message in place
    # of the model's query, which is the substitution the live failure turned on.
    from amp.formulation.matrices import environment_was_recognised, matrices_for
    words = ' '.join(m['text'] for m in store.snapshot(tid)['messages'] if m['role'] == 'user')
    query = 'peptide stability during processing'
    assert [m.key for m in matrices_for('unknown', query)] == ['saline_buffer'], 'the query alone says nothing'
    assert [m.key for m in matrices_for('unknown', query + '\n' + words)] == ['intestinal']
    assert environment_was_recognised('unknown', query + '\n' + words) is True


def test_the_card_can_say_which_environment_it_read_and_offer_the_correction():
    """Which environment a project is in is read out of the researcher's words, and
    reading can be wrong -- two were wrong in one afternoon of testing. It is cheap to
    fix now and expensive later, because the whole formulation and experiment branch
    stands on it. The reversibility rule says state it and offer the correction rather
    than block on a question, so the card carries both.
    """
    from amp.formulation.matrices import PROFILES, use_environment_choices
    choices = use_environment_choices()
    keys = {c['key'] for c in choices}
    assert {'milk', 'urine', 'saliva', 'respiratory_mucus', 'skin_surface'} <= keys
    # A technique is not something to swap an environment for.
    assert 'material_surface' not in keys and 'hydrogel_dressing' not in keys
    assert all(c['name_en'] and c['name_zh'] for c in choices)
    assert keys == {k for k, p in PROFILES.items() if p.is_use_environment}
