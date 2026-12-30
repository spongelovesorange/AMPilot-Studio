# Response recovery checks · 2026-12-23

## Reproduction and limits

In a deterministic stream test, both configured routes stopped at the first length
finish even when a valid next response was ready. The old effort check excluded
these routes. A separate replay with more than 100 events lost the original step.
A transport EOF could also commit complete-looking tool arguments without a finish
reason. These failures require different checks.

The compatible runtime now discards truncated output and admits at most one
automatic reply recovery per turn on either route. It keeps the selected model,
sends no reasoning-effort parameter to these routes, and requests 16,384 tokens
normally and 24,576 on recovery. Short live requests accepted both limits.
The gateway may report more tokens than a very small requested cap. Usage and
model names below are provider reports. The probes establish neither the upstream
implementation nor a guaranteed output capacity.

The shared budget covers up to 32 physical requests, including hedges and private
reviews, 8 MiB of serialized requests, and 524,288 requested output tokens.
The turn deadline is 20 minutes and the reply recovery window is at most four
minutes. A synchronous tool already running can outlive the deadline. These
admission limits bound retry exposure without predicting an invoice. Manual
Retry starts a new turn subject to account limits.

## Synthetic live probes

A fresh reading-club memo in each isolated database exercised the compatible
engine, a single document save, and a separate review. The harness forced a
128-token limit on the first request to obtain a real length finish. The
remaining calls used the deployed gateway configuration. Each run produced one
version and one final answer. The table records prompt / completion tokens and
elapsed wall time including review.

| Route | Forced length | Recovery and save | Final answer | Private review | Seconds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Sonnet 5.5 | 486 / 128 | 623 / 3,400 | 1,068 / 61 | 4,558 / 662 | 50.352 |
| GPT-6.1 Sol | 209 / 128 | 291 / 488 | 648 / 19 | 2,811 / 12 | 18.856 |

A 170-row fictional timetable shrank from 134,938 to 33,907 UTF-8 bytes.
The first positional lookup format failed an exact-match check on Sonnet even
though the JSON was reversible. After naming references and retaining local
source and version fields, both models returned all requested values in three
sampled rows, including the weekday restriction. Sonnet took 6.201 seconds
(17,079 / 454 tokens) and Sol took 3.366 seconds (11,257 / 99), one call each.
This sample cannot establish accuracy for other tables.

## Regression coverage

- The isolated backend selection passed 405 checks in 30.16 seconds. One check
  requiring a local catalogue was skipped. The frontend passed 211 checks,
  type checking and a production build.
- Both model labels were exercised with scripted normal, length, partial JSON,
  invalid batch, dropped stream, exhausted retry, and restart cases. The store
  checks include an interruption after a commit and before a delivery receipt,
  a second restart while queued, protected user edits, and retained decisions.
- Browser checks covered English desktop and Chinese mobile Retry, reloading
  with a different browser preference, and explicitly choosing a new model.
  A local responder kept these checks deterministic.
- Reuse requires evidence of a matching current version within the retry chain.
  A receipt alone cannot establish that a whole request is complete. A partial
  model stream cannot serve as a section checkpoint. These checks cover runtime
  behavior and synthetic documents only. Full domain workflows remain unverified.
