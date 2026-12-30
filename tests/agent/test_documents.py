import base64
import io
import pytest
import zipfile
from html.parser import HTMLParser
from runtime.studio_store import StudioStore
from studio.exports import markdown_bundle
from studio.links import public_source_url
from studio.reports import report_html


class ExportElements(HTMLParser):
    def __init__(self, output):
        super().__init__()
        self.elements = []
        self.feed(output)

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))


def test_nested_emphasis_preserves_scientific_name_and_bold_context(tmp_path):
    store = StudioStore(tmp_path / 'render.sqlite')
    thread = store.create_thread()['id']
    content = '# Review\n\n***Bacillus subtilis* PY79**\n\n**_Bacillus subtilis_ PY79**\n'
    doc = store.save_artifact(thread, 'Review', content)

    output = report_html(store, thread, doc['id'])

    assert output.count('<strong><em>Bacillus subtilis</em> PY79</strong>') == 2
    assert '***Bacillus subtilis*' not in output
    assert store.snapshot(thread)['artifacts'][0]['content'] == content


def test_commonmark_export_keeps_tables_strikethrough_and_source_links(tmp_path):
    store = StudioStore(tmp_path / 'render.sqlite')
    thread = store.create_thread()['id']
    store.save_sources(thread, [{
        'id': 's_abcdef123456', 'title': 'Study',
        'url': 'https://example.org/study(1)?a=1&b=2',
    }])
    content = '''# Review

| Context | Status |
| --- | --- |
| ***Bacillus subtilis* PY79** | ~~confirmed~~ proposed |

[Study](source:s_abcdef123456)
'''
    doc = store.save_artifact(thread, 'Review', content)

    output = report_html(store, thread, doc['id'])

    assert '<table>' in output and '<th>Context</th>' in output
    assert '<td><strong><em>Bacillus subtilis</em> PY79</strong></td>' in output
    assert '<s>confirmed</s> proposed' in output
    assert ('a', {'href': 'https://example.org/study(1)?a=1&b=2'}) in ExportElements(output).elements
    assert 'source:s_' not in output


def test_commonmark_export_escapes_html_and_only_embeds_owned_figures(tmp_path):
    store = StudioStore(tmp_path / 'render.sqlite')
    thread = store.create_thread()['id']
    task, _ = store.submit(thread, 'Review figures', 'render-test', [])
    store.start(task['id'])
    svg = '<svg xmlns="http://www.w3.org/2000/svg"><text>Owned figure</text></svg>'
    figure = store.save_item(thread, task['id'], 'figure', 'Owned figure', 'Test', {'svg': svg})
    other = store.create_thread()['id']
    other_task, _ = store.submit(other, 'Private figure', 'other-render-test', [])
    store.start(other_task['id'])
    foreign = store.save_item(other, other_task['id'], 'figure', 'Foreign figure', 'Test', {'svg': '<svg/>'})
    content = f'''# Review

![Owned](figure:{figure['id']})

![Foreign](figure:{foreign['id']})

![Remote](https://example.invalid/beacon)

![Raw SVG](data:image/svg+xml;base64,PHN2Zy8+)

![Raw PNG](data:image/png;base64,YWJj)

[Script](javascript:alert%281%29) [Data](data:text/html;base64,YWJj)

<script>alert(1)</script>

<img src="https://example.invalid/raw" onerror="alert(1)">

<iframe src="https://example.invalid/frame"></iframe>
'''
    doc = store.save_artifact(thread, 'Review', content)

    output = report_html(store, thread, doc['id'])
    elements = ExportElements(output).elements
    images = [attrs.get('src') for tag, attrs in elements if tag == 'img' and attrs.get('src')]
    owned_url = 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode()).decode()

    assert owned_url in images
    assert all(src == owned_url or src.startswith('data:image/png;base64,') for src in images)
    assert 'data:image/png;base64,YWJj' not in images
    assert '[Figure unavailable]' in output
    assert '&lt;script&gt;' in output
    assert not any(tag in {'script', 'iframe'} for tag, _ in elements)
    assert not any(name.startswith('on') for _, attrs in elements for name in attrs)
    assert not any(attrs.get('href', '').startswith(('javascript:', 'data:')) for _, attrs in elements)


def test_bundle_html_uses_commonmark_without_rewriting_editable_markdown(tmp_path):
    store = StudioStore(tmp_path / 'render.sqlite')
    thread = store.create_thread()['id']
    content = '# Review\n\n***Bacillus subtilis* PY79**\n'
    doc = store.save_artifact(thread, 'Review', content)

    with zipfile.ZipFile(io.BytesIO(markdown_bundle(store, thread, doc['id']))) as bundle:
        assert '<strong><em>Bacillus subtilis</em> PY79</strong>' in bundle.read('research-plan.html').decode()
        exported = bundle.read('research-plan.md').decode()
        assert exported.split('\n\n## Document review record')[0] == content
        assert 'Draft · not yet reviewed' in exported
        assert store.snapshot(thread)['artifacts'][0]['content'] == content
    assert store.snapshot(thread)['artifacts'][0]['content'] == content


def test_bundle_preserves_figures_and_portable_citations(tmp_path):
    store=StudioStore(tmp_path/'bundle.sqlite')
    thread=store.create_thread()['id']
    task,_=store.submit(thread,'Prepare review','bundle-test',[])
    store.start(task['id'])
    svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 40"><text x="5" y="20">Saved figure</text></svg>'
    figure=store.save_item(thread,task['id'],'figure','Existing figure','Saved data',{'svg':svg})
    source={'id':'s_abcdef123456','title':'Primary source','url':'https://example.org/study(1)','coverage':'abstract','limitation':'Abstract reviewed.'}
    store.save_sources(thread,[source],task['id'])
    content='# Research review\n\n![Existing figure](figure:'+figure['id']+')\n\n[Primary source](source:s_abcdef123456)\n'
    doc=store.save_artifact(thread,'Research review',content)
    with zipfile.ZipFile(io.BytesIO(markdown_bundle(store,thread,doc['id']))) as bundle:
        markdown=bundle.read('research-plan.md').decode()
        asset='figures/'+figure['id']+'.svg'
        assert asset in markdown
        assert bundle.read(asset).decode()==svg
        assert '[Primary source](<https://example.org/study(1)>)' in markdown
        assert 'figure:research_' not in markdown and 'source:s_' not in markdown
        html=bundle.read('research-plan.html').decode()
        assert 'data:image/svg+xml;base64,' in html
        assert 'README.txt' in bundle.namelist()
        assert all(not name.startswith('/') and '..' not in name.split('/') for name in bundle.namelist())
    assert store.snapshot(thread)['artifacts'][0]['content']==content


def test_bundle_does_not_resolve_another_threads_document_or_figure(tmp_path):
    store=StudioStore(tmp_path/'bundle.sqlite')
    first=store.create_thread()['id']; second=store.create_thread()['id']
    doc=store.save_artifact(first,'Local notes','Text')
    with pytest.raises(KeyError):
        markdown_bundle(store,second,doc['id'])
    missing=store.save_artifact(second,'Missing illustration','![Figure](figure:research_abcdef123456abcdef12)')
    with zipfile.ZipFile(io.BytesIO(markdown_bundle(store,second,missing['id']))) as bundle:
        assert 'saved figure unavailable' in bundle.read('research-plan.md').decode()
        assert not any(name.startswith('figures/') for name in bundle.namelist())


def test_citations_distinguish_direct_urls_from_database_lookup_notes(tmp_path):
    from studio.reports import report_html
    annotated='https://aps.unmc.edu/database/peptide (POST ID: 02671)'
    assert public_source_url(annotated)==''
    assert public_source_url('https://example.org/study(1)')=='https://example.org/study(1)'
    assert public_source_url('https://')==''
    assert public_source_url('javascript:alert(1)')==''
    store=StudioStore(tmp_path/'links.sqlite')
    thread=store.create_thread()['id']
    store.save_sources(thread,[{'id':'s_abcdef123456','title':'Reference record','url':annotated}])
    doc=store.save_artifact(thread,'Reference notes','[Reference record](source:s_abcdef123456)')
    html=report_html(store,thread,doc['id'])
    assert 'Reference record [local source]' in html
    assert '[Reference record](' not in html
    assert store.snapshot(thread)['sources'][0]['url']==annotated


def test_sequence_links_in_export_use_the_serving_workspace_and_keep_the_source_document(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api import studio
    store=StudioStore(tmp_path/'sequence-links.sqlite')
    thread=store.create_thread()['id']
    route=f'/#sequence/{thread}/research_abcdef123456abcdef12'
    content=f'# Construct review\n\n[Open interactive sequence viewer]({route})'
    doc=store.save_artifact(thread,'Construct review',content)
    monkeypatch.setattr(studio,'get_store',lambda:store)
    app=FastAPI();app.include_router(studio.router)
    client=TestClient(app,base_url='http://127.0.0.1:9876')
    endpoint=f'/api/studio/threads/{thread}/documents/{doc["id"]}/export'
    html=client.get(endpoint).text
    assert f'href="http://127.0.0.1:9876{route}"' in html
    with zipfile.ZipFile(io.BytesIO(client.get(endpoint+'?format=bundle').content)) as bundle:
        assert f'(http://127.0.0.1:9876{route})' in bundle.read('research-plan.md').decode()
        assert f'href="http://127.0.0.1:9876{route}"' in bundle.read('research-plan.html').decode()
    assert store.snapshot(thread)['artifacts'][0]['content']==content
