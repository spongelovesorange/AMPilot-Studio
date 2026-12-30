"""A file-linked report map must retain a designed construct's parent identity."""
import pytest

from runtime.studio_store import StudioStore
from studio.files import parse_file
from studio.references import import_reference
from studio.expression_design import design_expression_insert
from studio.sequence_embed import packet_for_target, map_fragment
from studio.reports import report_html


@pytest.fixture
def designed(tmp_path, monkeypatch):
    monkeypatch.setattr('studio.expression_design.workspace_root', lambda: tmp_path)
    store = StudioStore(tmp_path / 'studio.sqlite')
    thread = store.create_thread()['id']
    task, _ = store.submit(thread, 'Review a proposed recombinant construct.', 'map-identity', [])
    store.start(task['id'])
    raw = b'candidate_id,sequence\nAMP-test-001,ACDEFGHIKLMN\n'
    parent = tmp_path / 'parents.csv'
    parent.write_bytes(raw)
    store.add_attachment(thread, parent.name, str(parent), parse_file(parent.name, raw), 'file_parent')
    backbone = import_reference(store, thread, 'macrolab:1S', task['id'])
    result = design_expression_insert(store, thread, task['id'], 'file_parent',
                                      'AMP-test-001', backbone['attachment_id'])
    return store, thread, result, parent


def test_designed_file_map_rechecks_parent_and_labels_the_scar(designed):
    store, thread, result, _ = designed
    packet = packet_for_target(store, thread, result['attachment_id'])
    assert packet['record']['candidate_associations']['AMP-test-001']
    assert packet['sequence_review']['candidate_checks'][0]['candidate_id'] == 'AMP-test-001'
    rendered = map_fragment(packet)
    assert 'AMPilot-designed candidate construct' in rendered
    assert 'N-terminal SN scar' in rendered
    assert 'matches a translated coding fragment' in rendered
    assert 'No candidate association has been established' not in rendered
    assert packet['build_ready'] is False


def test_designed_map_refuses_a_changed_parent_file(designed):
    store, thread, result, parent = designed
    parent.write_bytes(parent.read_bytes().replace(b'ACDEFGHIKLMN', b'ACDEFGHIKLMA'))
    with pytest.raises(ValueError, match='checksum'):
        packet_for_target(store, thread, result['attachment_id'])


def test_export_keeps_designed_identity_without_a_construct_item(designed):
    store, thread, result, _ = designed
    doc = store.save_artifact(thread, 'Construct report', '[View map](' + result['interactive_view_url'] + ')')
    rendered = report_html(store, thread, doc['id'])
    assert 'AMPilot-designed candidate construct' in rendered
    assert 'AMP-test-001' in rendered and 'N-terminal SN scar' in rendered
    assert 'File role is unconfirmed' not in rendered
