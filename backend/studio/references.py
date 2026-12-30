"""Public sequence discovery and bounded import; no user-supplied download URLs."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import requests
from runtime.studio_store import uid
from studio.files import parse_file, MAX_BYTES
from amp.constructs.sequence_review import read_genbank_record

RESOURCES = Path(__file__).resolve().parents[1] / 'resources' / 'sequence_examples'
_network_lock = threading.Lock()
_last_request = 0.0


def catalog():
    return json.loads((RESOURCES / 'macrolab-catalog.json').read_text())


def _lic_compatibility():
    return json.loads((RESOURCES / 'lic_backbone_compatibility.json').read_text())


def bundled_records():
    """Catalog records whose original GenBank ships with the server.

    These are the backbones design_expression_insert documents as supported
    offline. Two of the three were already on disk but only '1S' was read from
    there, so importing them still depended on downloading the publisher's whole
    archive -- and failed wherever that download is unavailable. Each file is
    matched to its catalog record by checksum, never by filename, so a stale or
    swapped file falls through to the normal download path instead of being
    imported as a record it is not.
    """
    records = {row['sha256']: row for row in catalog()['records']}
    found = {}
    for path in sorted(RESOURCES.glob('*.gb')):
        row = records.get(hashlib.sha256(path.read_bytes()).hexdigest())
        if row:
            found[row['name']] = path
    return found


def _get(url, *, params=None, maximum=MAX_BYTES):
    global _last_request
    if os.getenv('AMPILOT_REFERENCE_ONLINE', '1').lower() in {'0', 'false', 'no'}:
        raise ValueError('Online reference retrieval is disabled on this server. Bundled references remain available.')
    # Only fixed publisher URLs are passed by this module; redirects never
    # turn an approved public host into a request to a private service.
    with _network_lock:
        time.sleep(max(0, .4 - (time.monotonic() - _last_request)))
        _last_request = time.monotonic()
        try:
            with requests.get(url, params=params, timeout=(8, 25), stream=True, allow_redirects=False,
                              headers={'User-Agent': 'AMPilot-reference-reader/1.0'}) as response:
                if response.status_code in {401, 403}:
                    raise ValueError('This source requires access approval. Use another public source; do not repeat researcher confirmation.')
                if response.is_redirect:
                    raise ValueError('The reference source moved. Its new URL must be reviewed before download.')
                response.raise_for_status()
                data = bytearray()
                for chunk in response.iter_content(65536):
                    data.extend(chunk)
                    if len(data) > maximum:
                        raise ValueError('Reference download exceeds the supported size.')
                return bytes(data)
        except requests.RequestException as exc:
            raise ValueError('Public reference service is unavailable; cached and bundled records remain available.') from exc


def _ncbi(tool, **params):
    params.update(db='nuccore', tool='AMPilot')
    if os.getenv('NCBI_EMAIL'):
        params['email'] = os.environ['NCBI_EMAIL']
    return _get('https://eutils.ncbi.nlm.nih.gov/entrez/eutils/' + tool + '.fcgi', params=params)


def search_references(query='', provider='catalog', limit=8):
    limit = max(1, min(limit, 12))
    if provider == 'ncbi':
        from runtime.safety_policy import evaluate_text_for_external_tool
        decision = evaluate_text_for_external_tool(query)
        if not decision.allowed:
            raise ValueError('Use public vector names or accession identifiers for reference search; no private sequences or experimental instructions.')
        if not query.strip() or len(query) > 180 or re.search(r'(?:[ACGTUacgtu]\s*){25,}|https?://|[\r\n>]', query):
            raise ValueError('Use a short public vector name for NCBI search.')
        result = json.loads(_ncbi('esearch', term=f'({query}) AND (plasmid[Title] OR vector[Title])', retmode='json', retmax=limit))
        ids = result.get('esearchresult', {}).get('idlist', [])
        rows = []
        if ids:
            summary = json.loads(_ncbi('esummary', id=','.join(ids), retmode='json')).get('result', {})
            for ident in ids:
                row = summary.get(ident, {})
                accession = row.get('accessionversion')
                if accession and re.fullmatch(r'[A-Z][A-Z0-9_]*[0-9]+\.[0-9]+', accession):
                    rows.append({'id': 'ncbi:' + accession, 'name': accession, 'description': row.get('title', ''),
                                 'length_bp': row.get('slen'), 'source_url': 'https://www.ncbi.nlm.nih.gov/nuccore/' + accession,
                                 'status': 'Search metadata; identity checked on import, completeness requires review'})
        return {'provider': 'NCBI Nucleotide', 'records': rows, 'total': result.get('esearchresult', {}).get('count', '0'),
                'next_action': 'Import a relevant record to check its actual sequence. A search hit does not establish suitability.'}
    data = catalog()
    compatible_names = set(_lic_compatibility()['compatible_v1'])
    offline = bundled_records()
    terms = [t for t in re.findall(r'[a-z0-9]+', query.lower()) if t not in {'vector','plasmid','backbone','amp','the','for','with','find','reference','expression','cloning'}]
    ranked = []
    for row in data['records']:
        text = ' '.join([row['name'], row['description'], *row['aliases']]).lower()
        score = sum(t in text for t in terms)
        if not terms or score:
            ranked.append((score + (20 if query.lower().strip() in [row['name'].lower(), row['id'].lower()] else 0), row))
    ranked.sort(key=lambda pair: -pair[0])
    rows = [{**row, 'source_url': data['source_url'], 'source_name': data['source_name'],
             'status': 'Author reference; not an AMP construct or experimental validation',
             'available_offline': row['name'] in offline,
             'compatible_with_design_expression_insert': row['name'] in compatible_names} for _, row in ranked[:limit]]
    if not query or 'puc19' in query.lower():
        rows.insert(0, {'id': 'ncbi:M77789.2', 'name': 'pUC19', 'length_bp': 2686, 'available_offline': True,
                       'source_url': 'https://www.ncbi.nlm.nih.gov/nuccore/M77789.2', 'status': 'Cloning reference; not an AMP expression recommendation',
                       'compatible_with_design_expression_insert': False})
    return {'provider': data['source_name'], 'records': rows[:limit], 'catalog_size': len(data['records']),
            'lic_v1_compatible_catalog_count': len(compatible_names),
            'offline_backbones': sorted(offline),
            'offline_note': 'These ship with the server and import without any network access. Other catalog records are fetched from the publisher archive on first use.',
            'next_action': 'Use import_sequence_reference with the returned id. If no suitable record is found, search provider=ncbi. No-hit does not mean no vector exists. compatible_with_design_expression_insert marks a backbone checked to carry a real Lic_v1_For/Lic_v1_rev junction and an in-frame His6 tag anchor; design_expression_insert still independently re-verifies this on the actual imported file before designing anything.'}


def import_reference(store, thread_id, reference_id, task_id=None):
    snapshot = store.snapshot(thread_id)
    for attachment in snapshot['attachments']:
        provenance = attachment['payload'].get('reference_source', {})
        if provenance.get('reference_id') == reference_id:
            original = store.attachment(thread_id, attachment['id'])
            if Path(original['path']).is_file() and hashlib.sha256(Path(original['path']).read_bytes()).hexdigest() == original['payload']['sha256']:
                return _result(store, thread_id, attachment['id'], provenance, True)
    provenance = {'reference_id': reference_id, 'retrieved_at': datetime.now(timezone.utc).isoformat(),
                  'evidence_type': 'PUBLIC_REFERENCE_SEQUENCE', 'scope': 'Reference record only; not adopted for expression and no AMP inserted.'}
    if reference_id.startswith('macrolab:'):
        data = catalog()
        row = next((r for r in data['records'] if r['id'] == reference_id), None)
        if not row:
            raise ValueError('Unknown catalog id. Search sequence references first.')
        local = bundled_records().get(row['name'])
        if local:
            blob = local.read_bytes()
        else:
            cache = store.path.parent / 'public-reference-cache'
            cache.mkdir(parents=True, exist_ok=True)
            archive = cache / ('macrolab-' + data['archive_sha256'] + '.zip')
            packed = archive.read_bytes() if archive.exists() else _get(data['download_url'], maximum=8 * 1024 * 1024)
            if hashlib.sha256(packed).hexdigest() != data['archive_sha256']:
                raise ValueError('Publisher archive changed. Review its new version before import; do not use stale catalog coordinates.')
            with zipfile.ZipFile(io.BytesIO(packed)) as z:
                entry = z.getinfo(row['archive_member'])
                if entry.file_size > MAX_BYTES:
                    raise ValueError('Reference entry is too large.')
                blob = z.read(entry)
            if not archive.exists():
                archive.write_bytes(packed)
        if hashlib.sha256(blob).hexdigest() != row['sha256']:
            raise ValueError('Reference checksum does not match the reviewed catalog.')
        name = row['name'] + '.MacroLab.reference.gb'
        provenance.update({k: data[k] for k in ('source_name', 'source_url', 'download_url', 'license')})
        provenance['annotation_notes'] = row.get('annotation_notes', [])
        provenance.update(record_date=row['record_date'], archive_member=row['archive_member'], catalog_checked_at=data['catalog_checked_at'])
    elif re.fullmatch(r'ncbi:[A-Z][A-Z0-9_]*[0-9]+\.[0-9]+', reference_id):
        accession = reference_id[5:]
        if accession == 'M77789.2':
            blob = (RESOURCES / 'puc19.M77789.2.gb').read_bytes()
            expected = json.loads((RESOURCES / 'puc19.M77789.2.json').read_text())['sha256']
            if hashlib.sha256(blob).hexdigest() != expected:
                raise ValueError('Bundled NCBI reference checksum mismatch.')
        else:
            blob = _ncbi('efetch', id=accession, rettype='gbwithparts', retmode='text')
        name = accession + '.reference.gb'
        provenance.update(source_name='NCBI Nucleotide', source_url='https://www.ncbi.nlm.nih.gov/nuccore/' + accession,
                          license='NCBI disclaimer and submitter rights: https://www.ncbi.nlm.nih.gov/About/disclaimer.html')
    else:
        raise ValueError('Use a catalog reference id or a versioned ncbi:accession. Arbitrary URLs are not accepted.')
    record = read_genbank_record(blob.decode('utf-8-sig'), {}, '', name)
    if reference_id.startswith('ncbi:') and record['record_id'] != reference_id[5:]:
        raise ValueError('Downloaded accession does not match the requested version.')
    if record['length_bp'] > 200000:
        raise ValueError('This sequence exceeds the 200,000 bp reference-view limit.')
    payload = parse_file(name, blob)
    provenance['file_sha256'] = hashlib.sha256(blob).hexdigest()
    payload['reference_source'] = provenance
    ident = uid('file')
    directory = store.path.parent / 'studio-files' / thread_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (ident + '.gb')
    path.write_bytes(blob)
    try:
        store.add_attachment(thread_id, name, str(path), payload, ident, task_id)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return _result(store, thread_id, ident, provenance, False)


def _result(store, thread_id, attachment_id, provenance, reused):
    from studio.sequence_view import sequence_view
    packet = sequence_view(store, thread_id, attachment_id)
    return {'attachment_id': attachment_id, 'record': packet['record'], 'source': provenance,
            'annotation_notes': provenance.get('annotation_notes', []),
            'annotation_scope': 'Only record.features are file annotations. Catalog names/descriptions are not verified features or coordinates. No AMP insertion is established.',
            'reused_existing_file': reused, 'interactive_view_url': f'/#sequence/{thread_id}/{attachment_id}',
            'next_action': 'Open this link now. Include this attachment id in assemble_research_report.sequence_attachment_ids. No expression concept or researcher decision is needed to view a reference.'}
