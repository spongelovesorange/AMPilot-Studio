"""Immutable user-supplied AMP catalog shared by the explorer and research tools."""
from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path
import csv,hashlib,io,json,re,sqlite3
from .deduplication import identity_fraction,dedup_level
from .normalization import normalize_sequence

COLUMNS='id,accession,sequence,length,wet,mw,charge,gravy,nmic,min_mic,min_org,norg,hc50,ti,name,mask,generated,computational,row_json'

class ExplorerCatalog:
    def __init__(self,path):
        self.path=Path(path)
        receipt=json.loads(self.path.with_suffix('.manifest.json').read_text())
        if hashlib.sha256(self.path.read_bytes()).hexdigest()!=receipt.get('catalog_sha256'):
            raise ValueError('AMP catalog checksum mismatch; restore the verified snapshot.')
        with self.connect() as c:self.manifest=json.loads(c.execute("SELECT value FROM metadata WHERE key='manifest'").fetchone()[0])
        if self.manifest['schema']!='ampilot_explorer_v1':raise ValueError('Unsupported AMP catalog schema')
        if any(receipt.get(k)!=v for k,v in self.manifest.items()):raise ValueError('AMP catalog manifest mismatch')
        self.meta=self.manifest['meta'];self._sequences=None

    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.path.as_uri()+'?mode=ro&immutable=1',uri=True);c.row_factory=sqlite3.Row
        try:yield c
        finally:c.close()

    def status(self):
        return {'catalog_format':'ampilot_explorer_v1','total_records':self.meta['total'],'records':self.meta['total'],'record_count':self.meta['total'],
            'mic_records':self.meta['mic_records'],'organism_count':self.meta['organisms'],'organisms':self.manifest['organisms'],
            'source_counts':dict(zip(self.meta['tags'],self.meta['tag_counts'])),'source_count':len(self.meta['tags']),
            'source_snapshot':{k:self.manifest[k] for k in ('source_name','source_sha256','payload_sha256')},
            'evidence_note':'Dataset annotations and imported measurements retain source limits; catalog inclusion is not independent validation.'}

    def sources(self):
        return [{'source_id':s,'name':s,'record_count':n,'status':'indexed'} for s,n in zip(self.meta['tags'],self.meta['tag_counts'])]

    def _sources(self,row):return [s for i,s in enumerate(self.meta['tags']) if row['mask']&(1<<i)]

    @staticmethod
    def _measured(row):
        """What was actually measured for this catalogued peptide, or nothing.

        Values are dataset-reported and pooled across laboratories, so they carry the
        same assay caveats as any published MIC. They are still measurements, which a
        prediction is not; `wet_lab_measured` says whether this record came from a
        measured entry or a computational one.
        """
        measured={}
        if row['min_mic'] is not None and row['min_mic']>0:
            measured['lowest_reported_mic_um']=round(float(row['min_mic']),3)
            measured['lowest_mic_organism']=row['min_org'] or None
            measured['organisms_tested']=row['norg'] or None
            measured['mic_records']=row['nmic'] or None
        if row['hc50'] is not None and row['hc50']>0:
            measured['reported_hc50_um']=round(float(row['hc50']),3)
        if row['ti'] is not None:
            measured['reported_therapeutic_index']=round(float(row['ti']),4)
        if not measured:
            return None
        measured['wet_lab_measured']=bool(row['wet'])
        measured['basis']='dataset_reported_measurement'
        measured['limitation']=('Pooled from public databases; assay medium, inoculum, red-cell source and '
                                'reading rules differ between the underlying studies. Lowest reported MIC is '
                                'the minimum across every organism tested for this peptide, not an organism-'
                                'specific value; read the full record for per-organism numbers.')
        return measured

    def _public(self,row,include_sequence=False):
        sources=self._sources(row);seq=row['sequence'];flags=[]
        if row['computational']:flags.append('computational_dataset_provenance')
        if row['generated']:flags.append('also_present_in_generated_dataset')
        summary={k:row[k] for k in ('wet','mw','charge','gravy','nmic','min_mic','min_org','norg','hc50','ti','generated','computational')}
        summary['sequence']=seq if include_sequence else None
        result={'internal_id':row['accession'],'evidence_id':'explorer:'+self.manifest['payload_sha256'][:16]+':'+row['accession'],'dataset_snapshot':{k:self.manifest[k] for k in ('source_name','source_sha256','payload_sha256')},'name':row['name'] or row['accession'],'length':row['length'],
            'source_databases':sources,'sequence_available':True,'aliases':[],'source_organism':'',
            'sequence_properties':{'sequence_hash':hashlib.sha256(seq.encode()).hexdigest(),'canonical_length':row['length'],'display_length':row['length']},
            'computed_features':{'length':row['length'],'net_charge':row['charge'],'molecular_weight':row['mw'],'gravy':row['gravy']},
            'target_contexts':[row['min_org']] if row['min_org'] else [],'activity_labels':[],
            'availability':{'has_mic_data':bool(row['nmic']),'has_toxicity_data':row['hc50'] is not None},
            'curation_flags':flags,'catalog':summary,'provenance':'User-supplied AMPilot Explorer dataset',
            'limitation':'Dataset-reported measurements; retain assay context, censoring, chemistry and source hierarchy. Summary minima and HC50/MIC ratios are not a cross-assay efficacy or safety ranking.'}
        if include_sequence:result.update(canonical_sequence=seq,display_sequence=seq)
        return result

    def _where(self,f):
        unsupported=['source_organism','activity_label','gram_status','hydrophobicity_min','hydrophobicity_max','kr_min','kr_max','cys_count_min','cys_count_max','has_stability_data','has_structure']
        requested=[k for k in unsupported if f.get(k) is not None and f.get(k)!='']
        if requested:raise ValueError('Filters not provided by this catalog: '+', '.join(requested))
        terms=[];args=[]
        def add(sql,*values):terms.append(sql);args.extend(values)
        q=str(f.get('q') or '').strip()
        if q:
            plain=q.removeprefix('^').removesuffix('$')
            text='%'+plain.casefold().replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%'
            if re.fullmatch('[A-Za-z]+',plain):
                seq=('' if q.startswith('^') else '%')+plain.upper()+('' if q.endswith('$') else '%')
                add("(sequence LIKE ? OR search_text LIKE ? ESCAPE '\\')",seq,text)
            else:add("search_text LIKE ? ESCAPE '\\'",text)
        chip=f.get('evidence_filter') or 'all'
        if chip not in {'all','mic','hc50','ti','wet','broad'}:raise ValueError('Unknown evidence filter')
        conditions={'mic':'nmic>0','hc50':'hc50 IS NOT NULL','ti':'ti IS NOT NULL','wet':'wet=1','broad':'norg>=3'}
        if chip in conditions:add(conditions[chip])
        for key,col,op in [('length_min','length','>='),('length_max','length','<='),('charge_min','charge','>='),('charge_max','charge','<='),('mic_max','min_mic','<=')]:
            if f.get(key) is not None:add(f'{col} {op} ?',f[key])
        if f.get('has_bioactivity_data') is not None:add('nmic>0' if f['has_bioactivity_data'] else 'nmic=0')
        if f.get('has_mic_data') is not None:add('nmic>0' if f['has_mic_data'] else 'nmic=0')
        if f.get('has_toxicity_data') is not None:add('hc50 IS NOT NULL' if f['has_toxicity_data'] else 'hc50 IS NULL')
        source=f.get('source')
        if source=='__gen__':add('generated=1')
        elif source=='__comp__':add('computational=1')
        elif source:
            if source not in self.meta['tags']:add('0=1')
            else:add('mask & ? != 0',1<<self.meta['tags'].index(source))
        org=f.get('organism') or f.get('target')
        if org:add('id IN (SELECT peptide_id FROM targets WHERE organism=?)',str(org).casefold())
        return (' WHERE '+' AND '.join(terms) if terms else ''),args

    def _order(self,f):
        key=f.get('sort_by') or 'id';direction='DESC' if f.get('sort_direction')=='desc' else 'ASC'
        sorts={'id':'id ASC','len':'length ASC,id ASC','len-':'length DESC,id ASC','mic':'min_mic IS NULL,min_mic ASC,id ASC','ti-':'ti IS NULL,ti DESC,id ASC','chg-':'charge DESC,id ASC','norg-':'norg DESC,id ASC','length':f'length {direction},id ASC','net_charge':f'charge {direction},id ASC'}
        if key not in sorts:raise ValueError('Unsupported catalog sort')
        return ' ORDER BY '+sorts[key]

    def search(self,**filters):
        where,params=self._where(filters);order=self._order(filters);size=max(1,min(int(filters.get('page_size') or 25),200));page=max(1,int(filters.get('page') or 1))
        with self.connect() as c:
            total,mic=c.execute('SELECT COUNT(*),COALESCE(SUM(nmic),0) FROM peptides'+where,params).fetchone()
            rows=c.execute('SELECT '+COLUMNS+' FROM peptides'+where+order+' LIMIT ? OFFSET ?',[*params,size,(page-1)*size]).fetchall()
        return {'records':[self._public(r,bool(filters.get('include_sequence'))) for r in rows],'total':total,'mic_records':mic,'page':page,'page_size':size,'facets':{'source':dict(zip(self.meta['tags'],self.meta['tag_counts']))},'catalog_format':'ampilot_explorer_v1'}

    def get_record(self,internal_id,*,include_sequence=False):
        with self.connect() as c:row=c.execute('SELECT * FROM peptides WHERE accession=?',(internal_id,)).fetchone()
        if row is None:return None
        d=json.loads(row['detail_json']);result=self._public(row,include_sequence)
        modifications=list(dict.fromkeys(n[k] for n in d['notes'] for k in ('Modifications','Termini','Stereochemistry') if n.get(k)))
        result.update(aliases=d['names'],source_organism='; '.join(d['species']),modifications=modifications,
            target_contexts=list(dict.fromkeys(m['org'] for m in d['mic'])),
            source_attribution=[{'source_id':r.get('db',''),'source_record_id':r.get('id',''),'source_url':r.get('url',''),'tier':r.get('tier'), 'label':r.get('label')} for r in d['refs']],
            bioactivity=[{'endpoint':'MIC','target_organism':m['org'],'strain':m.get('strain',''),'value':m['uM'],'unit':'uM','upper_value':m.get('uM_hi'),'censor':m.get('cen',''),'original_value':m['raw'],'original_unit':m['unit'],'converted':m.get('conv',False),'invalid_original':m.get('bad',False),'evidence_level':'dataset_reported','source_context':m.get('src',''),'condition_summary':'See original source; assay conditions may differ.'} for m in d['mic']],
            toxicity=[{'endpoint':m['label'],'value':m['uM'],'unit':'uM','percent':m.get('pct'),'censor':m.get('cen',''),'original_value':m['raw'],'original_unit':m['unit'],'evidence_level':'dataset_reported'} for m in d['hem']],
            evidence_cards=[],stability=[],structure=[],literature_refs=d['refs'])
        if include_sequence:result['catalog_detail']=d
        if d['mwp']:result['curation_flags'].append('molecular_form_not_fully_encoded_in_sequence')
        # Measurements may be reported for a modified form, not the plain string.
        result['sequence_properties']['complete_molecular_form']=not bool(d['mwp'])
        return result

    def sequence_search(self,sequence,*,mode='identity',identity_threshold=.7,limit=10,include_sequence=False):
        query=normalize_sequence(sequence)['canonical_sequence']
        if not query:return {'query':{'valid':False},'matches':[],'total':0}
        if self._sequences is None:
            with self.connect() as c:self._sequences=[dict(r) for r in c.execute('SELECT '+COLUMNS+' FROM peptides')]
        matches=[]
        for row in self._sequences:
            subject=row['sequence'];exact=query==subject;identity=1.0 if exact else identity_fraction(query,subject)
            if (mode=='exact' and not exact) or (mode!='exact' and identity<float(identity_threshold)):continue
            m={'internal_id':row['accession'],'name':row['name'] or row['accession'],'source_databases':self._sources(row),'identity':round(identity,4),'identity_percent':round(identity*100,2),'coverage_percent':round(min(len(query),len(subject))/len(query)*100,2),'exact_match':exact,'dedup_level':dedup_level(query,subject),'alignment_summary':'position-wise identity proxy; not a full BLAST alignment',
               # A neighbour used to arrive as a name and a percentage, while the
               # measured values that make it worth knowing about sat unused in the
               # same row. A real MIC against a named organism is stronger evidence
               # than any endpoint model here, so it travels with the match.
               'measured':self._measured(row)}
            if include_sequence:m['canonical_sequence']=subject
            matches.append(m)
        matches.sort(key=lambda m:(m['identity'],m['coverage_percent']),reverse=True)
        return {'query':{'valid':True,'length':len(query),'mode':mode,'identity_threshold':identity_threshold},'matches':matches[:max(1,min(int(limit),100))],'total':len(matches)}

    def ingest_local(self,**kwargs):
        raise ValueError('This catalog is an immutable imported snapshot. Replace it using the validated catalog importer; legacy ingestion is disabled.')

    def export_csv(self,**filters):
        where,params=self._where(filters);order=self._order(filters)
        with self.connect() as c:rows=c.execute('SELECT * FROM peptides'+where+order,params).fetchall()
        stream=io.StringIO();w=csv.writer(stream)
        w.writerow(['ampilot_id','sequence','length','wetlab_annotation','ai_generated','computational_only','mw','net_charge_ph7','pi','gravy','hydrophobic_frac','organism','mic_uM','mic_uM_hi','mic_censor','mic_raw','mic_unit','strain','converted','invalid_original','hc50_uM','hc50_mic_ratio','source'])
        def safe(v):
            # Raw text is retained; prevent a spreadsheet interpreting it as code.
            return "'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v
        for r in rows:
            d=json.loads(r['detail_json']);base=[r['accession'],r['sequence'],r['length'],['no','yes','unclear'][r['wet']],r['generated'],r['computational'],r['mw'],r['charge'],d['pi'],r['gravy'],d['hyd']]
            for m in d['mic'] or [{}]:
                w.writerow([safe(v) for v in base+[m.get(k,'') for k in ('org','uM','uM_hi','cen','raw','unit','strain','conv','bad')]+[r['hc50'],r['ti'],'; '.join(x['label'] for x in d['refs'])]])
        return '\ufeff'+stream.getvalue()
