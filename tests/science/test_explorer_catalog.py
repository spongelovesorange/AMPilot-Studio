"""Import/search/export fidelity for inert catalog fixtures, not bioactivity tests."""
import base64
import copy
import csv
import gzip
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import pytest
from amp.datahub.explorer_catalog import ExplorerCatalog

spec=importlib.util.spec_from_file_location('catalog_importer',Path(__file__).resolve().parents[2]/'tools/import_explorer_catalog.py')
importer=importlib.util.module_from_spec(spec);spec.loader.exec_module(importer)


def dataset():
    measurements=[{'org':'Test organism','strain':'test strain','uM':2.5,'uM_hi':5,'raw':'1–2','unit':'µg/mL','cen':'','conv':True,'src':'Primary A'},
                  {'org':'Test organism','strain':'other assay','uM':8,'uM_hi':None,'raw':'8','unit':'µM','cen':'>','conv':False,'src':'Primary B'}]
    detail={'pi':7.1,'hyd':.2,'arom':0,'mic':measurements,'hem':[{'kind':'pct','label':'10% hemolysis','pct':10,'uM':3,'raw':'3','unit':'µM','cen':'<'}],'na':False,'mwp':True,
            'refs':[{'tier':0,'db':'DBAASP','id':'x','label':'Primary A','url':'https://example.org/a'}],
            'notes':[{'Modifications':'terminal modification'}],'names':['Inert fixture'],'species':['Synthetic'],'raw':['yes','MIC original','HC original','source original','=untrusted()']}
    return {'meta':{'total':2,'mic_records':2,'organisms':1,'tags':['DBAASP'],'tag_counts':[1]},'organisms':['Test organism'],
        'index':[[1,'ACD',3,1,300,0,-.2,2,2.5,'Test organism',1,None,None,'Inert fixture',1,0,0],[2,'EFGH',4,2,450,1,.1,0,None,'',0,None,None,'Second fixture',0,1,1]],
        'detail':[detail,{**copy.deepcopy(detail),'mic':[],'hem':[],'names':['Second fixture'],'notes':[],'refs':[],'mwp':False,'raw':['unclear','','','','']}]}


def source(tmp_path,data):
    path=tmp_path/'incoming.html'
    path.write_text('<script>throw Error("must never execute");</script><script id="payload" type="application/octet-stream">'+base64.b64encode(gzip.compress(json.dumps(data).encode())).decode()+'</script>')
    return path


@pytest.fixture
def catalog(tmp_path):
    d=dataset();path=tmp_path/'catalog.sqlite';manifest=importer.build(source(tmp_path,d),path)
    return ExplorerCatalog(path),d,manifest


def test_roundtrip_every_raw_field_and_measurement(catalog):
    service,d,manifest=catalog
    with sqlite3.connect(service.path) as c:
        rows=c.execute('select row_json,detail_json from peptides order by id').fetchall()
    assert [json.loads(r[0]) for r in rows]==d['index']
    assert [json.loads(r[1]) for r in rows]==d['detail']
    record=service.get_record('AMPILOT-00001',include_sequence=True)
    assert record['catalog_detail']==d['detail'][0]
    assert record['bioactivity'][0]['upper_value']==5 and record['bioactivity'][0]['converted']
    assert record['bioactivity'][1]['censor']=='>'
    assert record['toxicity'][0]['percent']==10 and record['catalog']['hc50'] is None
    assert record['modifications']==['terminal modification']
    assert record['sequence_properties']['complete_molecular_form'] is False
    assert service.status()['source_snapshot']['payload_sha256']==manifest['payload_sha256']


def test_filters_boundaries_null_sorting_and_search_escape(catalog):
    service,_,_=catalog
    assert service.search()['total']==2
    assert service.search(q='^ACD$',length_min=3,length_max=3)['total']==1
    assert service.search(q='^CD$')['total']==0
    assert service.search(q="%' OR 1=1 --")['total']==0
    assert service.search(source='DBAASP',organism='TEST ORGANISM',mic_max=3)['total']==1
    assert service.search(source='__comp__')['records'][0]['internal_id']=='AMPILOT-00002'
    assert service.search(evidence_filter='hc50')['total']==0
    assert service.search(sort_by='mic',page_size=1,page=2)['records'][0]['internal_id']=='AMPILOT-00002'
    with pytest.raises(ValueError,match='Filters not provided'):service.search(has_structure=True)
    with pytest.raises(ValueError,match='Unsupported catalog sort'):service.search(sort_by='DROP TABLE')


def test_agent_boundary_and_csv_do_not_drop_measurement_semantics(catalog):
    service,_,_=catalog
    record=service.get_record('AMPILOT-00001')
    assert 'canonical_sequence' not in record and 'catalog_detail' not in record
    assert record['catalog']['sequence'] is None
    assert record['bioactivity'][0]['source_context']=='Primary A'
    rows=list(csv.DictReader(io.StringIO(service.export_csv(q='AMPILOT-00001').lstrip('\ufeff'))))
    assert len(rows)==2
    assert rows[0]['mic_uM_hi']=='5' and rows[0]['mic_raw']=='1–2' and rows[0]['converted']=='True'
    assert rows[1]['mic_censor']=='>' and rows[1]['strain']=='other assay'
    assert rows[0]['hc50_uM']==''
    assert service.sequence_search('ACD',mode='exact')['matches'][0]['internal_id']=='AMPILOT-00001'
    with pytest.raises(ValueError,match='immutable'):service.ingest_local()


def test_corrupt_and_missing_catalog_never_fallback_to_old_records(tmp_path,monkeypatch,catalog):
    service,_,_=catalog
    with sqlite3.connect(service.path) as c:c.execute("UPDATE peptides SET sequence='BAD' WHERE id=1")
    with pytest.raises(ValueError,match='checksum'):ExplorerCatalog(service.path)
    from amp.datahub.search_service import get_amp_database_service
    root=tmp_path/'new_root';(root/'explorer').mkdir(parents=True)
    monkeypatch.setattr('runtime.project_paths.amp_database_root',lambda:root)
    get_amp_database_service.cache_clear()
    try:
        with pytest.raises(FileNotFoundError,match='not a fallback'):get_amp_database_service()
    finally:get_amp_database_service.cache_clear()


@pytest.mark.parametrize('fault',['duplicate','count','nonfinite','length'])
def test_invalid_import_leaves_no_active_partial_catalog(tmp_path,fault):
    d=dataset()
    if fault=='duplicate':d['index'][1][1]=d['index'][0][1]
    if fault=='count':d['meta']['mic_records']=3
    if fault=='nonfinite':d['index'][0][4]=float('nan')
    if fault=='length':d['index'][0][2]=100
    path=tmp_path/'catalog.sqlite'
    with pytest.raises(ValueError):importer.build(source(tmp_path,d),path)
    assert not path.exists()


def test_saved_sources_are_namespaced_to_dataset_snapshot(catalog):
    service,_,manifest=catalog
    from studio.tools import _source
    record=service.get_record('AMPILOT-00001')
    first=_source(record,'amp')
    assert first['record']['dataset_snapshot']['payload_sha256']==manifest['payload_sha256']
    second=_source({**record,'evidence_id':record['evidence_id'].replace(manifest['payload_sha256'][:16],'different-snapshot')},'amp')
    assert first['id']!=second['id']


def test_maintenance_cannot_recreate_retired_legacy_index(tmp_path,catalog,monkeypatch):
    service,_,_=catalog
    root=tmp_path/'root';(root/'explorer').mkdir(parents=True)
    monkeypatch.setattr('runtime.project_paths.amp_database_root',lambda:root)
    monkeypatch.setattr('amp.datahub.search_service.get_amp_database_service',lambda:service)
    import amp.ingestion.data_preparation as maintenance
    def forbidden():raise AssertionError('Retired repository must not be opened')
    monkeypatch.setattr(maintenance,'AMPDataRepository',forbidden)
    status=maintenance.prepare_amp_database()
    assert status['record_count']==2 and status['run']['status']=='verified_imported_snapshot'
    with pytest.raises(ValueError,match='cannot overwrite'):maintenance.prepare_amp_database(rebuild=True)
