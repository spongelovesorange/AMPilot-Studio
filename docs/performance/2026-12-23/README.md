# Response latency and quality checks — 2026-12-23

The tested changes remove avoidable prompt and UI work and repair a missing
scientific-review trigger. They do **not** guarantee scientific correctness or
make every research turn faster. This suite used the existing provider's
`claude-sonnet-5-5` and `gpt-6.1-sol` identifiers; it does not independently verify
the provider's underlying model implementation.

## Scope and method

- 46 synthetic StudioRunner turns and 20 standalone review calls, **84 physical
  API calls** in total, including intermediate versions that exposed defects.
- Real configured provider, selected model, tool loop, review and document save;
  isolated temporary stores, no modification of production research.
- English and Chinese introductions, a conceptual explanation, three-turn
  interpretation/document conversations, and seeded evidence-review cases.
- Conversation prompts were repeated unchanged. No corrective developer prompts
  or extra user instructions were inserted into the conversations.
- Existing reasoning settings and bounded completion budgets were retained.
  No model fallback was used. Final conversation and greeting calls were serial.
- A proposed bulk replay of private research was blocked before execution and
  replaced with synthetic cases. This suite exported no private research.

This was **not** an end-to-end test of candidate generation, recombinant
construction, plasmid maps, laboratory protocols, every export, or every browser
flow. Timings measure completed turns, not time to first visible token.

## Changes and observed effects

### Plain introductions

A fresh, exact greeting/capability request previously carried the full research
instructions and tool menu. The compact introduction context applies only to a
single allowlisted request without saved research, attachments or project notes.
Scientific and compound requests retain the normal context.

The final four greeting checks completed in **4.238–6.396 seconds**, one model
call each, with no question cards, generated research or tools. The four matching
baseline greetings took 6.519–8.780 seconds. Request bodies fell from approximately
154,500 characters to approximately 1,700 characters. This is prompt-size
reduction, not a proportional latency or cost claim.

Intermediate repetitions exposed an additional model call when an ordinary
closing invitation was mistaken for a missing research-choice card. The fix
distinguishes a generic invitation from real choices within the narrowly scoped
fresh introduction. Regression tests retain card checks for maximum charge,
target-organism and migration-limit questions. The unpublished draft of the
historical failing repetition was not recovered; the deterministic trigger and
boundaries were reproduced separately.

### Evidence-packet compaction

Exact repeated prediction metadata and same-document source passages are stored
once and referenced. Candidate-specific values, differing fields, model/version
identity, limitations and provenance remain intact. Round-trip, idempotence and
provider-wiring tests check this. The original context still feeds deterministic
checks.

One wholly synthetic large fixture contained 16 candidates, seven fictional
model rows per candidate, source excerpts, three seeded contradictions and clean
bounded claims. Each model/format was run twice:

| Provider model ID | Original median | Compact median | Seeded issues detected |
|---|---:|---:|---|
| `gpt-6.1-sol` | 9.871 s | 8.839 s | All three in all four calls |
| `claude-sonnet-5-5` | 28.579 s | 14.605 s | All three in all four calls |

No extra or unanchored findings were found in these eight calls. Prompt-token
counts fell from 91,947 to 20,712 for sol and from 147,525 to 36,863 for Sonnet in
this fixture. Cache state, stochastic output and the very small sample prevent
a production-wide speed estimate.

A separate four-case suite per model covered numeric transcription, cross-source
attribution, predictions presented as measurements and a clean bounded proposal.
Both models detected all three seeded error cases and passed the clean case.
These selected cases do not estimate general sensitivity or false-positive rates.

### User-supplied measurements

The normal conversation test uncovered a real coverage gap: short interpretations
of user-supplied measurements could escape review when no research tool, source
citation or saved candidate was present. One answer incorrectly said that the
whole-coupon count ratio stayed fixed when coupon areas differed.

The new routing heuristic uses the same last-six-user-message evidence window as
the reviewer. Recognizable scientific measurements and substantive comparisons
or conclusions now trigger the existing review, including short safety claims.
Greetings, receipts and ordinary numerical chat stay on the fast path. It is a
routing heuristic, not a scientific classifier. Older evidence outside the
window, unextracted attachments and unusual measurement descriptions remain
coverage limitations.

General review instructions also distinguish missing uncertainty estimates from
evidence that variation dominates, and preserve measurements actually supplied
by the user. This adds scrutiny and sometimes latency:

| Model | Three turns before | Three turns after | Review time after |
|---|---:|---:|---:|
| `gpt-6.1-sol` | 33.714 s | 40.151 s | 12.077 s |
| `claude-sonnet-5-5` | 73.223 s | 123.527 s | 82.948 s |

All 12 conversation turns completed and both versions saved English summaries.
The final run had no timeouts, extra question cards, tool errors, fallback,
fabricated citations, candidate generation or laboratory protocols. A small
supports/支持 routing amendment landed during the final run; it did not change
the fixed prompts' routing. This was not a frozen-build causal A/B experiment.

The manual audit found **remaining defects**, despite review:

- Sonnet correctly calculated approximately 6.3-fold but labeled a 0.8 log10
  difference as being on the linear scale. Its review passed this wording.
- Sonnet unnecessarily conditioned an already area-normalized density ratio on
  equal coupon areas. Its saved summary also used “no variance” where “variance
  cannot be estimated” was more precise.
- Four direct review checks caught the earlier unsupported uncertainty-dominance
  claim and whole-coupon ratio error and passed two clean controls. The separate
  denial of a supplied viability readout was still missed.
- No concrete numeric or attribution error was found in sol's final conversation
  and document by this manual audit. That is a result for one synthetic case,
  not a general model-quality guarantee.

The original whole-coupon ratio error was not repeated in the final conversation.
Document review corrected invented organism/time-point details. These improvements
and the remaining misses are both retained in the evidence files.

### Frontend work

Snapshot refreshes are coalesced and serialized, with a trailing refresh after a
burst and invalidation when changing views. Interactive sequence frames mount
after streaming finishes, avoiding repeated iframe loads while preserving links.
These changes reduce client work; they do not accelerate provider generation.

## Validation and release

The final combined backend regression run passed **330 tests** covering
introductions, supplied measurements, compaction, input cards, model choice,
reasoning controls, review resilience, attribution, recovery, formulation,
candidate comparisons and publication. Frontend tests, type checking and browser
fixtures passed in the preceding implementation stage; the final frontend build
also passed. `git diff --check` was clean.

See `receipt.json` for deployment status. Raw private research, credentials and
provider reasoning content are not included in this evidence directory. JSON
files here contain synthetic prompts, timing/usage aggregates and explicit
quality findings. A review verdict means no issue was flagged, not experimental
validation or scientific certification.
