"""Read-only inventory of saved amide batches whose evaluation needs review.

Usage: python tools/audit_terminal_chemistry.py /path/to/studio.sqlite
No sequences, credentials, or document bodies are exported; nothing is rewritten.
"""
import argparse
import json
import sqlite3
from pathlib import Path


def audit(database):
    with sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True) as db:
        rows = list(db.execute('SELECT id,thread_id,kind,payload FROM research_items WHERE kind IN (\'generation\',\'evaluation\')'))
    manifests = {}
    for ident, thread, kind, raw in rows:
        payload = json.loads(raw)
        if kind == 'generation':
            manifest = payload.get('generation_manifest', payload)
            aid = manifest.get('attachment_id')
            if aid:
                manifests[(thread, aid)] = manifest
    flagged = []
    for ident, thread, kind, raw in rows:
        if kind != 'evaluation':
            continue
        payload = json.loads(raw)
        aid = payload.get('attachment_id')
        manifest = manifests.get((thread, aid), {})
        amide = ((manifest.get('design_constraints') or {}).get('constraints') or {}).get('c_terminal_amide')
        if not amide:
            continue
        suspect = [r.get('candidate_id') for r in payload.get('summary', [])
                   if r.get('c_terminus') != 'c_terminal_amide']
        if suspect:
            flagged.append({'evaluation_id': ident, 'thread_id': thread, 'attachment_id': aid,
                            'candidate_ids': suspect,
                            'action': 'Check explicit row chemistry; re-evaluate the original attachment as a new record. Preserve the historical evaluation.'})
    return {'mode': 'read_only', 'evaluations_needing_review': len(flagged), 'records': flagged}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database')
    print(json.dumps(audit(parser.parse_args().database), indent=2))
