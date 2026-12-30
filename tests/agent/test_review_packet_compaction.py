"""Review transport can share evidence, but must reconstruct every original fact."""
from copy import deepcopy
import json

from studio import claim_review


def expand(packet):
    restored = deepcopy(packet)
    shared = restored.pop('shared_prediction_fields', {})
    for evaluation in restored.get('evaluation_evidence') or []:
        for candidate in evaluation.get('predictions') or []:
            for row in candidate.get('predictions') or []:
                ref = row.pop('shared_prediction_fields_ref', None)
                if ref:
                    assert not (set(row) & set(shared[ref]))
                    row.update(deepcopy(shared[ref]))
    passages = restored.pop('shared_saved_source_passages', {})
    for source in restored.get('cited_sources') or []:
        if 'saved_same_document_passage_refs' in source:
            source['saved_same_document_passages'] = [
                deepcopy(passages[ref]) for ref in source.pop('saved_same_document_passage_refs')]
    return restored


def fixture():
    candidates = []
    for i in range(16):
        predictions = []
        for version in ('v1', 'v2'):
            predictions.append({
                'candidate_id': f'LAB-{i}', 'model_name': 'fixture-model', 'version': version,
                'value': i / 100, 'ic50_uM': 200 + i, 'out_of_domain': i == 15,
                'metrics': {'held_out': {'error': .37, 'scope': 'unvalidated reference ' * 30}},
                'interpretation': 'Not a measured endpoint. ' * 40,
                'validation_status': 'unvalidated', 'supports_efficacy_or_safety_ranking': False,
                'warning': 'Additional candidate-specific limitation.' if i == 15 else 'Research only.',
                'unknown_future_field': {'complete': ['preserve', version, {'value': 7}]},
                **({'optional_fact': None} if i else {}),
            })
        candidates.append({'candidate_id': f'LAB-{i}', 'predictions': predictions})
    text = 'Full excerpt with Unicode μM and conditions. ' * 300
    passages = [
        {'id': 's_same', 'excerpt': text, 'provenance': {'doc_id': 'paper-a', 'snapshot': 'v1'}},
        {'id': 's_same', 'excerpt': text, 'provenance': {'doc_id': 'paper-a', 'snapshot': 'v2'}},
        {'id': 's_other', 'excerpt': text, 'provenance': {'doc_id': 'paper-b', 'snapshot': 'v1'}},
    ]
    return {
        'save_tool': 'assemble_research_report', 'draft': 'Check the saved evidence.',
        'evaluation_evidence': [{'id': 'eval', 'predictions': candidates}, {'id': 'no-predictions'}],
        'cited_sources': [
            {'id': 's_cited_a', 'excerpt': 'A citation.', 'saved_same_document_passages': deepcopy(passages)},
            {'id': 's_cited_b', 'excerpt': 'Another citation.', 'saved_same_document_passages': deepcopy(passages)},
            {'id': 's_empty', 'saved_same_document_passages': []},
        ],
        'candidate_orderings': [{'complete': 'Other evidence stays untouched.'}],
    }


def test_packet_reconstructs_all_evidence_and_does_not_mutate_local_review_context():
    context = fixture()
    before = deepcopy(context)
    packet = claim_review.compact_review_packet(context)
    assert context == before
    assert expand(packet) == before
    assert claim_review.compact_review_packet(packet) == packet
    assert len(packet['shared_prediction_fields']) == 2, 'Model versions must remain separate.'
    assert len(packet['shared_saved_source_passages']) == 3, 'IDs and provenance must never collapse.'
    rows = packet['evaluation_evidence'][0]['predictions']
    assert rows[15]['predictions'][0]['out_of_domain'] is True
    assert rows[15]['predictions'][0]['warning'] != rows[0]['predictions'][0]['warning']
    assert rows[0]['predictions'][0]['ic50_uM'] == 200
    assert 'optional_fact' not in rows[0]['predictions'][0]
    assert rows[1]['predictions'][0]['optional_fact'] is None
    encode = lambda value: json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    assert len(encode(packet)) < len(encode(context)) * .65


def test_single_row_and_different_metadata_are_preserved_without_guessed_defaults():
    context = {'evaluation_evidence': [{'predictions': [{'predictions': [
        {'model_name': 'one', 'value': 1, 'warning': 'Long warning. ' * 30},
        {'model_name': 'two', 'value': 2, 'warning': 'Different warning. ' * 30},
    ]}]}]}
    assert claim_review.compact_review_packet(context) == context


def test_actual_provider_receives_compact_packet_while_checks_keep_full_context(monkeypatch):
    context = fixture()
    before = deepcopy(context)
    sent = []
    checked = []
    monkeypatch.setattr('studio.numeric_evidence.count_scale_findings', lambda ctx: [])
    def ordering_check(ctx):
        checked.append(ctx)
        return []
    monkeypatch.setattr('studio.candidate_comparisons.saved_ordering_findings', ordering_check)
    def complete(body, config):
        sent.append(body)
        return {'choices': [{'message': {'content': '{"findings":[]}'}, 'finish_reason': 'stop'}]}
    monkeypatch.setattr(claim_review, '_review_completion', complete)
    result = claim_review.review_claims(context, {
        'model': 'fixture-model', 'base_url': 'https://provider.invalid', 'api_key': 'fixture'})
    assert result['status'] == 'pass'
    assert checked == [before] and context == before
    text = sent[0]['messages'][1]['content'].split('\n', 1)[1]
    packet, _ = json.JSONDecoder().raw_decode(text)
    assert expand(packet) == before
    assert 'shared_prediction_fields_ref' in sent[0]['messages'][0]['content']
    assert 'saved_same_document_passage_refs' in sent[0]['messages'][0]['content']
