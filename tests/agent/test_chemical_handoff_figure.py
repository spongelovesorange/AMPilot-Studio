"""A chemical report must export a real, self-contained route visual."""
import io
import zipfile
import xml.etree.ElementTree as ET
import pytest

from studio.tools import StudioTools
from studio.exports import markdown_bundle
from studio.reports import chemical_handoff_figure
from test_reference_peptide import workspace, payload, BATCH


def test_route_figure_labels_proposed_work_and_escapes_candidate_names():
    svg = chemical_handoff_figure(['AMP-001', '<script>'])
    ET.fromstring(svg)
    assert '<script>' not in svg
    assert 'no synthesis, safety or performance demonstrated' in svg


def test_chemical_handoff_includes_a_real_exported_svg(tmp_path):
    store, thread, task = workspace(tmp_path)
    store.finish(thread, task)
    submitted, _ = store.submit(thread, 'I choose chemical synthesis for AMP-68b710-005.', 'chemical-route', [])
    task = submitted['id']
    store.start(task)
    item = store.save_item(thread, task, 'evaluation', 'Evaluation', 'Comparison', payload())
    result = StudioTools(store, thread, task).call('assemble_research_report', {
        'title': 'Chemical synthesis handoff',
        'sections': [{'heading': 'Scope', 'content': 'A proposed research handoff; no material has been made.'}],
        'evaluation_id': item['id'],
        'candidate_dispositions': [{'candidate_id': BATCH[0]['candidate_id'], 'status': 'selected',
                                    'reason': 'Comparison reference.', 'basis': 'researcher_choice'}],
        'handoff': {'purpose': 'Research-only procurement review.', 'production_route': 'chemical_synthesis'},
    })
    with zipfile.ZipFile(io.BytesIO(markdown_bundle(store, thread, result['artifact_id']))) as archive:
        figures = [archive.read(name).decode() for name in archive.namelist() if name.endswith('.svg')]
    route = next(svg for svg in figures if 'Chemical synthesis · handoff' in svg)
    assert BATCH[0]['candidate_id'] in route
    assert 'not an experimental protocol' in route


def test_raw_svg_cannot_be_saved_as_a_rendered_report_figure(tmp_path):
    from studio.reports import assemble_report
    store, thread, task = workspace(tmp_path)
    with pytest.raises(ValueError, match='Raw SVG'):
        assemble_report(store, thread, task, 'Illustrated handoff',
                        [{'heading': 'Route', 'content': '<svg><text>Proposed</text></svg>'}])
    assert store.snapshot(thread)['artifacts'] == []
