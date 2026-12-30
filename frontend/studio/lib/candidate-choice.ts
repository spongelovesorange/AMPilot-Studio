// Which open card, if any, a click on 就用这几条继续 should be recorded against.
//
// The candidate table's button composes a sentence naming the picked IDs, and that sentence
// has to land somewhere. If a card is up asking which candidates to take forward, the answer
// belongs to that card, so the choice is recorded against the question rather than arriving
// as loose prose. Otherwise it belongs in the composer, where the researcher can add a reason
// before sending.
//
// It used to take ANY card on the latest task. A researcher picked AMP-7e86dc-013 while the
// production-route card was up -- 化学合成还是重组表达，three options -- and the shortlist
// sentence was submitted as the answer to THAT question. The route went to answered without
// naming a route, the run read it as settled, and the handoff and the order form both went
// out as 化学合成. They reported being defaulted into a route they never picked. The same
// sentence was then not counted as a shortlist either, because it was sitting in the route
// card's response, so the formulation stage went on waiting for a choice that had been made.
//
// Structured, not wording, which is the rule the backend guards already follow: a card that
// is asking which candidates says so by naming candidate IDs in its own options. The card
// writes those IDs itself, precisely so the answer records which ones.

/** A candidate ID as the backend mints them, matched exactly. */
const CANDIDATE_ID = /\bAMP-[0-9a-f]{6}-\d{3}\b/;

type Option = { label?: unknown; description?: unknown };
type Card = {
  id?: unknown;
  task_id?: unknown;
  status?: unknown;
  payload?: { options?: unknown } | null;
};

/** Whether this card is asking the researcher which candidates to take forward. */
export function asksWhichCandidates(card: Card | null | undefined): boolean {
  const options = (card?.payload?.options ?? []) as Option[];
  if (!Array.isArray(options)) return false;
  return options.some(option =>
    CANDIDATE_ID.test(String(option?.label ?? '') + ' ' + String(option?.description ?? '')));
}

/**
 * The card a shortlist click answers, or undefined when it belongs in the composer.
 *
 * Open, on the turn in hand, and about candidates -- all three. An answered card is not a
 * channel, and a card about something else is the bug this exists for.
 */
export function theCardAShortlistAnswers<T extends Card>(
  cards: readonly T[] | null | undefined,
  taskId: unknown,
): T | undefined {
  if (!Array.isArray(cards) || !taskId) return undefined;
  return cards.find(card =>
    card?.task_id === taskId && card?.status !== 'answered' && asksWhichCandidates(card));
}
