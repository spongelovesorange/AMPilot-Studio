"""Independently aggregate saved H2/H3 replays, validating paired identities first."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import random
import statistics


def finite_json(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: finite_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [finite_json(v) for v in value]
    return value


def paired(rows, high, low, metric, components, variant_key, draws=4000):
    arms = {}
    for arm in (high, low):
        selected = [r for r in rows if r[variant_key] == arm]
        identities = [(r['study'], r['seed']) for r in selected]
        if len(set(identities)) != len(identities):
            raise ValueError('duplicate study/seed identity')
        arms[arm] = dict(zip(identities, selected))
    if set(arms[high]) != set(arms[low]):
        raise ValueError('unmatched paired replays')
    per_study = defaultdict(list)
    for identity in sorted(arms[high]):
        per_study[identity[0]].append(arms[high][identity][metric] - arms[low][identity][metric])
    deltas = {study: statistics.mean(values) for study, values in per_study.items()}
    clusters = defaultdict(list)
    for study, delta in sorted(deltas.items()):
        clusters[components[study]].append(delta)
    blocks = list(clusters.values())
    rng = random.Random(97)
    samples = sorted(statistics.mean(x for _ in blocks for x in blocks[rng.randrange(len(blocks))])
                     for _ in range(draws))
    return {'contrast': f'{high} - {low}', 'metric': metric, 'mean': statistics.mean(deltas.values()),
            'component_ci95': [samples[int(.025*draws)], samples[int(.975*draws)]], 'bootstrap_draws': draws, 'studies': len(deltas),
            'components': len(blocks), 'paired_replays': len(arms[high])}


def summarize(directory):
    result = {'protocol': 'Means over studies after averaging seeds; component bootstrap, H2 4000 / H3 3000 draws, seed 97. Exploratory contrasts, no multiplicity correction.',
              'scope': 'Retrospective development-region reanalysis, not a new independent confirmation.'}
    for name in ('h2', 'h3'):
        path = directory / f'{name}-rows.json'
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        # Unused outcome fields are missing, not zero. Preserve strict, portable JSON.
        path.write_text(json.dumps(finite_json(data), indent=2, allow_nan=False) + '\n')
        rows = data['rows']
        contrasts = []
        if name == 'h2':
            assert len(rows) == 30 * 3 * 5 * 2
            for support in (1, 5):
                subset = [r for r in rows if r['support'] == support]
                for high, low in [('bayes_r1', 'plug_in_offset'), ('bayes_r2', 'bayes_r1'), ('bayes_r3', 'bayes_r1')]:
                    for metric in ('log_score', 'mae_log2', 'undetermined_share'):
                        contrasts.append(dict(paired(subset, high, low, metric, data['study_components'], 'variant'), support=support))
        else:
            assert len(rows) == 30 * 3 * 9
            assert all(r['kind'] == 'ranking' and r['pool'] == 'all' for r in rows)
            policies = sorted({r['policy'] for r in rows})
            means = {p: statistics.mean(r['loss_log2'] for r in rows if r['policy'] == p) for p in policies}
            result['h3_ranking'] = [{'policy': p, 'mean_loss': mean, 'rank': 1+sum(v < mean for v in means.values())}
                                    for p, mean in sorted(means.items(), key=lambda item: item[1])]
            for policy in policies:
                if policy != 'random':
                    contrasts.append(paired(rows, policy, 'random', 'loss_log2', data['study_components'], 'policy', draws=3000))
        result[name] = {'replays': len(rows), 'contrasts': contrasts}
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    (args.directory / 'summary.json').write_text(json.dumps(summarize(args.directory), indent=2, allow_nan=False) + '\n')
