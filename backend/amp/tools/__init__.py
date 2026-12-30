"""Sequence descriptors, trained-model access and the predictor training pipeline.

Every sibling package under `amp/` carried one of these and this one did not, so
`[tool.setuptools.packages.find]` skipped `amp.tools` entirely: `pip install .` produced a
wheel without the sixteen modules that hold the descriptors, the model cards and the
regressor training code. Tests never caught it because pyproject puts `backend` on
`pythonpath`, which finds the directory with or without this file -- an installed copy is
the only thing that does not.
"""
