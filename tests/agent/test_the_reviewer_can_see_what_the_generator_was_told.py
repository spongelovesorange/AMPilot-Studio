"""A true sentence about the enforced constraints was refused as an invention.

review_context assembles what the pre-save reviewer may check a draft against. It
carried the evaluation, the formulation, the cited sources and the linked documents --
and not the generation manifest, so nothing in the packet said what the generator had
actually been constrained to. Every other fact in that packet is there for the same
reason, each added after the reviewer called a true statement invented: composition and
cleavage sites, the batch-level screen, the formulation exposure findings.

Measured on a live run: a draft saying Met and Asp were disallowed at generation was
refused as provenance_invention twice in one turn, while the saved manifest holds
counts {"D": [0, 0], "M": [0, 0]} and c_terminal_amide true. The evaluation records
three of the constraint checks, so three was all the reviewer could see, and it
reported the gap in its own records as an invention in the draft. A correction round
costs one of three, and that turn exhausted them and lost its report entirely.
"""
import json
import pytest
from runtime.studio_store import StudioStore
from studio.claim_review import review_context

MANIFEST = {
    "batch_id": "4a946b", "requested_count": 50, "returned_count": 50,
    "condition": "bacterial",
    "design_constraints": {
        "constraints": {"length": [12, 30], "net_charge": [4, 8], "c_terminal_amide": True,
                        "counts": {"D": [0, 0], "M": [0, 0], "W": [0, 2], "cysteine": [0, 0]},
                        "max_run": {"hydrophobic": 4}},
        "applied": "while decoding, by masking each position's categorical",
        "verified_by": "amp.tools.sequence_constraints.check",
    },
    "filter_summary": {"kept": 50},
}


@pytest.mark.parametrize('wrapped', [False, True])
def test_the_packet_carries_what_was_enforced_while_decoding(tmp_path, wrapped):
    store = StudioStore(tmp_path / 'isolated.sqlite')
    tid = store.create_thread()['id']
    store.submit(tid, '做一批鼻喷雾抗菌肽候选。', 'request', [])
    with store.connect() as db:
        db.execute("INSERT INTO research_items(id,thread_id,kind,title,summary,payload,version,created,updated)"
                   " VALUES(?,?,?,?,?,?,?,datetime('now'),datetime('now'))",
                   ('research_gen0000000001', tid, 'generation', '候选生成 · 4a946b', '',
                    json.dumps({'generation_manifest': MANIFEST} if wrapped else MANIFEST), 1))
    context = review_context(store, tid, 'assemble_research_report',
                             {'sections': [{'heading': '生成与筛选',
                                            'content': '生成时禁用了 Met 和 Asp。'}]})
    gen = context.get('generation_constraints')
    assert gen, 'the reviewer cannot check a sentence about constraints it was never shown'
    enforced = gen[0]['enforced_while_decoding']
    assert enforced['counts']['M'] == [0, 0] and enforced['counts']['D'] == [0, 0]
    assert enforced['c_terminal_amide'] is True
    assert gen[0]['how_enforced'] and gen[0]['verified_by']
    assert gen[0]['returned_count'] == 50
    assert gen[0]['filter_summary'] == {'kept': 50}


def test_a_thread_with_no_generation_carries_an_empty_list(tmp_path):
    # Absence must not look like a constraint set of its own.
    store = StudioStore(tmp_path / 'isolated.sqlite')
    tid = store.create_thread()['id']
    store.submit(tid, '只写一份综述。', 'request', [])
    context = review_context(store, tid, 'assemble_research_report',
                             {'sections': [{'heading': 'x', 'content': 'y'}]})
    assert context.get('generation_constraints') == []


def test_the_packet_tells_the_reviewer_how_to_read_it(tmp_path):
    # The evaluation logs only part of the constraint check, and its silence was being
    # read as evidence that a constraint did not exist.
    store = StudioStore(tmp_path / 'isolated.sqlite')
    tid = store.create_thread()['id']
    store.submit(tid, '做一批候选。', 'request', [])
    context = review_context(store, tid, 'assemble_research_report',
                             {'sections': [{'heading': 'x', 'content': 'y'}]})
    assert 'generation_constraints' in context
