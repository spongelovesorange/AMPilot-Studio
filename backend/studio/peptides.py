"""Verified local peptide delivery. Raw strings never enter model tool replies."""
from collections import Counter
import csv
import hashlib
import io
from pathlib import Path
import random

from runtime.project_paths import workspace_root
from runtime.studio_store import uid
from studio.candidates import sequence_rows
from studio.files import parse_file


def peptide_packet(store, thread_id, attachment_id, candidate_ids=None):
    attachment = store.attachment(thread_id, attachment_id)
    raw = Path(attachment['path']).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != attachment['payload'].get('sha256'):
        raise ValueError('Candidate file checksum mismatch. Restore or re-import the original file before using its sequences.')
    payload = parse_file(attachment['name'], raw)
    entries = sequence_rows(payload)
    requested = set(candidate_ids or [])
    if requested - {name for name, _ in entries}:
        raise ValueError('Candidate ID not found in this file. Use the saved candidate IDs.')
    original = {row.get('candidate_id'): row for row in payload.get('rows', [])}
    rows = []
    for name, sequence in entries:
        if requested and name not in requested:
            continue
        if not sequence or set(sequence) - set('ACDEFGHIKLMNPQRSTVWY'):
            raise ValueError('This viewer requires canonical amino acid letters; modified chemistry needs separate review.')
        sha = hashlib.sha256(sequence.encode()).hexdigest()
        source = original.get(name, {})
        if source.get('sequence_sha256') and sha != source['sequence_sha256']:
            raise ValueError('Candidate sequence checksum mismatch: ' + name)
        rows.append({'candidate_id': name, 'sequence': sequence, 'length': len(sequence),
                     'sequence_sha256': sha, 'evidence_type': source.get('evidence_type', 'not_established'),
                     'parent_candidate_id': source.get('parent_candidate_id'),
                     'control_status': source.get('control_status')})
    return {'attachment_id': attachment_id, 'name': attachment['name'], 'file_sha256': digest,
            'rows': rows, 'download_url': f'/api/studio/threads/{thread_id}/files/{attachment_id}/download',
            'provenance': attachment['payload'].get('control_provenance')}


def annotated_packet(store, thread_id, attachment_id, candidate_ids=None):
    """The researcher's own sequences beside the endpoints saved for them.

    The workspace shows a peptide table when candidates are recommended; an ID and
    a length are not enough to decide anything, and a second lookup per candidate
    is not worth a round trip. Endpoints come from the most recent evaluation of
    this exact file, so a table never mixes batches.
    """
    from studio.screening import screening_profile
    packet = peptide_packet(store, thread_id, attachment_id, candidate_ids)
    profile, evaluation_id = None, None
    for item in reversed(store.snapshot(thread_id).get('research_items', [])):
        if item['kind'] != 'evaluation':
            continue
        payload = store.item(thread_id, item['id'])['payload']
        if payload.get('attachment_id') != attachment_id:
            continue
        saved = payload.get('screening')
        profile = saved if isinstance(saved, dict) and saved.get('schema') == 'studio_screening_v1' else screening_profile(payload)
        evaluation_id = item['id']
        break
    endpoints = {row['candidate_id']: row for row in (profile or {}).get('rows', [])}
    keep = ('length', 'net_charge', 'predicted_mic_um', 'predicted_hc50_um', 'selectivity_index', 'liabilities')
    # The evaluation computes roughly sixty descriptors per candidate. Carrying the
    # labelled axes here lets the conversation table open a full profile without a
    # second request, so a candidate is never judged on its predicted MIC alone.
    axes = {}
    if evaluation_id:
        from studio.descriptors import batch_profiles
        evaluation = store.item(thread_id, evaluation_id)['payload']
        axes = {entry['candidate_id']: entry['axes']
                for entry in batch_profiles(evaluation, [row['candidate_id'] for row in packet['rows']])}
    rows = [{**row, **{key: value for key, value in endpoints.get(row['candidate_id'], {}).items() if key in keep},
             'axes': axes.get(row['candidate_id'], [])}
            for row in packet['rows']]
    return {**packet, 'rows': rows, 'evaluation_id': evaluation_id,
            'selectivity_distribution': (profile or {}).get('selectivity_distribution'),
            'endpoint_model_quality': (profile or {}).get('model_quality'),
            'endpoint_note': (profile or {}).get('interpretation')}


def sequence_receipt(store, thread_id, attachment_id, candidate_ids=None):
    packet = peptide_packet(store, thread_id, attachment_id, candidate_ids)
    return {**packet, 'rows': [{k: v for k, v in row.items() if k != 'sequence'} for row in packet['rows']],
            'visibility': 'Verified complete sequences are available to the authenticated researcher in the candidate panel and original download. Raw sequences are withheld from external model context, not from the researcher.',
            'delivery_instruction': 'Link download_url in your answer. For original batches, the researcher can also open the saved generation/evaluation card to view and copy sequences. Do not print a redaction placeholder as a peptide or claim you read the raw letters.'}


def create_scrambled_control(store, thread_id, task_id, attachment_id, candidate_id, seed=0):
    if not task_id or not store.active(task_id):
        raise ValueError('A running research task is required to save a proposed control.')
    packet = peptide_packet(store, thread_id, attachment_id, [candidate_id])
    parent = packet['rows'][0]; sequence = parent['sequence']
    if len(set(sequence)) < 2:
        raise ValueError('A homopolymer cannot produce a distinct composition-matched scramble.')
    rng = random.Random(seed)
    for _ in range(100):
        letters = list(sequence); rng.shuffle(letters); scrambled = ''.join(letters)
        if scrambled != sequence:
            break
    else:
        raise ValueError('No distinct scramble was produced. Choose a different seed.')
    assert Counter(scrambled) == Counter(sequence)
    control_hash = hashlib.sha256(scrambled.encode()).hexdigest()
    control_id = 'CTRL-' + control_hash[:12]
    provenance = {'method': 'python_random_shuffle_v1', 'seed': seed, 'parent_attachment_id': attachment_id,
                  'parent_candidate_id': candidate_id, 'parent_sequence_sha256': parent['sequence_sha256'],
                  'composition_matches': True, 'sequence_differs': True,
                  'status': 'proposed_sequence_order_control_unvalidated',
                  'limitation': 'Not a known inactive peptide or assay blank. Scrambling may retain or increase activity/hemolysis. Confirm activity and match molecular form before interpreting the comparison.'}
    # Repeated model calls reuse the same verified result rather than creating duplicate files.
    for saved in store.snapshot(thread_id).get('attachments', []):
        existing = store.attachment(thread_id, saved['id'])
        if existing['payload'].get('control_provenance') == provenance:
            return sequence_receipt(store, thread_id, saved['id'])
    buffer = io.StringIO(); writer = csv.writer(buffer)
    writer.writerow(['candidate_id', 'sequence', 'sequence_sha256', 'parent_candidate_id', 'evidence_type', 'control_status'])
    writer.writerow([control_id, scrambled, control_hash, candidate_id, 'computational_proposal_unvalidated', provenance['status']])
    raw = buffer.getvalue().encode(); ident = uid('file'); name = control_id + '.csv'
    payload = {**parse_file(name, raw), 'control_provenance': provenance}
    directory = workspace_root() / 'studio-files' / thread_id; directory.mkdir(parents=True, exist_ok=True)
    path = directory / (ident + '.csv'); path.write_bytes(raw)
    try:
        store.add_attachment(thread_id, name, str(path), payload, ident, task_id=task_id)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return sequence_receipt(store, thread_id, ident)


def comparison_basis(candidate):
    """Keep numeric endpoints beside their limitations; never compute a safety rank."""
    return {'endpoint_evidence': [{k: p.get(k) for k in ('model_name', 'version', 'prediction_type', 'value', 'metrics',
        'confidence_interval', 'target_conditioned', 'validation_status', 'supports_efficacy_or_safety_ranking')}
        for p in candidate.get('predictions', [])],
        'saved_neighbor_count': len(candidate.get('neighbors', [])),
        'selection_rule': 'State exact values/units, constraint or proposed comparison goal, and what would reverse each inclusion/deferral. An exploratory risk score is not a probability or measured hemolysis percentage. No validated cutoff or ranking may be invented.',
        'history_rule': 'Read neighbors before citing historical measurements; report organism, assay, chemistry and similarity. No returned neighbors means no supporting neighbor evidence in this saved search, not absence from all literature.'}
