"""Provisional model content must never replace a visible conversation answer."""
import pytest

from runtime.studio_store import StudioStore
from studio.agent import StudioRunner, Cancelled


def setup(tmp_path):
    store = StudioStore(tmp_path / 'isolated.sqlite')
    thread = store.create_thread()['id']
    task, _ = store.submit(thread, 'Compare the evidence and save the requested note.', 'request', [])
    return store, thread, task['id']


def answers(store, thread):
    return [e['data']['text'] for e in store.events(thread, 0, 500) if e['kind'] == 'answer.updated']


def test_tool_preamble_stays_out_of_answer_and_reconnect_snapshot(tmp_path):
    store, thread, task = setup(tmp_path)
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            answer('I will first inspect')
            answer('I will first inspect the sources.')
            progress('agent.commentary', {'text': 'Inspecting the available sources.'})
            assert answers(store, thread) == []
            assert not any(m['role'] == 'assistant' for m in store.snapshot(thread)['messages'])
            answer('The comparison')
            answer('The comparison is saved; one assumption remains open.', True)
            assert answers(store, thread) == []
    StudioRunner(store, engine_factory=Engine).run(thread, task)
    assert answers(store, thread) == ['The comparison is saved; one assumption remains open.']
    assert store.snapshot(thread)['tasks'][-1]['status'] == 'completed'
    assert any(e['kind'] == 'agent.commentary' for e in store.events(thread, 0))


def test_completion_review_only_publishes_recovered_delivery(tmp_path):
    store, thread, task = setup(tmp_path)
    runs = []
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            runs.append(messages)
            assert answers(store, thread) == []
            if len(runs) == 1:
                invoke('update_research_plan', {'objective': 'Save note', 'constraints': [], 'open_questions': [], 'work_items': [{'title': 'Save note', 'status': 'in_progress'}]})
                answer('I can save a note next.', True)
            else:
                assert any('I can save a note next.' in m.get('content', '') and m['role'] == 'system' for m in messages)
                assert [m for m in messages if m['role'] != 'system'][-1]['role'] == 'user'
                result = invoke('create_document', {'title': 'Evidence note', 'content': 'An assumption remains open.'})
                answer('Saved: ' + result['document_link'], True)
                invoke('update_research_plan', {'objective': 'Save note', 'constraints': [], 'open_questions': [], 'work_items': [{'title': 'Save note', 'status': 'completed', 'result_ids':[result['id']]}]})
    StudioRunner(store, engine_factory=Engine).run(thread, task)
    assert len(runs) == 2
    assert len(answers(store, thread)) == 1
    assert answers(store, thread)[0].startswith('Saved: ')
    assert len(store.snapshot(thread)['artifacts']) == 1


def test_question_publishes_its_explanation_not_an_earlier_draft(tmp_path):
    store, thread, task = setup(tmp_path)
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            answer('A provisional conclusion.', True)
            invoke('ask_researcher', {'question': 'Which route fits your lab?', 'why_it_matters': 'The routes need different materials.', 'options': [{'label': 'Route A', 'description': 'One option'}, {'label': 'Route B', 'description': 'Another option'}], 'recommendation': 'I would start from Route A; it needs the fewest new materials.'})
    StudioRunner(store, engine_factory=Engine).run(thread, task)
    # The provisional draft must not survive. The explanation itself lives on the
    # question card, which renders it directly under this point in the conversation,
    # so publishing it again above the card would say the same sentence twice.
    assert 'A provisional conclusion.' not in answers(store, thread)
    assert store.snapshot(thread)['questions'][-1]['payload']['why'] == 'The routes need different materials.'
    assert store.snapshot(thread)['tasks'][-1]['status'] == 'waiting'


@pytest.mark.parametrize('stop', ['failure', 'cancel'])
def test_incomplete_turn_does_not_publish_a_draft(tmp_path, stop):
    store, thread, task = setup(tmp_path)
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            answer('Unfinished answer')
            if stop == 'cancel':
                store.cancel(thread)
                raise Cancelled()
            raise RuntimeError('Provider interrupted')
    StudioRunner(store, engine_factory=Engine).run(thread, task)
    assert answers(store, thread) == []
    assert store.snapshot(thread)['tasks'][-1]['status'] == ('cancelled' if stop == 'cancel' else 'failed')


@pytest.mark.parametrize('review_available', [True, False])
def test_scientific_chat_is_checked_before_any_publication(tmp_path, monkeypatch, review_available):
    from studio import agent as agent, claim_review as review
    store, thread, task = setup(tmp_path)
    draft = 'A substantive scientific recommendation. ' * 20 + '[Study](source:s_123456789abc)'
    corrected = 'A bounded comparison; the intended use remains unknown.'
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            answer(draft, True)
    monkeypatch.setattr(agent, 'CompatibleEngine', Engine)
    monkeypatch.setattr(agent, 'model_config', lambda: {'api_key':'fixture', 'model':'fixture', 'allowed_models':['fixture'], 'engine':'compatible'})
    def check(context, config, progress):
        assert answers(store, thread) == []
        assert context['draft'] == draft and context['save_tool'] == 'chat_answer'
        if not review_available:
            raise RuntimeError('Review unavailable; saved work remains.')
        return corrected
    monkeypatch.setattr(review, 'checked_answer', check)
    StudioRunner(store).run(thread, task)
    assert answers(store, thread) == ([corrected] if review_available else [])
    assert store.snapshot(thread)['tasks'][-1]['status'] == ('completed' if review_available else 'failed')


def test_a_closing_offer_that_survived_the_retry_is_dropped_not_published():
    """The guard for a closing offer fires once and asks the turn to do the work
    instead, which is right when the work was already requested. A live turn delivered
    its three candidates and the whole preservative plan, kept the sentence through that
    pass, and shipped 如果你要，我下一步可以把这份文档再压成一个更像实验室 SOP 的版式.
    """
    from studio.agent import without_a_closing_offer
    answer = ('已把方案收敛成三条：010、013、016。\n'
              '山梨酸钾先作为配方变量。\n'
              '如果你要，我下一步可以把这份文档再压成一个更像实验室 SOP 的版式。')
    trimmed = without_a_closing_offer(answer)
    assert trimmed.endswith('山梨酸钾先作为配方变量。')
    assert '如果你要' not in trimmed
    # Mid-paragraph text is untouched, and a lone line is never removed.
    kept = '如果你要，我下一步可以把它压成 SOP。\n这三条的 selectivity 分别是 7.8、6.6、5.1。'
    assert without_a_closing_offer(kept) == kept
    only = '如果你要，我下一步可以继续。'
    assert without_a_closing_offer(only) == only
    assert without_a_closing_offer('结果已保存，未验证。') == '结果已保存，未验证。'


def test_suppressing_a_duplicate_answer_never_leaves_the_chat_empty(tmp_path):
    """Regression: a live intake searched three times, read five documents on intranasal
    peptides and preservative compatibility, was gated out of generating, asked its
    question -- and published nothing at all, because the only text it had was the card's
    own why line and the duplicate rule correctly removed it. What the turn holds is a
    saved fact, so the fallback says that rather than nothing.
    """
    store, thread, task = setup(tmp_path)
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            invoke('update_research_plan', {'objective': 'Scope the nasal spray', 'work_items': []})
            answer('The routes need different materials.', True)
            invoke('ask_researcher', {'question': 'Which route fits your lab?',
                'why_it_matters': 'The routes need different materials.',
                'options': [{'label': 'Route A', 'description': 'One option'},
                            {'label': 'Route B', 'description': 'Another option'}],
                'recommendation': 'I would start from Route A; it needs the fewest new materials.'})
    StudioRunner(store, engine_factory=Engine).run(thread, task)
    published = [m['text'] for m in store.snapshot(thread)['messages'] if m['role'] == 'assistant']
    assert published and published[-1].strip(), 'the chat above a card is never empty'
    assert published[-1] != 'The routes need different materials.', 'and it is not the card repeated'
    assert '阶段' in published[-1] or 'stage' in published[-1].lower()


def test_the_saved_work_receipt_only_blames_the_review_when_the_review_is_why(tmp_path):
    """Reused as the fallback for an answer that merely repeated its own question card,
    this receipt told a researcher their summary had failed a consistency check that
    never ran."""
    from studio.agent import saved_work_reply
    store, thread, task = setup(tmp_path)
    store.start(task)
    store.save_item(thread, task, 'generation', 'Candidate generation', '16 candidates',
                    {'generation': {'returned_count': 16}})
    snapshot = store.snapshot(thread)
    assert 'did not clear the pre-publication consistency check' in saved_work_reply(snapshot, task)
    quiet = saved_work_reply(snapshot, task, review_withheld=False)
    assert quiet.startswith('Saved in this turn:') and 'consistency check' not in quiet


def test_a_document_this_turn_saved_is_linked_even_when_the_answer_forgets_it(tmp_path):
    """Regression: asked for a protocol, a turn wrote a full burn-wound plan, saved it
    with create_document, and published a re-asked question instead — the deliverable
    existed and was invisible. The report receipt only speaks for an illustrated
    report, so an ordinary saved document had nothing behind it.
    """
    store, thread, task = setup(tmp_path)
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            invoke('update_research_plan', {'objective': 'Write the protocol', 'work_items': []})
            invoke('create_document', {'title': '烧伤创面外用方案', 'content': '完整实验方案。'})
            answer('两条路线我都写了，你选一条就行。', True)
    StudioRunner(store, engine_factory=Engine).run(thread, task)
    snapshot = store.snapshot(thread)
    published = [m['text'] for m in snapshot['messages'] if m['role'] == 'assistant'][-1]
    assert '两条路线我都写了' in published, 'the turn keeps its own words'
    assert 'document:' + snapshot['artifacts'][0]['id'] in published, 'and the document is reachable'
    # The lead-in follows the thread's language; this fixture's request is English.
    assert 'Saved in this turn' in published or '这一轮保存的文档' in published


def test_an_answer_that_repeats_its_closing_block_publishes_it_once(tmp_path):
    """Regression: an answer closed with its own question and all three of its options
    a second time, so the researcher read the same menu twice inside one message. The
    existing collapse only caught an answer that was exactly two identical halves."""
    from studio.agent import StudioRunner
    store, thread, task = setup(tmp_path)
    menu = '**要滞留还是要释放？**\n\n- 滞留：偏敷料。\n- 释放：偏创面液。'
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            invoke('update_research_plan', {'objective': 'Pick a route', 'work_items': []})
            answer('先说清楚路线。\n\n' + menu + '\n\n你直接选一个就行。\n\n' + menu, True)
    StudioRunner(store, engine_factory=Engine).run(thread, task)
    published = [m['text'] for m in store.snapshot(thread)['messages'] if m['role'] == 'assistant'][-1]
    assert published.count('要滞留还是要释放') == 1
    assert '你直接选一个就行' in published


def test_a_chat_citation_labelled_with_its_own_id_is_given_the_papers_name(tmp_path):
    """Regression: a live answer cited its evidence as [s_65d235a04bbd](source:s_65d235a04bbd)
    three times in one paragraph. Reports were fixed for this; chat was not, and chat is
    where most citations are read."""
    store, thread, task = setup(tmp_path)
    store.start(task)
    store.save_sources(thread, [{'id': 's_' + 'b' * 12, 'collection': 'literature',
                                 'title': 'Antibacterial Efficacy of a Chitosan-Based Hydrogel',
                                 'excerpt': 'Burn wound model.', 'coverage': 'abstract',
                                 'limitation': 'Animal model, not a clinical result.'}], task)
    store.finish(thread, task, 'completed')
    follow, _ = store.submit(thread, '继续', 'cite-chat', [])
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            invoke('update_research_plan', {'objective': 'Pick the carrier', 'work_items': []})
            answer('烧伤创面有直接证据 [s_bbbbbbbbbbbb](source:s_bbbbbbbbbbbb)，另见 [我们自己的读法](source:s_bbbbbbbbbbbb)。', True)
    StudioRunner(store, engine_factory=Engine).run(thread, follow['id'])
    published = [m['text'] for m in store.snapshot(thread)['messages'] if m['role'] == 'assistant'][-1]
    assert '[Antibacterial Efficacy of a Chitosan-Based Hydrogel](source:s_bbbbbbbbbbbb)' in published
    assert '[s_bbbbbbbbbbbb](' not in published
    assert '[我们自己的读法](source:s_bbbbbbbbbbbb)' in published, 'a label the model wrote is its own'


def test_a_link_that_goes_nowhere_becomes_its_own_text():
    """A live answer offered "[首批设计任务确认](#)" beside the card it described.

    The target is empty, so a researcher who clicks it reloads the page and then looks
    for a document that was never saved. The label is the only real part.
    """
    from studio.reports import flatten_dead_links
    assert flatten_dead_links('整理成了 [首批设计任务确认](#)，请确认') == '整理成了 首批设计任务确认，请确认'
    assert flatten_dead_links('见 [标题]() 下方') == '见 标题 下方'
    assert flatten_dead_links('占位 [表达构建图](#section-3)') == '占位 表达构建图'
    kept = ['[PL-5 trial](source:s_588e62aae0ea)',
            '[报告](document:artifact_d2f4ee1cfb574a4fb07c)',
            '[图](figure:research_6c3096124a444c689d8f)',
            '[序列](#sequence/thread_' + 'a' * 20 + '/file_' + 'b' * 20 + ')',
            '[导出](/api/studio/threads/x/documents/y/export)',
            '[站](https://example.org/x)']
    for link in kept:
        assert flatten_dead_links('前 ' + link + ' 后') == '前 ' + link + ' 后', link


def test_a_citation_labelled_with_a_number_is_given_its_paper_name():
    """A live answer named its first two citations and left the rest as "[3]" and "[4]".

    The reader it was written for does not do biology: a bracketed number tells them
    nothing about which paper supports the sentence, and the numbering is not stable
    across turns either. The title is in the retrieved source, so it is used.
    """
    from studio.reports import name_bare_citations
    sources = {'s_89437454d79a': {'title': 'Topical antimicrobial agents for diabetic foot ulcers'},
               's_774d96aea7b0': {'title': ''}}
    named = name_bare_citations('Cochrane 指出证据确定性低 [[3]](source:s_89437454d79a)。', sources)
    assert named == 'Cochrane 指出证据确定性低 [Topical antimicrobial agents for diabetic foot ulcers](source:s_89437454d79a)。'
    assert name_bare_citations('见 [4](source:s_774d96aea7b0)', sources) == '见 [4](source:s_774d96aea7b0)', \
        'with no saved title there is nothing better to show'
    kept = '综述 [DFI review](source:s_89437454d79a)'
    assert name_bare_citations(kept, sources) == kept, 'a label the model actually wrote is left alone'
