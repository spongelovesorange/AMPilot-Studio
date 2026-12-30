import base64
import re
import xml.etree.ElementTree as ET

import pytest

from runtime.studio_store import StudioStore
from studio.report_flowcharts import render_flowchart, report_flowcharts
from studio.reports import assemble_report, report_html


SOURCE = """flowchart LR
A[Candidate-linked DNA and release boundary: not yet designed] --> B[His6-SUMO-peptide fusion concept]
B --> C[E. coli expression: measure soluble fusion]
C --> D[Purify fusion and assess cleavage]
D --> E[Separate mature peptide from tag and protease]
E --> F[Measure recovery, identity and activity]
"""


def test_live_route_is_rendered_with_all_labels_and_edges():
    root = ET.fromstring(render_flowchart(SOURCE))
    text = ' '.join(root.itertext())
    for label in re.findall(r'\[([^\]]+)\]', SOURCE):
        assert label in text
    assert 'not experimentally validated' in text
    ns = {'s': 'http://www.w3.org/2000/svg'}
    assert len(root.findall('s:path', ns)) == 5
    assert not root.findall('.//s:script', ns)


@pytest.mark.parametrize('source', [
    'flowchart LR\nA[One] --> B[Two]\nA --> C[Three]',
    'flowchart LR\nA[One] --> B[Two]\nB --> A',
    'flowchart LR\nA[One] --> B[Two]\nclick A "https://example.com"',
    'flowchart LR\nA[One] --> B[Two]\nstyle A fill:red',
    'flowchart LR\nA[One] --> Missing',
])
def test_unsupported_or_incomplete_diagrams_are_not_published_as_images(source):
    with pytest.raises(ValueError):
        render_flowchart(source)


def test_labels_are_escaped_without_executable_markup():
    svg = render_flowchart('flowchart LR\nA[<script>bad()</script>] --> B[Safe & visible]')
    root = ET.fromstring(svg)
    assert '<script>' not in svg
    assert '<script>bad()</script>' in ''.join(root.itertext())
    assert 'Safe & visible' in ''.join(root.itertext())


def test_unclosed_fence_cannot_silently_become_a_code_block():
    with pytest.raises(ValueError, match='Close every'):
        report_flowcharts('```mermaid\n' + SOURCE)


def test_assembler_saves_real_figures_and_offline_html_embeds_them(tmp_path):
    store = StudioStore(tmp_path / 'flow.sqlite')
    tid = store.create_thread()['id']
    task, _ = store.submit(tid, 'Save an illustrated route comparison.', 'initial', [])
    store.start(task['id'])
    sections = [{'heading': 'Proposed route', 'content': '```mermaid\n' + SOURCE + '```'}]
    assemble_report(store, tid, task['id'], 'Route comparison', sections, validate_only=True)
    assert not store.snapshot(tid)['research_items']
    result = assemble_report(store, tid, task['id'], 'Route comparison', sections)
    assert len(result['figures']) == 1
    doc = store.snapshot(tid)['artifacts'][0]
    assert '```mermaid' not in doc['content']
    assert 'figure:' + result['figures'][0] in doc['content']
    exported = report_html(store, tid, result['artifact_id'])
    assert '```mermaid' not in exported
    encoded = re.search(r'data:image/svg\+xml;base64,([^\"]+)', exported).group(1)
    assert 'Measure recovery' in base64.b64decode(encoded).decode()
