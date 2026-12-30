"""Export paired external-panel predictions without replacing historical reports."""
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import numpy as np
from amp.measure.censored import log_likelihood
from amp.measure.baselines import PER_READING_AS_BOUNDS, PER_READING_DROPPED
from amp.measure.observations import RIGHT


def export_receipt(directory, observations, predictions, training, calibration):
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=False)
    scores = {}
    with (root / 'predictions.csv').open('w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['peptide_id', 'sequence', 'strain', 'channel', 'lower_log2_um', 'upper_log2_um', 'treatment', 'mean_log2_um', 'sd_log2_um', 'log_score'])
        for treatment, values in predictions.items():
            scores[treatment] = []
            for obs, pred in zip(observations, values):
                low, high = obs.log2_bounds()
                score = float(log_likelihood(low, high, pred.mean, pred.sd))
                scores[treatment].append(score)
                writer.writerow([obs.peptide_id, obs.sequence, obs.target_key, obs.channel, low, high, treatment, pred.mean, pred.sd, score])
    delta = np.asarray(scores[PER_READING_AS_BOUNDS]) - np.asarray(scores[PER_READING_DROPPED])
    rows = []
    rng = np.random.default_rng(20261020)
    with (root / 'paired-differences.csv').open('w', newline='') as f:
        writer = csv.writer(f);writer.writerow(['peptide_id','strain','channel','D_minus_B_log_score'])
        for obs, value in zip(observations, delta):
            writer.writerow([obs.peptide_id,obs.target_key,obs.channel,float(value)])
    for strain in sorted({o.target_key for o in observations}):
        ids = [i for i,o in enumerate(observations) if o.target_key == strain]
        grouped = {}
        for i in ids:grouped.setdefault(observations[i].peptide_id, []).append(delta[i])
        values = np.asarray([np.mean(v) for v in grouped.values()])
        draws = np.mean(rng.choice(values, size=(4000, len(values)), replace=True),axis=1)
        rows.append({'strain':strain,'readings':len(ids),'peptides':len(values),
                     'censored_fraction':sum(observations[i].channel==RIGHT for i in ids)/len(ids),
                     'D_minus_B':float(np.mean(values)), 'peptide_bootstrap_ci95':np.quantile(draws,[.025,.975]).tolist()})
    manifest = {'scope':'New exploratory rerun; all strains retained. One external study, not eleven independent studies. Per-strain intervals are unadjusted and do not establish subgroup causality. No historical aggregate has been replaced.',
                'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
                'training_readings':len(training),'calibration_readings':len(calibration),
                'evaluation_readings':len(observations),'strains':rows,
                'source_sha256':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path('tools/measure_external_panel.py'),Path(__file__).relative_to(Path.cwd()),Path('backend/amp/data/external_panels/apexgo_2026.json')]}}
    (root/'summary.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (root/'SHA256SUMS').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n' for p in sorted(root.iterdir())))
