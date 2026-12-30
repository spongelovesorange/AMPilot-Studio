"""Measurement, adaptation and decision: the observation-level half of this repository.

`amp.tools.predictor_training` fits one number per peptide. This package keeps the
measurement instead -- which organism and strain, in what unit, reported how, against which
detection bound, from which source -- and builds on it:

  endpoints     which endpoint a catalogue reading measures, for every reader of it
  observations  one row per reading, with the interval that reading established
  splits        partitions that isolate the sequence family and the study together
  censored      the likelihood of what was observed, and what one more reading is worth
  baselines     four treatments of the same readings, at the same capacity
  adaptation    what a few readings from an unfamiliar study say about the rest of it
  oracle        the historical readings, revealed one at a time against a budget
  policies      which measurement to take next, when the point is to decide
  replay        one study, one budget, one recommendation, scored on sealed readings
  service       the method as something a researcher in another laboratory can call
  claims        every number it emits, as an object that says what it is a number of
  selection     conformal selection with a false-discovery guarantee, and its conditions
  external      somebody else's panel, mostly censored, checked for overlap with ours
"""
