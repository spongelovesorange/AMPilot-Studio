from __future__ import annotations

import copy
import json
import os
import pytest
import unittest
from Bio.SeqUtils import molecular_weight
from amp.analysis.candidate_evidence_dossier import build_candidate_evidence_dossier
from amp.analysis.deterministic_profile import (
    build_deterministic_sequence_profile,
    build_rule_computed_sequence_profile,
    build_sequence_review_profiles,
)
from amp.domain.certainty import CertaintyLevel, FeatureCard, UseInDecision
from amp.evaluation import ALLOWED_EVIDENCE_TYPES, EVIDENCE_TYPE_LEGEND
from amp.evaluation.registry import profile_registry_summary
from amp.generation.generator import candidate_generator_node
from runtime.studio_store import StudioStore
from studio.research import evaluate_candidates, normalize_evaluation_display
from unittest.mock import Mock, patch


class CandidateGenerationTests(unittest.TestCase):
    def test_sequence_analysis_uses_only_user_provided_sequences(self) -> None:
        state = {
            "messages": [],
            "intent": {
                "mode": "sequence_analysis",
                "extracted_sequences": ["ACDEFGHIK"],
            },
            "design_space": {
                "generation_routes": ["esm2"],
                "num_candidates_per_route": {"esm2": 12},
            },
        }

        state = candidate_generator_node(state)

        self.assertEqual(len(state.get("candidate_sequences", [])), 1)
        self.assertEqual(state["candidate_sequences"][0]["source"], "manual")


class DeterministicSequenceProfileTestCase(unittest.TestCase):
    def test_deterministic_profile_contains_sequence_facts_and_hash(self) -> None:
        profile = build_deterministic_sequence_profile("ACDKRW", exact_motifs=["KR"])
        payload = profile.model_dump() if hasattr(profile, "model_dump") else profile.dict()

        self.assertEqual(payload["sequence_length"], 6)
        self.assertEqual(payload["residue_counts"]["A"], 1)
        self.assertEqual(payload["lys_arg_count"], 2)
        self.assertIn("KR", payload["exact_motif_matches"])
        self.assertTrue(payload["sequence_hash"].startswith("sha256:"))
        self.assertEqual(payload["certainty_level"], "input_deterministic")

    def test_rule_computed_profile_marks_assumptions_and_limitations(self) -> None:
        profile = build_rule_computed_sequence_profile("ACDKRW")
        payload = profile.model_dump() if hasattr(profile, "model_dump") else profile.dict()

        mw = payload["estimated_molecular_weight"]
        charge = payload["estimated_net_charge_at_ph"]
        self.assertEqual(mw["certainty_level"], "rule_computed")
        self.assertIn("not a biological validation", mw["assumption"])
        self.assertIn("pH", charge["method"])
        self.assertIn("MIC", payload["not_claimed"])
        self.assertIn("validated antimicrobial activity", payload["not_claimed"])
        self.assertIn("formulation performance", payload["not_claimed"])

    def test_review_profiles_do_not_claim_activity(self) -> None:
        profiles = build_sequence_review_profiles("ACDKRW")
        self.assertIn("deterministic_profile", profiles)
        self.assertIn("rule_computed_profile", profiles)
        self.assertIn("clinical utility", profiles["not_claimed"])
        dumped = str(profiles).lower()
        self.assertNotIn("validated activity", dumped)


class CertaintySchemaTestCase(unittest.TestCase):
    def test_certainty_levels_are_string_serializable(self) -> None:
        self.assertEqual(CertaintyLevel.INPUT_DETERMINISTIC.value, "input_deterministic")
        self.assertEqual(CertaintyLevel.RULE_COMPUTED.value, "rule_computed")
        self.assertEqual(CertaintyLevel.SOURCE_REPORTED.value, "source_reported")

    def test_feature_card_requires_certainty_level(self) -> None:
        card = FeatureCard(
            name="sequence_length",
            value=12,
            certainty_level=CertaintyLevel.INPUT_DETERMINISTIC,
            method="direct count",
            use_in_decision=UseInDecision.DISPLAY_FACT,
        )
        payload = card.model_dump() if hasattr(card, "model_dump") else card.dict()
        self.assertEqual(payload["certainty_level"], "input_deterministic")
        self.assertNotEqual(payload["certainty_level"], "validated")


def _collect_evidence_types(value):
    found = []
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "evidence_type":
                found.append(child)
            found.extend(_collect_evidence_types(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(_collect_evidence_types(child))
    return found


class CandidateEvaluationPlatformTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._env = patch.dict(os.environ, {"AEGIS_ENABLE_ESM2_DOSSIER": "0"})
        self._env.start()

    def tearDown(self) -> None:
        self._env.stop()

    def test_dossier_uses_only_public_evidence_labels(self) -> None:
        payload = build_candidate_evidence_dossier(
            candidate={"candidate_id": "AMP-001", "sequence": "KKLLKKLLKKLL"},
            metrics={
                "candidate_id": "AMP-001",
                "activity": {"activity_score": 0.62},
                "safety": {"hemolysis_risk": 0.22},
                "solubility_aggregation": {"solubility_proxy": 0.74, "aggregation_proxy": 0.2},
                "stability": {"stability_score": 0.5},
            },
            novelty={},
            evidence_rows=[{"source_name": "AMP DataHub", "claim": "source context"}],
            predictor={"models": []},
            deterministic_profile={},
            rule_computed_profile={},
            risk_flags=[],
            hard_block_flags=[],
            state={},
        )

        self.assertEqual(set(EVIDENCE_TYPE_LEGEND), set(ALLOWED_EVIDENCE_TYPES))
        evidence_types = _collect_evidence_types(payload)
        self.assertGreater(len(evidence_types), 10)
        self.assertTrue(set(evidence_types).issubset(ALLOWED_EVIDENCE_TYPES))
        self.assertNotIn("NOT_COMPUTED", evidence_types)
        self.assertNotIn("INSUFFICIENT_EVIDENCE", evidence_types)
        self.assertNotIn("NEAREST_NEIGHBOR_EVIDENCE", evidence_types)

    def test_candidate_chemistry_records_standard_linear_defaults(self) -> None:
        payload = build_candidate_evidence_dossier(
            candidate={"candidate_id": "AMP-002", "sequence": "ACDKRW"},
            metrics={"candidate_id": "AMP-002"},
            novelty={},
            evidence_rows=[],
            predictor={"models": []},
            deterministic_profile={},
            rule_computed_profile={},
            risk_flags=[],
            hard_block_flags=[],
            state={},
        )
        chemistry = payload["candidate_chemistry"]

        for key in (
            "canonical_sequence",
            "residue_alphabet",
            "n_terminus",
            "c_terminus",
            "chirality",
            "chirality_map",
            "modifications",
            "cyclization",
            "disulfide_bonds",
            "sequence_hash",
            "chemistry_hash",
            "proforma",
            "helm",
            "canonical_smiles",
        ):
            self.assertIn(key, chemistry)
        self.assertTrue(chemistry["chemistry_complete"])
        self.assertTrue(chemistry["standard_linear_assumption"])
        self.assertEqual(chemistry["n_terminus"], "free_n_terminus")
        self.assertEqual(chemistry["c_terminus"], "free_c_terminus")
        self.assertEqual(chemistry["chirality"], "L_amino_acids")
        self.assertEqual(chemistry["cyclization"], "linear")
        self.assertEqual(chemistry["incomplete_reasons"], [])
        self.assertFalse(chemistry["structure_notations"]["proforma_available"])

    def test_metric_registry_profiles_are_runtime_counts(self) -> None:
        summary = profile_registry_summary()
        profiles = summary["profiles"]

        self.assertGreaterEqual(profiles["WETLAB_CORE_V1"]["registered_metric_count"], 40)
        self.assertGreaterEqual(profiles["FULL_DESCRIPTOR_V1"]["registered_metric_count"], profiles["WETLAB_CORE_V1"]["registered_metric_count"])
        # Was assertGreaterEqual(profiles["ML_FEATURE_BANK_V1"]["expanded_feature_slots"], 9000).
        # That asserted the registry still ADVERTISED 9,838 feature slots across twelve
        # descriptor families, and nothing computed one of them -- this test was the only
        # consumer of the claim, so it held the overclaim in place instead of catching it. The
        # profile now counts the vector the regressors are actually handed.
        from amp.tools.predictor_training import FEATURE_NAMES
        self.assertEqual(profiles["MODEL_INPUT_V1"]["registered_feature_count"], len(FEATURE_NAMES))
        self.assertNotIn("ML_FEATURE_BANK_V1", profiles)

    def test_model_disagreement_is_not_averaged(self) -> None:
        payload = build_candidate_evidence_dossier(
            candidate={"candidate_id": "AMP-003", "sequence": "KKLLKKLLKKLL"},
            metrics={"candidate_id": "AMP-003"},
            novelty={},
            evidence_rows=[],
            predictor={
                "models": [
                    {
                        "candidate_id": "AMP-003",
                        "model_name": "macrel",
                        "task": "hemolysis risk",
                        "status": "computed",
                        "value": {"risk": 0.1},
                    },
                    {
                        "candidate_id": "AMP-003",
                        "model_name": "peptidebert",
                        "task": "hemolysis risk",
                        "status": "computed",
                        "value": {"risk": 0.8},
                    },
                ]
            },
            deterministic_profile={},
            rule_computed_profile={},
            risk_flags=[],
            hard_block_flags=[],
            state={},
        )

        disagreement = payload["model_disagreement"]
        self.assertEqual(disagreement["status"], "MODEL_DISAGREEMENT")
        self.assertIn("do not confirm or reject", disagreement["interpretation"])


@pytest.mark.parametrize("sequence", ["A" * 8, "A" * 7 + "C"])
def test_display_mass_matches_independent_linear_peptide_chemistry(tmp_path, monkeypatch, sequence):
    from amp.analysis import ampselect_pipeline as ampselect_evaluator
    from amp.datahub import search_service
    from amp.tools import predictors
    from amp.tools.sequence_utils import estimate_mw

    store=StudioStore(tmp_path/'chemistry.sqlite')
    thread=store.create_thread()['id']
    task,_=store.submit(thread,'Review inert descriptor fixture','fixture',[])
    store.start(task['id'])
    store.add_attachment(thread,'fixture.csv','unused',{'rows':[{'candidate_id':'DUMMY','sequence':sequence}],'format':'csv'},'file')
    prediction={'model_name':'fixture_trained_model','train_size':200,'task':'mic','value':4.5}
    original_feature=estimate_mw(sequence)
    model_inputs=[]
    def predict(candidate, context):
        model_inputs.append(estimate_mw(candidate['sequence']))
        return [copy.deepcopy(prediction)]
    monkeypatch.setattr(predictors,'predict_candidate',predict)
    monkeypatch.setattr(ampselect_evaluator,'_run_ampselect_pipeline',lambda *args:{'status':'ok','rows':[]})
    monkeypatch.setattr(search_service,'get_amp_database_service',lambda:Mock(sequence_search=Mock(return_value={'matches':[]})))

    result=evaluate_candidates(store,thread,task['id'],'file',environment_ph=7)
    row=result['summary'][0]
    # Separate elemental-mass tables round atomic weights differently, but agree within
    # 0.05 Da. The historical extra-water error was ~18 Da and stood while the regressors
    # were trained against it; they are retrained on the corrected descriptors, so the
    # display mass, the formula mass and the model's own feature are now one number.
    assert row['mass_da']==row['average_mass_da']
    assert row['average_mass_da']==pytest.approx(molecular_weight(sequence,seq_type='protein'),abs=.05)
    assert row['monoisotopic_mass_da']==pytest.approx(molecular_weight(sequence,seq_type='protein',monoisotopic=True),abs=.001)
    # Per residue, because AA_MW rounds its residue masses more coarsely than the elemental
    # table and that accumulates with length: 0.054 Da over an 8-mer. The error this test
    # exists for was 18 Da on a single residue.
    assert original_feature==pytest.approx(row['average_mass_da'],abs=.01*len(sequence))
    assert model_inputs==[original_feature]
    assert estimate_mw(sequence)==original_feature
    payload=store.item(thread,result['evaluation_id'])['payload']
    candidate=payload['candidates'][0]
    assert candidate['predictions'][0]['value']==4.5
    # Recorded only while the two disagree by more than 0.1 Da, which they no longer do.
    assert 'model_feature_compatibility' not in candidate
    assert candidate['local_profiles']['rule_computed_profile']['estimated_molecular_weight']['value']==row['average_mass_da']
    assert candidate['dossier']['candidate_dossier']['metric_sections']['calculated_method_dependent']['estimated_molecular_weight']['value']==row['average_mass_da']
    assert 'not evidence' in row['database_neighbor_interpretation']
    assert row['hydrophobic_fraction']==1
    assert row['gravy']==pytest.approx(sum(2.5 if aa=='C' else 1.8 for aa in sequence)/len(sequence),abs=.0001)
    if 'C' in sequence:
        assert any(signal['code']=='cys_pairing_watch' for signal in row['heuristic_review_signals'])
    assert sequence not in json.dumps(payload)


def test_a_researcher_submitted_wetlab_measurement_reaches_the_matching_candidates_row(tmp_path, monkeypatch):
    """Regression: importing a real wetlab measurement only put it in raw chat
    context for the model to notice or not; evaluate_candidates never looked
    it up, so a real measured value never actually reached the comparison row
    it belongs next to. This is the closed loop's load-bearing join.
    """
    from amp.analysis import ampselect_pipeline as ampselect_evaluator
    from amp.datahub import search_service
    from amp.tools import predictors
    from studio.files import parse_file, validate_measurements

    store=StudioStore(tmp_path/'wetlab_loop.sqlite')
    thread=store.create_thread()['id']
    task,_=store.submit(thread,'Evaluate with a real wetlab result on file','fixture',[])
    store.start(task['id'])
    store.add_attachment(thread,'fixture.csv','unused',{'rows':[
        {'candidate_id':'AMP-fixture-001','sequence':'A'*8},
        {'candidate_id':'AMP-fixture-002','sequence':'C'*8},
    ],'format':'csv'},'file')
    results_payload=parse_file('results.csv', b'sample_id,endpoint,value,unit,condition\nAMP-fixture-001,MIC,12.5,uM,MDR P. aeruginosa ATCC 27853\n')
    store.add_attachment(thread,'results.csv','unused',results_payload,'file_results')
    store.import_measurements(thread,'file_results',validate_measurements(results_payload)['rows'])
    monkeypatch.setattr(predictors,'predict_candidate',lambda candidate,context:[{'model_name':'fixture_trained_model','train_size':200,'task':'mic','value':99.0}])
    monkeypatch.setattr(ampselect_evaluator,'_run_ampselect_pipeline',lambda *args:{'status':'ok','rows':[]})
    monkeypatch.setattr(search_service,'get_amp_database_service',lambda:Mock(sequence_search=Mock(return_value={'matches':[]})))

    result=evaluate_candidates(store,thread,task['id'],'file',environment_ph=7)
    by_id={row['candidate_id']:row for row in result['summary']}
    assert by_id['AMP-fixture-001']['measured']==[{'endpoint':'MIC','qualifier':'=','value':12.5,'unit':'uM','condition':'MDR P. aeruginosa ATCC 27853',
        'evidence_type':'user_reported_measurement','recorded_at':by_id['AMP-fixture-001']['measured'][0]['recorded_at'],'source_attachment_id':'file_results',
        'predicted_value':99.0,'predicted_unit':'uM','fold_difference_from_prediction':7.92}]
    assert by_id['AMP-fixture-002']['measured']==[]
    payload=store.item(thread,result['evaluation_id'])['payload']
    assert '1 of 2 candidates' in payload['measured_evidence_note']


def test_discrepancy_matching_handles_each_endpoints_own_inconsistent_value_shape():
    """predictors.py does not shape every endpoint's output the same way: a
    plain float for MIC, a value nested under 'hc50_uM' for hemolysis, an
    'ic50_uM' key that sits beside 'value' (not inside it) for cytotoxicity.
    A naive `.get('value')` would silently compare a measured HC50 against a
    0-1 hemolysis risk score, or an IC50 against nothing at all -- so this
    pins each shape explicitly, and that a mismatched endpoint/task pair or
    a proxy model (no ic50_uM/hc50_uM at all) correctly yields no match
    rather than a wrong number.
    """
    from studio.research import matched_predicted_value, annotate_measurements_with_predictions

    trained = [
        {'task': 'target-aware MIC regression baseline', 'value': 40.2567},
        {'task': 'hemolysis HC50 regression baseline', 'value': {'risk': 0.3, 'hc50_uM': 24.8895}},
        {'task': 'mammalian cytotoxicity IC50 regression baseline', 'value': 0.6, 'ic50_uM': 117.2969},
    ]
    assert matched_predicted_value('MIC', trained) == 40.2567
    assert matched_predicted_value('HC50', trained) == 24.8895
    assert matched_predicted_value('IC50', trained) == 117.2969
    # A cytotoxicity *proxy* (no ic50_uM key at all) must not be mistaken for
    # a usable IC50 value just because its task text also matches "cytotox".
    assert matched_predicted_value('IC50', [{'task': 'mammalian cytotoxicity risk', 'value': 0.6}]) is None
    assert matched_predicted_value('stability', trained) is None
    assert matched_predicted_value('MIC', []) is None

    annotated = annotate_measurements_with_predictions(
        [{'endpoint': 'HC50', 'qualifier': '>', 'value': 100.0, 'unit': 'uM'},
         {'endpoint': 'MIC', 'qualifier': '=', 'value': 20.0, 'unit': 'uM'}], trained)
    # A bounded (qualifier) reading still gets its matching prediction attached for context,
    # and no fold-difference is computed from an inequality -- you cannot divide by a bound.
    # What it DOES get is a floor: the true value is at least this far from the prediction,
    # in the direction the bound points. Six of the real readings in this deployment are
    # bounds, and saying nothing about them left a third of the evidence unread.
    assert annotated[0]['predicted_value'] == 24.8895 and 'fold_difference_from_prediction' not in annotated[0]
    assert annotated[0]['fold_difference_is_at_least'] == 4.02
    assert annotated[0]['bound_direction'] == 'above'
    assert annotated[1] == {'endpoint': 'MIC', 'qualifier': '=', 'value': 20.0, 'unit': 'uM',
                            'predicted_value': 40.2567, 'predicted_unit': 'uM',
                            'fold_difference_from_prediction': 2.01}

    # Every prediction here is micromolar, so a reading in another unit -- or in none --
    # gets the prediction for context and no ratio. A live table divided 64 ug/mL by a
    # prediction of 6.6 uM and showed "9.69x from the predicted value".
    other = annotate_measurements_with_predictions(
        [{'endpoint': 'MIC', 'qualifier': '=', 'value': 64.0, 'unit': 'ug/mL'},
         {'endpoint': 'MIC', 'qualifier': '=', 'value': 20.0}], trained)
    assert 'fold_difference_from_prediction' not in other[0] and 'ug/mL' in other[0]['prediction_not_comparable']
    assert 'fold_difference_from_prediction' not in other[1] and 'unstated unit' in other[1]['prediction_not_comparable']
    # The three refusals are not the same refusal. A mass per volume is convertible in
    # principle and the mass was simply absent; an unstated unit is unknown; a percentage at a
    # stated dose is a different quantity that no mass would rescue.
    assert 'molecular mass' in other[0]['prediction_not_comparable']
    assert 'without a unit' in other[1]['prediction_not_comparable']
    percent = annotate_measurements_with_predictions(
        [{'endpoint': 'MIC', 'qualifier': '=', 'value': 21.4, 'unit': 'percent'}], trained, 2507.15)
    assert 'no matter what the mass is' in percent[0]['prediction_not_comparable']

    # Given the candidate's mass, the refusal becomes the conversion it always could have
    # been. 64 ug/mL at 2507.15 Da is 25.53 uM -- the same "about 26 uM" the comment above
    # records as the correct reading of the incident, where a live table had instead divided
    # 64 ug/mL by a uM prediction and printed "9.69x". The ratio below is against THIS
    # fixture's MIC prediction of 40.2567 uM, not the 6.6 uM of that incident.
    repaired = annotate_measurements_with_predictions(
        [{'endpoint': 'MIC', 'qualifier': '=', 'value': 64.0, 'unit': 'ug/mL'}], trained, 2507.15)
    assert repaired[0]['value_um'] == pytest.approx(25.53, abs=0.01)
    assert repaired[0]['fold_difference_from_prediction'] == pytest.approx(40.2567 / 25.53, abs=0.01)
    assert 'prediction_not_comparable' not in repaired[0]
    assert repaired[0]['converted_from'] == 'ug/mL'
    assert repaired[0]['conversion_mass_da'] == 2507.15
    # The caveat that has to survive the conversion: a ug/mL figure computed from gross weight
    # overstates the peptide by about a quarter, which is most of a two-fold difference.
    assert 'gross weighed mass' in repaired[0]['conversion_caveat']

    # ppm is NOT converted: it equals ug/mL only at a solution density of exactly 1.000 g/mL,
    # and a unit that does not state its own basis should not be silently given one.
    ppm = annotate_measurements_with_predictions(
        [{'endpoint': 'MIC', 'qualifier': '=', 'value': 64.0, 'unit': 'ppm'}], trained, 2507.15)
    assert 'value_um' not in ppm[0] and ppm[0]['prediction_not_comparable']


def test_old_saved_evaluation_is_corrected_in_a_copy_without_changing_predictions():
    original={
        'summary':[{'candidate_id':'fixture','mass_da':1800.21,'length':17}],
        'candidates':[{
            'candidate_id':'fixture',
            'predictions':[{'value':43.1,'model_name':'legacy'}],
            'dossier':{'candidate_dossier':{'metric_sections':{
                'calculated_method_dependent':{
                    'estimated_molecular_weight':{'value':1800.21},
                    'standard_linear_formula':{'value':{'neutral_average_mass':1782.20332,'neutral_monoisotopic_mass':1781.125088}}
                },
                'heuristic_risk_signals':[{'code':'oxidation_watch','label':'Oxidation review','basis':'Residue-derived review','evidence_type':'HEURISTIC'}]
            }}},
            'local_profiles':{'deterministic_profile':{'hydrophobic_residue_count':8,'aromatic_residue_count':1},'rule_computed_profile':{'estimated_molecular_weight':{'value':1800.21},'gravy':{'value':.3}}}
        }],
        'ampselect':{'rows':[{'value':12.3}]}
    }
    before=copy.deepcopy(original)
    updated=normalize_evaluation_display(original)
    assert original==before
    row=updated['summary'][0]
    assert row['mass_da']==1782.20332
    assert row['monoisotopic_mass_da']==1781.125088
    assert row['gravy']==.3
    assert row['hydrophobic_fraction']==round(8/17,4)
    assert row['heuristic_review_signals'][0]['code']=='oxidation_watch'
    for old, new in zip(original['candidates'][0]['predictions'], updated['candidates'][0]['predictions']):
        assert all(new[key] == value for key, value in old.items())
        assert new['validation_status'] == 'exploratory_only'
    assert updated['ampselect']==original['ampselect']
    assert normalize_evaluation_display(updated)==updated


def test_core_descriptors_and_review_labels_reach_the_comparison_table_not_just_the_detail_view():
    """Regression: the dossier has always computed these (registry.py's own
    display_priority='core' fields), but normalize_evaluation_display never
    copied them into the compact summary row the comparison table renders --
    a wetlab user scanning candidates side by side never saw them without
    opening each candidate's full detail view individually.
    """
    original={
        'summary':[{'candidate_id':'fixture','length':17}],
        'candidates':[{
            'candidate_id':'fixture',
            'predictions':[],
            'dossier':{'candidate_dossier':{
                'metric_sections':{
                    'calculated_exact':{'sequence_complexity':{'value':0.87},'longest_hydrophobic_stretch':{'value':{'length':3,'motif':'LIV'}}},
                    'calculated_method_dependent':{'net_charge_at_ph_7_4':{'value':2.5},'charge_density_at_ph_7_4':{'value':0.147},
                        'hydrophobic_moment_alpha_proxy':{'value':0.415},'aggregation_descriptor':{'value':0.24},'solubility_descriptor':{'value':0.74}},
                },
                'evaluation_summary':{
                    'gram_negative_activity':{'label':'Brief target, not measured','status':'needs_evidence'},
                    'general_toxicity_review':{'label':'Review','status':'review','display_value':0.61},
                    'solubility_review':{'label':'Higher','status':'review','display_value':0.74},
                    'manufacturability':{'label':'Needs review','status':'review'},
                    'model_agreement':{'label':'5 model outputs','status':'review'},
                    'ood_status':{'label':'No OOD flag recorded','status':'not_flagged'},
                    'novelty':{'label':'No exact match found','status':'checked'},
                    # Surfaced now that Macrel produces it. It read "Not computed" for every
                    # candidate while nothing was wired to the AMP endpoint, and surfacing a
                    # permanently dead field would have been noise -- which is why it was
                    # excluded here. It carries its model and its citation now.
                    # The honest state of the hemolysis headline: the in-house HC50
                    # baseline, whose rank correlation is below the 0.25 the screen requires,
                    # so `ranks_candidates` is False and travels with the number.
                    'hemolysis_review':{'label':'Lower concern','status':'review','display_value':0.0,
                        'model_name':'hc50_random_forest_baseline','published_method':False,
                        'held_out_rank_correlation':0.2293,'ranks_candidates':False},
                    'amp_probability_label':{'label':'Higher','status':'review','display_value':0.95,
                        'model_name':'macrel_amp_classifier_external','published_method':True,
                        'citation':'Santos-Junior CD et al. PeerJ 2020;8:e10555'},
                },
            }},
            'local_profiles':{},
        }],
    }
    row=normalize_evaluation_display(original)['summary'][0]
    assert row['sequence_complexity']==0.87
    assert row['longest_hydrophobic_stretch']=={'length':3,'motif':'LIV'}
    assert row['net_charge_at_ph_7_4']==2.5
    assert row['charge_density_at_ph_7_4']==0.147
    assert row['hydrophobic_moment_alpha_proxy']==0.415
    assert row['aggregation_descriptor']==0.24
    assert row['solubility_descriptor']==0.74
    signals=row['review_signals']
    # Absent keys are omitted rather than written out as None: a fabricated null reads as
    # "the model answered and said nothing" when the truth is the field does not apply.
    assert signals['gram_negative_activity']=={'label':'Brief target, not measured','status':'needs_evidence'}
    assert signals['solubility_review']['display_value']==0.74
    assert set(signals)=={'amp_probability_label','hemolysis_review','gram_negative_activity',
                          'general_toxicity_review','solubility_review','manufacturability',
                          'model_agreement','ood_status','novelty'}
    # The point of surfacing it: the number arrives with the model and the paper behind it.
    # Copying only label/status/display_value is what made a predicted value anonymous.
    amp=signals['amp_probability_label']
    assert amp['display_value']==0.95
    assert amp['model_name']=='macrel_amp_classifier_external'
    assert amp['published_method'] is True
    assert 'peerj' in amp['citation'].lower()
    # The same for the other direction: an in-house model is not dressed up as a published one,
    # and the statistic that says it cannot order candidates is not dropped on the way out.
    hemo=signals['hemolysis_review']
    assert hemo['model_name']=='hc50_random_forest_baseline'
    assert hemo['published_method'] is False
    assert hemo['ranks_candidates'] is False
    assert 'citation' not in hemo
