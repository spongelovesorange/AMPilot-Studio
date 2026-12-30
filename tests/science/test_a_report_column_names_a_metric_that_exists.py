"""A renamed metric silently removes its column from every report.

478e5ab renamed boman_binding_proxy to boman_index and left the report's column list
behind. _multi_axis_section drops a column whose key has no values, so nothing went red:
the serum-protein-binding axis simply stopped appearing in the comparison table -- the one
axis SKILL.md tells the agent to raise unprompted once a candidate passes 2.48.

The pairing is what matters, so it is checked directly rather than through a rendered
report, which would pass on a fixture that happens to carry neither.
"""
import inspect
import re

import studio.descriptors as descriptors
from studio.reports import _PROFILE_COLUMNS


def emitted_metric_names():
    return set(re.findall(r'metric\(\s*"([a-z0-9_]+)"', inspect.getsource(descriptors)))


def test_every_comparison_column_names_a_metric_the_profile_emits():
    emitted = emitted_metric_names()
    orphans = [key for key, *_ in _PROFILE_COLUMNS if key not in emitted]
    assert not orphans, f"these columns can never fill: {orphans}"


def test_the_boman_column_is_the_one_the_profile_writes():
    """Named on its own because it is the column that went missing, and because the
    renamed key still sits in two old test fixtures where it looks alive."""
    assert "boman_index" in emitted_metric_names()
    assert "boman_index" in [key for key, *_ in _PROFILE_COLUMNS]
    assert "boman_binding_proxy" not in [key for key, *_ in _PROFILE_COLUMNS]
