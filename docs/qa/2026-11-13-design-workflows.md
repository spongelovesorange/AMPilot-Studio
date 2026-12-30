# Design workflow QA — 2026-11-13

This round used an isolated guest runtime, real model requests, and the native
in-app browser. Test sessions were kept separate from production research.
The Browser plugin was unavailable in the plugin catalog.

## Completed coverage

- Ordinary English capability question: answered directly, with no design intake
  card, scientific output, or automatic model substitution.
- Chemical route: confirmed a six-candidate brief, compared the saved evaluation,
  selected two parents, chose the molecular form, and closed the scope with a
  synthesis handoff report. Surface activation and tethered variants stayed open.
- Recombinant route: confirmed a six-candidate brief, selected two candidates,
  reviewed a provisional formulation, chose an existing reference architecture,
  and produced two candidate-specific DNA records plus an illustrated report. The expected released products
  retain a junction scar; they are not the unmodified parent peptides.
- Literature route: compared two reference agents without generating sequences,
  then revised the same report for a changed use case. Indirect evidence stayed
  labelled, and the unsupported lead recommendation was withdrawn.
- Browser interaction: unchecked deliverables survive refresh; declining all
  deliverables runs no design tools; answered cards describe the actual scope;
  queued work is visibly distinguished from running work.
- Guest recovery: browser-local research restored after a test-server restart.
- Small-screen research history: opened, searched and selected at 390 × 844.
  The tested page had no horizontal document overflow or console errors.
- Public example: chemical and plasmid visuals are inline in the conversation;
  navigation retains the user/agent exchanges.
- Exported literature report: desktop and mobile table layout inspected; no
  Chinese text or horizontal page overflow in the English report.

## Bugs corrected

- A promised question could be published with no answerable card.
- Importing a reference backbone could end a production step before a real
  candidate construct or a consequential choice was delivered.
- Checkbox edits could disappear on reload, and an answered card could describe
  the original scope instead of the scope actually approved.
- A question could retain provisional scientific claims after the visible answer
  had been corrected by claim review.
- Generic words such as “candidates”, “peptide” and “bacteriocin” could be matched
  to organism or named-reference records. Explicit expression-host mentions could
  be mistaken for assay targets.
- The fallback shortlist ignored a requested two-candidate panel and privileged
  the ratio of two model predictions. It now offers a revisable descriptor
  comparison panel with the requested count.
- Generator and evaluation charge/hydrophobicity definitions were not explained
  together, making valid results look like violated constraints.
- File-linked designed plasmid maps lost their verified parent association. They
  now recheck the original parent file, show the expected scar, and distinguish a
  translated coding fragment from a complete protein initiation boundary.
- Ordinary “call” text could match CaLL, and stripped mutation annotations could
  substitute a variant for its parent reference. These now remain distinct.
- Chemical reports could contain only a text-arrow diagram. Assembled chemical
  handoffs now include a saved, exportable SVG workflow. Raw SVG pasted into
  Markdown is rejected with a repair instruction instead of becoming a code wall.
- Exported contents links now have a continuous click target across wrapped text;
  nested contents no longer create additional narrow columns.

## Automated verification

- Backend: 1,485 tests passed. One existing Starlette/AnyIO deprecation warning.
- Frontend: 179 tests passed; Vue/TypeScript typecheck passed.
- Production frontend build passed with the existing chunk-size advisory.

## Limits

These checks establish application behavior, not experimental efficacy, safety,
food-contact compliance, expression yield or successful peptide recovery.
Model latency and availability remain dependent on the configured API provider.
Literature revisions retain the normal researcher-review status; an agent rewrite
does not count as the researcher's approval of changed scientific context.
