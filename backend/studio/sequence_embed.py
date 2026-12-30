"""Portable interactive reference maps from verified file coordinates only."""
from __future__ import annotations

import hashlib
import math
from html import escape

STYLE = '''
.sequence-embed{font:14px/1.6 system-ui,sans-serif;background:#faf8ff;color:#292735;border:1px solid #ded6ed;border-radius:18px;padding:20px;margin:24px 0;break-inside:avoid}
.sequence-embed h3{margin:0;font-size:20px}.sequence-embed p{margin:8px 0;overflow-wrap:anywhere}.sequence-embed .map-layout{display:grid;grid-template-columns:minmax(0,1fr) minmax(180px,.8fr);gap:16px}
.sequence-embed .map-window{overflow:auto;max-height:570px;border-radius:12px;background:white}.sequence-embed svg{display:block;width:100%;min-width:260px;height:auto}
.sequence-embed [data-feature]{cursor:pointer;transition:opacity .15s}.sequence-embed .map-selected:not(.map-direction){stroke:#282036;stroke-width:17;filter:drop-shadow(0 0 3px #8876b4)}
.sequence-embed .feature-list{max-height:360px;overflow:auto;display:flex;flex-direction:column;gap:5px}.sequence-embed button{font:inherit;text-align:left;border:1px solid #ded6ed;border-radius:9px;background:white;color:inherit;padding:8px 10px;cursor:pointer}
.sequence-embed .map-direction.map-selected{stroke:#282036;stroke-width:1.5;filter:drop-shadow(0 0 2px #8876b4)}
.sequence-embed button[aria-pressed=true]{background:#e8def8;border-color:#766196}.sequence-embed button:focus-visible{outline:3px solid #7761a3;outline-offset:2px}
.sequence-embed .map-controls{display:flex;gap:8px;margin:8px 0}.sequence-embed .map-detail{border-top:1px solid #ded6ed;margin-top:12px;padding-top:12px;min-height:85px;white-space:pre-line}.sequence-embed small{color:#655b71}.sequence-embed .map-fingerprint{font:10px/1.5 monospace;overflow-wrap:anywhere}
@media(max-width:700px){.sequence-embed .map-layout{grid-template-columns:1fr}.sequence-embed .feature-list{max-height:200px}}
@media print{.sequence-embed .feature-list{max-height:none;overflow:visible}.sequence-embed .map-controls{display:none}.sequence-embed .map-window{max-height:none;overflow:visible}.sequence-embed svg{width:100%!important}.sequence-embed{break-inside:auto}}
'''

SCRIPT = '''
document.querySelectorAll('.sequence-embed').forEach(root=>{
 const svg=root.querySelector('svg'),detail=root.querySelector('.map-detail');let zoom=1;
 function select(id){const button=Array.from(root.querySelectorAll('button[data-feature]')).find(b=>b.dataset.feature===id);if(!button)return;
 root.querySelectorAll('[data-feature]').forEach(el=>{const on=el.dataset.feature===id;el.classList.toggle('map-selected',on);if(el.tagName==='BUTTON')el.setAttribute('aria-pressed',String(on));});detail.textContent=button.dataset.detail;}
 root.addEventListener('click',e=>{const el=e.target.closest('[data-feature]');if(el)select(el.dataset.feature);const action=e.target.closest('[data-zoom]');if(action){zoom=action.dataset.zoom==='reset'?1:Math.max(1,Math.min(3,zoom+Number(action.dataset.zoom)));svg.style.width=(zoom*100)+'%';}});
 if(window.parent!==window){const resize=()=>window.parent.postMessage({type:'ampilot.sequence-height',height:Math.ceil(root.getBoundingClientRect().height+48)},'*');new ResizeObserver(resize).observe(root);resize();}
});
'''


def packet_for_target(store, thread_id, target_id, version=None):
    from studio.sequence_view import sequence_view
    from studio.construct_sequences import sequence_checks
    if target_id.startswith('file_'):
        packet = sequence_view(store, thread_id, target_id)
        design = packet.get('designed_construct')
        if design:
            packet['map_role'] = 'AMPilot-designed candidate construct · computational sequence checks only; unbuilt and experimentally unverified'
            review = sequence_checks(packet['record'], [design['candidate_id']], 'candidate_construct')
            review['scope'] = 'Parent identity rechecked against the original candidate file; associations recomputed from this GenBank record.'
            scar = design['n_terminal_fusion_scar_after_cleavage']
            review['scope'] += (f' The proposed released product carries an N-terminal {scar} scar; it is not the unmodified parent.'
                                if scar else ' The proposed release has no extra N-terminal residues; actual recovery remains unverified.')
            packet['sequence_review'] = review
            return packet
        packet['map_role'] = ('Reference DNA · candidate insertion not established' if packet.get('reference_source')
                              else 'Supplied DNA record · inspect coding features; biological function unverified')
        packet['sequence_review'] = sequence_checks(packet['record'], [], 'backbone_reference' if packet.get('reference_source') else 'unconfirmed')
        return packet
    item = store.item(thread_id, target_id, version=version)
    if item['kind'] != 'construct':
        raise ValueError('This material is not a construct map.')
    payload = item['payload']
    record = payload.get('sequence_record')
    if not record:
        return None  # Existing concept illustration stays in the document.
    packet = sequence_view(store, thread_id, record['attachment_id'], target_id, item['version'])
    role = (payload.get('sequence_link') or {}).get('role') or ('backbone_reference' if packet.get('reference_source') else 'unconfirmed')
    packet['map_role'] = ('Backbone reference · AMP insertion not established' if role == 'backbone_reference'
                          else 'Supplied DNA record · inspect candidate associations; biological function unverified')
    identities = payload.get('candidate_identities') or []
    packet['candidate_identities'] = identities
    packet['sequence_review'] = sequence_checks(packet['record'], [c['candidate_id'] for c in identities], role)
    return packet


def map_fragment(packet):
    record = packet['record']; length = record['length_bp']; annotations = packet['annotations']
    # Allocate overlapping spans to separate concentric tracks.
    tracks = []; lanes = []
    for a in annotations:
        lane = next((i for i, spans in enumerate(tracks) if all(a['end'] <= x or a['start'] >= y for x, y in spans)), len(tracks))
        if lane == len(tracks): tracks.append([])
        tracks[lane].append((a['start'], a['end'])); lanes.append(lane)
    circular = record['topology'] == 'circular' and len(tracks) <= 10
    height = 520 if circular else max(160, 80 + len(tracks) * 32)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 520 {height}" role="img" aria-label="Sequence annotation map">']
    def point(position, radius):
        angle = position / length * 2 * math.pi - math.pi / 2
        return 260 + radius * math.cos(angle), 260 + radius * math.sin(angle)
    if circular:
        out.append('<circle cx="260" cy="260" r="234" fill="none" stroke="#e5deee"/>')
        for i in range(8):
            position = int(length * i / 8); x,y=point(position,247)
            out.append(f'<text x="{x:.2f}" y="{y:.2f}" text-anchor="middle" font-size="10" fill="#655b71">{position+1}</text>')
        out.append(f'<text x="260" y="253" text-anchor="middle" font-size="18">{escape(record["record_id"][:20])}</text><text x="260" y="278" text-anchor="middle" font-size="13">{length:,} bp · circular</text>')
    for a,lane in zip(annotations,lanes):
        attrs=f'data-feature="{escape(a["feature_id"],quote=True)}" fill="none" stroke="{escape(a["color"],quote=True)}" stroke-width="13"'
        title=escape(a['name']) + f' · {a["start"]+1}–{a["end"]}'
        if circular:
            radius=219-lane*16; start,end=a['start'],a['end']
            # Two arcs also represent a full-length feature correctly.
            middle=(start+end)/2; p=[point(n,radius) for n in (start,middle,end)]
            path=f'M {p[0][0]:.3f} {p[0][1]:.3f} A {radius} {radius} 0 0 1 {p[1][0]:.3f} {p[1][1]:.3f} A {radius} {radius} 0 0 1 {p[2][0]:.3f} {p[2][1]:.3f}'
            out.append(f'<path {attrs} d="{path}"><title>{title}</title></path>')
            if a['direction'] in (-1, 1):
                position = end if a['direction'] == 1 else start
                x,y = point(position,radius)
                rotation = position / length * 360 + (0 if a['direction'] == 1 else 180)
                out.append(f'<path class="map-direction" data-feature="{escape(a["feature_id"],quote=True)}" d="M-10,-6 L0,0 L-10,6 Z" fill="{escape(a["color"],quote=True)}" transform="translate({x:.3f},{y:.3f}) rotate({rotation:.3f})"><title>{title}</title></path>')
        else:
            x=25+470*a['start']/length; end=25+470*a['end']/length; y=40+lane*32
            out.append(f'<path {attrs} d="M {x:.3f} {y} L {end:.3f} {y}"><title>{title}</title></path>')
            if a['direction'] in (-1, 1):
                tip = end if a['direction'] == 1 else x
                out.append(f'<path class="map-direction" data-feature="{escape(a["feature_id"],quote=True)}" d="M-10,-6 L0,0 L-10,6 Z" fill="{escape(a["color"],quote=True)}" transform="translate({tip:.3f},{y}) rotate({0 if a["direction"] == 1 else 180})"><title>{title}</title></path>')
    out.append('</svg>')
    buttons=[]
    for f in record['features']:
        spans='; '.join((f"between bases {s['start_bp']}^{1 if s['start_bp']==length and record['topology']=='circular' else s['start_bp']+1}" if s['coordinate_status']=='between_base' else f"{s['start_bp']+1}–{s['end_bp']} ({'+' if s['strand']==1 else '−' if s['strand']==-1 else '?'})" + (' · uncertain' if s['coordinate_status']!='exact' else '')) + (' · external '+s['external_reference'] if s['external_reference'] else '') for s in f['segments'])
        detail=f"{f['label']}\n{f['type']} · {spans}\nSource: {record['filename']}"
        buttons.append(f'<button type="button" data-feature="{escape(f["id"],quote=True)}" data-detail="{escape(detail,quote=True)}" aria-pressed="false">{escape(f["label"])}<br><small>{escape(spans)}</small></button>')
    omission=f" {len(packet['omitted_segments'])} non-interval, uncertain or external segments are listed but not drawn." if packet['omitted_segments'] else ''
    from studio.links import public_source_url
    source = packet.get('reference_source') or {}
    url = public_source_url(source.get('source_url', ''))
    notes_html = ''.join('<p><small>'+escape(note)+'</small></p>' for note in source.get('annotation_notes', []))
    source_html = '<p>Source: <a href="'+escape(url,quote=True)+'" target="_blank" rel="noopener noreferrer">'+escape(source.get('source_name', 'Original record'))+'</a></p>' if url else ''
    review = packet.get('sequence_review')
    if review is None:
        from studio.construct_sequences import sequence_checks
        review = sequence_checks(record, list(record.get('candidate_associations', {})), 'backbone_reference' if source else 'unconfirmed')
    checks_html = '<div class="map-review"><h4>Sequence review · '+escape(review['status'].replace('_',' '))+'</h4><p>'+escape(review['scope'])+'</p>'
    for check in review['candidate_checks']:
        checks_html += '<p><strong>'+escape(check['candidate_id'])+'</strong> · '+escape(check['message'])+' Matches: '+str(check['match_count'])+'.</p>'
    if not review['candidate_checks']:
        checks_html += '<p>No candidate association has been established for this file.</p>'
    for item in packet.get('candidate_identities', []):
        checks_html += '<p class="map-fingerprint">'+escape(item['candidate_id'])+' peptide SHA-256: '+escape(item.get('peptide_sha256') or 'unavailable')+'</p>'
    checks_html += '<ul>'+''.join('<li>'+escape(issue)+'</li>' for issue in review['annotation_issues'])+'</ul>'
    checks_html += '<p><strong>Still to verify:</strong> '+escape('; '.join(review['remaining_checks']))+'.</p></div>'
    return (f'<section class="sequence-embed"><h3>{escape(record["record_id"])} · Interactive sequence map</h3>'
            f'<p>{escape(packet.get("map_role","Supplied DNA; biological function unverified"))}</p>' + source_html + notes_html + checks_html +
            '<div class="map-controls"><button type="button" data-zoom="0.5" aria-label="Zoom in">+</button><button type="button" data-zoom="-0.5" aria-label="Zoom out">−</button><button type="button" data-zoom="reset">Reset view</button></div>'
            '<div class="map-layout"><div class="map-window">'+''.join(out)+'</div><div><div class="feature-list">'+''.join(buttons)+'</div><div class="map-detail" aria-live="polite">Select an annotation to inspect its coordinates and strand.</div></div></div>'
            f'<p><small>Coordinates are 1-based and inclusive in the details. Only exact local spans are drawn.{escape(omission)}'+ (' Crowded or non-circular records use linear coordinate tracks.' if not circular else '')+'</small></p>'
            f'<div class="map-fingerprint">DNA SHA-256: {escape(packet["sequence_sha256"])}<br>File SHA-256: {escape(packet["file_sha256"])}</div></section>')


def standalone_map(packet):
    # The same policy in the document as well as the response header. A browser
    # applies a CSP `sandbox` directive by blocking the frame navigation outright
    # (ERR_BLOCKED_BY_CLIENT), which is why every map embedded in a report rendered
    # as an empty white box while the identical URL opened fine on its own. The
    # report frame now injects this document through srcdoc rather than navigating
    # to it, and srcdoc carries no response headers -- so default-src and the script
    # hash travel with the document. Sandboxing for that case comes from the
    # iframe's own sandbox attribute; a meta CSP cannot set it and does not try.
    policy = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-" + script_hash() + "'")
    return ('<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="' + policy + '">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>AMPilot sequence map</title><style>body{margin:0;background:#fff}'+STYLE+'</style>'
            +map_fragment(packet)+'<script>'+SCRIPT+'</script></html>')


def script_hash():
    import base64
    return base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
