import json
import random
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from amp.datahub.repository import AMPDataRepository
from amp.datahub.schemas import AMPRecord, BioactivityRecord, SourceAttribution
from amp.tools.predictor_training import (
    collect_labelled_rows,
    assign_similarity_components,
    _cluster_split,
    train_predictor_baselines,
)






@pytest.mark.parametrize('task,expected', [('mic_regressor',5),('hc50_regressor',100),('cytotoxicity_ic50_regressor',25)])
def test_labels_bind_to_the_correct_endpoint(task, expected):
    # Synthetic parser fixture only.
    record = {'sequence':'ACDEFGHIKLMN','claim':'MIC 5 uM; HC50 100 uM; IC50 25 uM'}
    assert collect_labelled_rows(task, [record])[0]['label'] == expected


@pytest.mark.parametrize('claim', ['MIC <5 uM', 'MIC 5-10 uM', 'MIC 5 uM to 10 uM', 'MIC 5 uM and 8 uM', 'MIC -5 uM', 'HC50 8 uM', 'MIC 5 uM; MIC 8 uM'])
def test_censored_ambiguous_or_unrelated_labels_are_not_training_truth(claim):
    assert collect_labelled_rows('mic_regressor', [{'sequence':'ACDEFGHIKLMN','source_database':'DBAASP','claim':claim}]) == []


def test_invalid_sequences_and_generic_stability_times_are_excluded():
    assert collect_labelled_rows('mic_regressor',[{'sequence':'XXXXXXXX','activity':'MIC 5 uM'}]) == []
    assert collect_labelled_rows('half_life_regressor',[{'sequence':'ACDEFGHIKLMN','stability':'Stable after 24 h'}]) == []


def test_near_sequences_are_one_component_even_across_prefix_and_length_changes():
    rows = [{'_sequence':seq} for seq in ['ACDEFGHIKLMN','VCDEFGHIKLMN','ACDEFGHIKLM','WWWWWWWWWWWW','PPPPPPPPPPPP','SSSSSSSSSSSS']]
    assign_similarity_components(rows)
    assert len({r['cluster_key'] for r in rows[:3]}) == 1
    remaining, test = _cluster_split(rows)
    train, calibration = _cluster_split(remaining, .25)
    groups = [set(r['cluster_key'] for r in part) for part in [train, calibration, test]]
    assert all(not groups[i] & groups[j] for i in range(3) for j in range(i))


def test_training_uses_disjoint_calibration_and_test_and_no_raw_sequence_report(tmp_path, monkeypatch):
    from amp.tools import predictor_training as module
    rng=random.Random(174)
    records=[{'evidence_id':str(i),'sequence':''.join(rng.choices('ACDEFGHIKLMNPQRSTVWY', k=16+i%8)), 'activity':f'MIC {i+1} uM'} for i in range(30)]
    calls=[]; original=module._calibration_report
    def capture(labels, predictions):
        calls.extend(labels)
        return original(labels, predictions)
    monkeypatch.setattr(module,'_calibration_report',capture)
    report=train_predictor_baselines(records=records, output_dir=tmp_path, min_rows=6)
    task=report['tasks'][0]
    assert task['status']=='trained'
    card=task['model_card']
    assert card['train_size']+card['valid_size']+card['test_size']==30
    assert len(calls)==card['valid_size']
    assert card['calibration']['partition']=='independent_calibration'
    assert card['validation_provenance']['calibration_disjoint_from_test'] is True
    serialized=json.dumps(report)
    assert all(row['sequence'] not in serialized for row in records)


def test_old_model_cannot_pass_readiness_with_reused_holdout(tmp_path, monkeypatch):
    from amp.tools import predictor_quality as module
    artifact=tmp_path/'model'; artifact.touch()
    card={'model_name':'mic_baseline','task':'MIC','model_artifact':str(artifact),'train_size':400,'test_size':100,'metrics':{'r2':.8},'split_strategy':'sequence_cluster','calibration_status':'calibrated'}
    monkeypatch.setattr(module,'load_predictor_model_cards',lambda:{'model':card})
    result=module.evaluate_predictor_readiness()
    assert not result['models'][0]['gate_passed']
    assert 'requires_independent_revalidation' in result['models'][0]['blockers']


@pytest.fixture
def corpus(tmp_path):
    repo=AMPDataRepository(tmp_path/'database.sqlite')
    for i in range(620):
        ident=f'fixture-{i:04}'
        attrs=[SourceAttribution(source_id='source_a' if i%2 else 'source_b',source_record_id=ident)]
        record=AMPRecord(internal_id=ident,sequence_hash=ident,canonical_sequence='',display_sequence='',length=5+i%70,name=f'Fixture peptide {i:04}',source_organism='plant' if i%2 else 'animal',activity_labels=['antimicrobial' if i%2 else 'antiviral'],target_contexts=['safe model'],source_links=attrs)
        observations=[BioactivityRecord(bioactivity_id='bio-'+ident,amp_internal_id=ident,endpoint='MIC' if i==619 else 'activity_label',gram_status='positive' if i%2 else 'negative')]
        repo.upsert_record(record,source_attributions=attrs,bioactivities=observations)
    return repo


def test_fulltext_count_pages_global_sort_and_filters_are_not_capped_at_500(corpus):
    first,total=corpus.search({'q':'Fixture','page_size':100,'sort_by':'name','sort_direction':'desc'})
    last,total_last=corpus.search({'q':'Fixture','page':7,'page_size':100,'sort_by':'name','sort_direction':'desc'})
    assert total==total_last==620 and len(first)==100 and len(last)==20
    assert first[0]['name']=='Fixture peptide 0619' and last[-1]['name']=='Fixture peptide 0000'
    rows,count=corpus.search({'q':'Fixture','source':'source_a','source_organism':'plant','activity_label':'antimicrobial','gram_status':'positive'})
    assert count==310 and rows
    assert corpus.search({'q':'Fixture','source_organism':'plant','gram_status':'negative'})[1]==0
    assert corpus.search({'has_mic_data':True})[1]==1
    assert corpus.search({'has_bioactivity_data':True})[1]==620
    assert corpus.search({'q':'fixture-0619'})[1]==1
    for q in ['"','***','peptide:thing',"' OR 1=1 --"]:
        corpus.search({'q':q})


def test_unconfigured_generator_does_not_substitute_candidates(monkeypatch):
    from studio.candidates import prepare_candidates
    from amp.tools import tc_srf_attr_generator
    monkeypatch.setattr(tc_srf_attr_generator,'tc_srf_configured',lambda:{'enabled':False})
    result=prepare_candidates(Mock(),'thread','task',count=2,min_length=5,max_length=10,research_context='Fixture')
    assert result['status']=='unavailable' and 'attachment_id' not in result


def test_merged_record_search_projection_matches_display_and_preserves_sequence(tmp_path):
    repo=AMPDataRepository(tmp_path/'merged.sqlite')
    repo.upsert_record(AMPRecord(internal_id='record-a',canonical_sequence='ACD',length=3,name='Zeta',source_organism='old source'))
    repo.upsert_record(AMPRecord(internal_id='record-b',canonical_sequence='EFG',length=3,name='Beta'))
    repo.upsert_record(AMPRecord(internal_id='record-a',canonical_sequence='',name='Alpha',source_organism='new source'))
    rows,total=repo.search({'sort_by':'name'})
    assert [r['name'] for r in rows]==['Alpha','Beta']
    assert rows[0]['canonical_sequence']=='ACD'
    assert repo.search({'source_organism':'new source'})[1]==1
    with repo.connect() as conn:
        conn.execute("UPDATE amp_records SET name='stale' WHERE internal_id='record-a'")
        conn.execute("DELETE FROM datahub_migrations WHERE name='search_projection_v2'")
    repaired=AMPDataRepository(repo.db_path)
    assert repaired.search({'sort_by':'name'})[0][0]['name']=='Alpha'
    assert repaired.count_records()==2


def test_common_compact_peptide_name_matches_hyphenated_name(tmp_path):
    repo=AMPDataRepository(tmp_path/'names.sqlite')
    repo.upsert_record(AMPRecord(internal_id='metadata-only',canonical_sequence='',name='LL-37'))
    assert repo.search({'q':'LL37'})[1]==1


def _components_pair_by_pair(sequences, threshold=0.8):
    """The quadratic reference: every pair, in Python, with no blocking and no pruning.

    This is the shape `assign_similarity_components` had before the pair loop moved into
    RapidFuzz, kept here as the thing the fast version has to agree with -- including the
    `score_cutoff` argument, which is part of the rule and not an optimisation: see
    test_a_pair_exactly_on_the_threshold_is_not_joined.
    """
    from rapidfuzz.distance import Levenshtein
    parents = list(range(len(sequences)))

    def root(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    for i, a in enumerate(sequences):
        for j in range(i):
            if Levenshtein.normalized_similarity(sequences[j], a,
                                                 score_cutoff=threshold) >= threshold:
                ra, rb = root(i), root(j)
                if ra != rb:
                    parents[max(ra, rb)] = min(ra, rb)
    groups = {}
    for i in range(len(sequences)):
        groups.setdefault(root(i), set()).add(sequences[i])
    return {frozenset(members) for members in groups.values()}


@pytest.mark.parametrize('threshold', [0.7, 0.8, 0.95])
def test_the_blocked_similarity_search_finds_the_same_components_as_every_pair(threshold):
    """Moving the pair loop into native code must not move a single component boundary.

    The exclusion is the reason a cross-study number means anything, so the fast path is
    only allowed to be faster. Built with planted near neighbours -- substitutions and
    truncations -- so the answer is a real partition and not 500 singletons, and checked at
    three thresholds because a blocking bug shows up as a boundary that moves with the
    cutoff. Alphabet and seed are fixed, so a disagreement is reproducible.
    """
    rng = random.Random(20261015)
    alphabet = 'ACDEFGHIKLMNPQRSTVWY'
    sequences = []
    for _ in range(140):
        parent = ''.join(rng.choice(alphabet) for _ in range(rng.randint(10, 32)))
        sequences.append(parent)
        for _ in range(rng.randint(0, 3)):
            child = list(parent)
            for _ in range(rng.randint(1, 3)):
                child[rng.randrange(len(child))] = rng.choice(alphabet)
            if rng.random() < 0.4:
                child = child[:-rng.randint(1, 3)]
            sequences.append(''.join(child))
    sequences = sorted(set(sequences))
    assert len(sequences) > 300, 'the fixture has to be big enough to cross a block boundary'

    rows = [{'_sequence': sequence} for sequence in sequences]
    assign_similarity_components(rows, threshold=threshold)
    grouped = {}
    for row in rows:
        grouped.setdefault(row['cluster_key'], set()).add(row['_sequence'])
    fast = {frozenset(members) for members in grouped.values()}

    assert fast == _components_pair_by_pair(sequences, threshold), (
        'the blocked search and the pair-by-pair search disagree about a component')
    assert max(len(component) for component in fast) > 1, (
        'every component is a singleton, so this agreed about nothing')


def test_a_block_boundary_cannot_hide_a_neighbour():
    """A pair split across two cdist blocks is still a pair.

    The blocking is an implementation detail of how the matrix is computed, so the test
    forces it: with the block size dropped to three, the only near pair in this fixture has
    its two members in different blocks, which is the case a lower-triangle off-by-one loses.
    """
    from amp.tools import predictor_training
    sequences = ['AAAAAAAAAAAA', 'WWWWWWWWWWWW', 'KKKKKKKKKKKK', 'PPPPPPPPPPPP',
                 'AAAAAAAAAAAC', 'YYYYYYYYYYYY', 'DDDDDDDDDDDD']
    original = predictor_training._SIMILARITY_BLOCK
    predictor_training._SIMILARITY_BLOCK = 3
    try:
        rows = [{'_sequence': sequence} for sequence in sequences]
        predictor_training.assign_similarity_components(rows)
    finally:
        predictor_training._SIMILARITY_BLOCK = original
    keys = {row['_sequence']: row['cluster_key'] for row in rows}
    assert keys['AAAAAAAAAAAA'] == keys['AAAAAAAAAAAC'], (
        'the near pair straddles a block boundary and was not joined')
    assert len({*keys.values()}) == 6


def test_a_pair_exactly_on_the_threshold_is_not_joined():
    """The exclusion's boundary is strict, and that is the shipped rule, not an accident.

    RapidFuzz applies `score_cutoff` by turning the similarity ratio into an integer
    distance bound, and (1 - 0.8) * 25 is 4.999999999999999 in binary, so two 25-mers five
    substitutions apart -- normalised similarity exactly 0.800 -- score 0 and stay in
    separate families. Reading ">= 0.8" literally instead joins 207 more families on the
    shipped catalogue (3,758 rather than 3,965), which is a stricter exclusion and a
    correction worth re-measuring behind rather than slipping in with a speedup. This test
    exists so that correction cannot happen by accident: it fails the day the boundary
    moves, and docs/claims_and_limits.md carries the limitation in the meantime.
    """
    from rapidfuzz.distance import Levenshtein
    on_the_line = ('AACLETGSDMADMFLSPRKPVINNL', 'ADCQETGPDMADKFLSPRKPVINNE')
    assert Levenshtein.distance(*on_the_line) == 5
    assert len(on_the_line[0]) == len(on_the_line[1]) == 25
    assert Levenshtein.normalized_similarity(*on_the_line) == pytest.approx(0.8)

    rows = [{'_sequence': sequence} for sequence in on_the_line]
    assign_similarity_components(rows, threshold=0.8)
    assert rows[0]['cluster_key'] != rows[1]['cluster_key'], (
        'a pair exactly on the threshold was joined; the exclusion boundary has moved and '
        'every partition digest and measured number from this table has to be re-measured')

    # One substitution closer and it is unambiguously inside the threshold.
    inside = (on_the_line[0], on_the_line[1][:-1] + on_the_line[0][-1])
    assert Levenshtein.normalized_similarity(*inside) > 0.8
    rows = [{'_sequence': sequence} for sequence in inside]
    assign_similarity_components(rows, threshold=0.8)
    assert rows[0]['cluster_key'] == rows[1]['cluster_key']


def test_a_repeated_sequence_and_the_row_order_change_nothing():
    """The trainer's rows repeat a sequence once per target, and that path is not the same.

    The components are computed over the DISTINCT sequences and mapped back onto the rows,
    which is a different shape from the union-find over rows it replaced. Identical
    sequences score 1.0 and always share a component, so the two agree -- but the agreement
    is the thing worth testing, because one endpoint's training rows carry the same peptide
    seven times and a wrong mapping there would hand the splitter a cluster key that half
    the peptide's rows do not share, splitting it across train and test.
    """
    rng = random.Random(4711)
    alphabet = 'ACDEFGHIKLMNPQRSTVWY'
    distinct = []
    for _ in range(90):
        parent = ''.join(rng.choice(alphabet) for _ in range(rng.randint(12, 28)))
        distinct.append(parent)
        for _ in range(rng.randint(0, 2)):
            child = list(parent)
            child[rng.randrange(len(child))] = rng.choice(alphabet)
            distinct.append(''.join(child))
    rows = []
    for sequence in distinct:
        rows.extend({'_sequence': sequence} for _ in range(rng.randint(1, 5)))
    rng.shuffle(rows)
    assert len(rows) > len(set(distinct)), 'the fixture has no repeated sequence'

    assign_similarity_components(rows, threshold=0.8)
    by_sequence = {}
    for row in rows:
        by_sequence.setdefault(row['_sequence'], set()).add(row['cluster_key'])
    assert all(len(keys) == 1 for keys in by_sequence.values()), (
        'the same sequence came back with two cluster keys, so its rows would be split '
        'across a train/test boundary')

    # And the components themselves are the ones the pair-by-pair search finds.
    grouped = {}
    for row in rows:
        grouped.setdefault(row['cluster_key'], set()).add(row['_sequence'])
    assert {frozenset(members) for members in grouped.values()} == \
        _components_pair_by_pair(sorted(set(distinct)), 0.8)
