"""Export explicitly curated QA conversations; never export a guest workspace.

Reads allowlisted saved snapshots, citation metadata and actual UI-downloaded
reports. Reproduces original messages and choices; no synthetic conversation.
"""
import argparse
import base64
import csv
import html
import json
import re
import shutil
import zipfile
from pathlib import Path

CASES = [
    dict(id='milk-spoilage', slug='milk-spoilage', thread='thread_d34b763c348f462fb90b', zip='milk-spoilage.zip', title='Chilled milk · spoilage control', subtitle='Sixteen candidates, a three-peptide panel, chemical synthesis and a fourteen-day refrigerated plan', status='Completed design discussion · laboratory validation pending', titles=['Open the spoilage question', 'Set the food and the storage', 'Approve the exploratory brief', 'Ask to see the batch first', 'Choose the forward panel', 'Choose formulation and production route', 'Confirm the instruments and take the handoff']),
    dict(id='coating-wash', slug='coating-wash', thread='thread_630f4e7ffd004b97ace7', zip='coating-wash.zip', title='Dry-food coating · wash durability', subtitle='Chemical synthesis, retained coating and a hand-washing validation plan', status='Completed design discussion · laboratory validation pending', titles=['Define the coating request', 'Choose bacterial contamination', 'Replace the exploratory batch', 'Specify the dry food', 'Choose the comparison pair', 'Keep the peptide on the surface', 'Save the hand-washing handoff']),
    dict(id='coating-routes', slug='coating-routes', thread='thread_ceedeffc63d248428a46', zip='coating-routes.zip', title='Dry-food coating · route comparison', subtitle='Chemical synthesis and three surface-retained formulation concepts', status='Completed design discussion · laboratory validation pending', titles=['Define the coating request', 'Keep a broad target', 'Choose two short peptides', 'Review coating concepts', 'Save the three-route comparison']),
    dict(id='magainin-sumo', slug='releasef68-sol-recombinant', thread='thread_56406607fa974073a6b8', zip='f68-sol-recombinant.zip', title='Magainin 2 · SUMO plan', subtitle='Fusion-tag comparison and a reference plasmid map', status='Completed reference-based production planning', titles=['Compare recombinant strategies', 'Choose His6–SUMO', 'Set the analytical scope']),
    dict(id='nisin-lysozyme', slug='frozen-sol-literature', thread='thread_d9c8a5daa9ad44aca609', zip='frozen-sol-literature.zip', title='Nisin vs lysozyme', subtitle='A literature comparison that adapts to a change of use', status='Completed literature feasibility comparison', titles=['Compare the literature', 'Change the food and update the report']),
]
FIELDS = ('candidate_id', 'length', 'formal_charge', 'charge', 'hydrophobic_fraction', 'mass_da', 'hydrophobic_moment_alpha_proxy')


MONTHS = ('January', 'February', 'March', 'April', 'May', 'June',
          'July', 'August', 'September', 'October', 'November', 'December')


def recorded_on(messages):
    """The day the conversation actually happened, read off its first message.

    This was a hard-coded string, and the first example exported after it was written
    carried a date six weeks wrong onto a published page.
    """
    stamp = messages[0]['created']
    year, month, day = (int(part) for part in stamp[:10].split('-'))
    return f'{day} {MONTHS[month - 1]} {year}'


def export(case, evidence, sources, destination, store=None):
    s = json.loads((evidence / case['slug'] / 'latest.json').read_text())
    for key, order in [('tasks','created'), ('messages','seq'), ('events','seq'), ('attachments','created'), ('research_items','created')]:
        s[key].sort(key=lambda row: row.get(order, ''))
    assert s['threads'][0]['id'] == case['thread']
    assert s['tasks'][-1]['status'] == 'completed'
    assert all(t['status'] in ('waiting', 'completed') and not t.get('error') for t in s['tasks'])
    out = destination / case['id']; out.mkdir(parents=True, exist_ok=True)
    base = f"/public/examples/{case['id']}/"
    messages = [{k: m[k] for k in ('id', 'seq', 'task_id', 'role', 'text', 'created')}
                for m in s['messages'] if m['role'] in ('user', 'assistant') and m['text'].strip()]
    turns = []
    for m in messages:
        if m['role'] == 'user':
            turns.append(dict(id=f'turn-{len(turns)+1}', title=case['titles'][len(turns)], created=m['created'], messages=[], questions=[], activity=[], outputs=[]))
        turns[-1]['messages'].append(m)
    assert len(turns) == len(case['titles'])
    owner = {}
    for i, turn in enumerate(turns):
        until = turns[i+1]['created'] if i+1 < len(turns) else '9999'
        for t in s['tasks']:
            if turn['created'] <= t['created'] < until: owner[t['id']] = turn
        for m in turn['messages']:
            if m['task_id']: owner[m['task_id']] = turn
        turn['model'] = ', '.join(sorted({t.get('answered_by') or t['model'] for t in s['tasks'] if owner.get(t['id']) is turn}))
    for q in s['questions']:
        p = q['payload']; owner[q['task_id']]['questions'].append({
            **{k: q[k] for k in ('id', 'title', 'status', 'response', 'created')},
            'why': p.get('why', ''), 'recommendation': p.get('recommendation', ''),
            'options': [{k: o.get(k, '') for k in ('label', 'description')} for o in p.get('options', [])],
            'brief': {k: v for k, v in (p.get('design_brief') or {}).items() if k in ('batch_size', 'length_range', 'generator_constraints', 'post_generation_checks', 'deliverables')}})
    documents = {a['id']: {**{k: a[k] for k in ('id', 'title', 'content', 'version')}, 'html_url': base+'report.html'} for a in s['artifacts']}
    for e in s['events']:
        turn = owner.get(e['task_id']); d = e['data']
        if not turn: continue
        if e['kind'] in ('tool.started', 'tool.completed', 'tool.failed', 'agent.commentary'):
            row = dict(id=f"event-{e['seq']}", kind=e['kind'], created=e['created'])
            if e['kind'] == 'agent.commentary': row['text'] = d.get('text', '')
            else: row.update(name=d.get('name', ''), summary=d.get('summary', '') if e['kind']=='tool.completed' else '')
            turn['activity'].append(row)
        if e['kind'] == 'artifact.updated' and d.get('id') in documents:
            doc = documents[d['id']]
            output = next((o for o in turn['outputs'] if o.get('document_id') == doc['id']), None)
            if output: output['saved_version'] = d['version']
            else: turn['outputs'].append(dict(kind='document', title=doc['title'], document_id=doc['id'], saved_version=d['version'], current_version=doc['version']))
    files = {}; candidates = []; evaluation = []; sequences = {}; sequence_materials = []; candidate_sets = {}; evaluations = {}; figures = {}
    for a in s['attachments']:
        path = Path(a['path'])
        # Every GenBank keeps its own name. This used to call all of them
        # 'reference-backbone.gb', which was true while a run imported one reference and
        # designed nothing; a run that designs an insert PER CANDIDATE silently overwrote
        # three files into one and published the last one three times.
        name = (Path(a['name']).name if len(s['attachments']) > 1 else 'candidates.csv') if path.suffix == '.csv' else Path(a['name']).name
        assert path.suffix in ('.csv', '.gb') and case['thread'] in path.parts
        assert re.fullmatch(r'[\w.-]+', name), name
        shutil.copyfile(path, out/name); files[a['id']] = base+name
        if path.suffix == '.csv':
            rows = [{k: r[k] for k in ('candidate_id', 'sequence')} for r in csv.DictReader(path.open())]
            candidate_sets[a['id']] = rows; candidates.extend(rows)
        else: sequences[a['id']] = base + Path(name).stem + '.html'
    with zipfile.ZipFile(evidence/case['zip']) as z:
        report = z.read('research-plan.html').decode(); markdown = z.read('research-plan.md').decode()
        for name in z.namelist():
            if re.fullmatch(r'figures/research_[a-f0-9]{20}\.svg', name):
                (out/'figures').mkdir(exist_ok=True); (out/name).write_bytes(z.read(name))
    for item in s['research_items']:
        p=item['payload']; turn=owner.get(item['task_id'], turns[-1])
        if item['kind'] in ('generation', 'evaluation', 'formulation'):
            turn['outputs'].append(dict(kind=item['kind'], id=item['id'], title=item['title'], file_id=p.get('attachment_id'), href=base+'report.html'))
        if item['kind']=='evaluation':
            evaluation=[{k:r.get(k) for k in FIELDS} for r in p['summary']]
            evaluations[item['id']] = evaluation
        if item['kind']=='figure':
            figure='figures/'+item['id']+'.svg'
            if not (out/figure).exists():
                (out/'figures').mkdir(exist_ok=True); (out/figure).write_text(p['svg'])
            figures[item['id']] = dict(src=base+figure, alt=p.get('alt',item['title']), caption=item['title']+' · computational design')
            turn['outputs'].append(dict(kind='figure', id=item['id'], title=item['title'], href=base+'report.html', figure=figures[item['id']]))
    if sequences:
        # One page per saved sequence, rendered by the SAME code the workspace serves at
        # /sequence-embeds/<id>, so a published map is the interactive map -- zoom, the
        # annotation list, the coordinates and the SHA-256 fingerprints -- and not a picture
        # of one. The previous version scraped a single SVG out of the report HTML and
        # asserted there was exactly one, which held only while a run imported one reference
        # backbone and designed nothing.
        from studio.sequence_embed import packet_for_target, standalone_map
        assert store is not None, 'pass --runtime: this run saved sequences and they need the store to render'
        for ident, href in sequences.items():
            packet = packet_for_target(store, case['thread'], ident)
            assert packet is not None, 'no DNA coordinates to publish for ' + ident
            page = Path(href).name
            (out/page).write_text(standalone_map(packet))
            design = packet.get('designed_construct')
            record = packet['record']['record_id']
            title = ((design['candidate_id'] + ' + ' + case.get('backbone', 'backbone') + ' · designed construct')
                     if design else record + ' · reference backbone, no designed insert')
            sequence_materials.append(dict(title=title, href=base+page))
            turns[-1]['outputs'].append(dict(kind='plasmid', title=title, href=base+page,
                                             document_id=None, file_id=ident))
    source_rows = {r['id']:r for r in sources[case['thread']]}
    # Make exported documents self-contained; only known public copies replace workspace links.
    def link(match):
        url=html.unescape(match.group(2)); replacement=None
        for ident, target in {**files, **sequences, **{k:base+'report.html' for k in documents}}.items():
            if ident in url: replacement=target;break
        if not replacement:
            sid=re.search(r's_[a-f0-9]{12}', url)
            if sid: replacement=(source_rows.get(sid[0]) or {}).get('url')
        if not replacement and (re.search(r'(?:/api/|#(?:thread|document|source|sequence|research)/)',url) or url.startswith(('document:','source:','research:','figure:'))): replacement='#'
        return match.group(1)+html.escape((replacement or url).removeprefix(base), quote=True)+match.group(3)
    report=re.sub(r'(href=["\'])(.*?)(["\'])',link,report)
    (out/'report.html').write_text(report);(out/'report.md').write_text(markdown)
    if not (out/'candidates.csv').exists() and candidates:
        with (out/'candidates.csv').open('w') as handle:
            writer=csv.DictWriter(handle,fieldnames=['candidate_id','sequence']);writer.writeheader();writer.writerows(candidates)
    materials=[*sequence_materials, dict(title='Final report',href=base+'report.html')]
    data=dict(schema='ampilot.public-conversation.v1', title=case['title'], subtitle=case['subtitle'], completion_label=case['status'], date=recorded_on(messages), status='completed', turns=turns, documents=documents, sources=source_rows, candidates=candidates, evaluation=evaluation, files=files, sequences=sequences, materials=materials, materials_url=base+'design-materials.zip', notice='Original user messages, agent replies and choices from a completed AMPilot test conversation. Tool activity is retained, including self-corrections. Documents open at their latest saved version; earlier messages remain unchanged. Figures come from the saved report. This is computational research and planning, not laboratory validation.')
    data.update(candidate_sets=candidate_sets, evaluations=evaluations, figures=figures)
    encoded=json.dumps(data,ensure_ascii=False,indent=2)
    assert not re.search(r'/Users/|api_key|Bearer |session_cookie|engine\.context|engine\.request',encoded,re.I)
    assert not re.search(r'[\u3400-\u9fff]', ' '.join(m['text'] for m in messages))
    (out/'conversation.json').write_text(encoded)
    with zipfile.ZipFile(out/'design-materials.zip','w',zipfile.ZIP_DEFLATED) as z:
        for path in sorted(out.rglob('*')):
            if path.is_file() and path.suffix!='.zip': z.write(path,path.relative_to(out))
    print(f"{case['id']}: {len(turns)} steps, {len(messages)} original messages, {len(candidates)} candidates")

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--evidence',type=Path,required=True);p.add_argument('--output',type=Path,default=Path('frontend/public/examples'));p.add_argument('--case',action='append',choices=[c['id'] for c in CASES]);p.add_argument('--runtime',type=Path,help='studio.sqlite holding the thread, needed to publish sequence maps');args=p.parse_args()
    sources=json.loads((args.evidence/'public-sources.json').read_text())
    store=None
    if args.runtime:
        from runtime.studio_store import StudioStore
        store=StudioStore(args.runtime)
    for case in CASES:
        if not args.case or case['id'] in args.case: export(case,args.evidence,sources,args.output,store)
