"""Portable copies of saved research documents and their original figures."""
from __future__ import annotations

import io
import re
import zipfile

from studio.reports import report_html
from studio.links import public_source_url, sequence_workspace_links, pin_document_sequence_links


def markdown_bundle(store, thread_id, artifact_id, snapshot=None, workspace_url=None):
    if snapshot is None:
        snapshot = store.snapshot(thread_id)
    document = next((d for d in snapshot['artifacts'] if d['id'] == artifact_id), None)
    if document is None:
        raise KeyError('Document not found in this research')
    sources = {s['id']: s for s in snapshot['sources']}
    assets = {}

    def figure(match):
        try:
            item = store.item(thread_id, match[2])
        except KeyError:
            return f'[{match[1]}: saved figure unavailable]'
        if item['kind'] != 'figure' or not item['payload'].get('svg'):
            return f'[{match[1]}: saved figure unavailable]'
        name = 'figures/' + match[2] + '.svg'
        assets[name] = item['payload']['svg']
        return f'![{match[1]}]({name})'

    def citation(match):
        url = public_source_url(sources.get(match[2], {}).get('url', ''))
        if url:
            # Angle-delimited destinations retain parentheses in a real URL.
            safe = url.replace('>', '%3E').replace('<', '%3C').replace('\n', '')
            return f'[{match[1]}](<{safe}>)'
        return f'{match[1]} [local source: {match[2]}]'

    from runtime.studio_document_review import review_markdown
    reading_content = pin_document_sequence_links(document['content'], thread_id, document.get('sequence_versions', {})) + review_markdown(document)
    content = re.sub(r'!\[([^\]]*)\]\(figure:(research_[a-f0-9]{20})\)', figure, reading_content)
    content = re.sub(r'\[([^\]]*)\]\(source:(s_[a-f0-9]{12})\)', citation, content)
    # A document link is a workspace navigation aid, not a portable file link.
    content = re.sub(r'\[([^\]]*)\]\(document:(artifact_[a-f0-9]{20})\)', r'\1 [related AMPilot document: \2]', content)
    content = sequence_workspace_links(content, thread_id, workspace_url)
    if document.get('stale'):
        content = '> Research decisions changed after this document was saved. Review before use.\n\n' + content
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr('research-plan.md', content)
        bundle.writestr('research-plan.html', report_html(store, thread_id, artifact_id, snapshot=snapshot, workspace_url=workspace_url))
        for name, svg in assets.items():
            bundle.writestr(name, svg)
        bundle.writestr('README.txt',
            'AMPilot research document\n\n'
            'Open research-plan.html for the illustrated reading and print view.\n'
            'Edit research-plan.md in a Markdown editor. Keep the figures folder beside it.\n'
            'SVG figures are original saved vectors. Scientific source links open public websites.\n'
            'Embedded sequence maps in the HTML work offline. Workspace links require the AMPilot server and your account.\n'
            'This export is a snapshot; edits here do not automatically update the AMPilot workspace.\n')
    return archive.getvalue()
