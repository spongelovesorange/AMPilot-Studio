/** Which assay rows to show before the researcher asks for the rest.
 *
 * Eight rows arrived at once, unrequested, in front of someone who had never run the assay
 * and had just asked about something else. That is about where working memory gives out. The
 * rows that decide whether the number means anything at all are shown; the ones that shift a
 * number already being read correctly wait.
 *
 * A card saved before rows carried this flag has none of them, and showing nothing would be
 * worse than showing eight, so an unflagged card falls back to all of its rows.
 */
type Row = Record<string, any>;

export function visibleAssayConditions(conditions: Row[], showAll = false): Row[] {
  const rows = conditions || [];
  if (showAll) return rows;
  const decisive = rows.filter(row => row.decisive);
  return decisive.length ? decisive : rows;
}

export function deferredAssayCount(conditions: Row[], showAll = false): number {
  return (conditions || []).length - visibleAssayConditions(conditions, showAll).length;
}


/** The headline for the card, counting the rows it is actually showing.
 *
 * The saved headline counts every row, because the report prints every row. The card shows the
 * decisive ones, so it read "常规药敏测试有 8 处会让阳离子肽得到错误的数" above three of them, and a
 * reader checking that number against what was in front of them found it did not match. Once the
 * rest are expanded the saved sentence is right again and is used.
 */
export function assayCardHeadline(card: Row, zh: boolean, showAll = false): string {
  const saved = String((zh ? card?.headline_zh : card?.headline_en) || '');
  const rows = card?.conditions || [];
  const shown = visibleAssayConditions(rows, showAll).length;
  if (showAll || deferredAssayCount(rows) === 0) return saved;
  return zh
    ? `常规药敏测试里，这 ${shown} 处最容易让阳离子肽得出错误的数。每一条写的是常规怎么做、对肽要改成什么；展开可以看不改的后果。`
    : `${shown} places in routine susceptibility testing where a cationic peptide gets the wrong number. Each says what is usual and what to change it to; open one for what leaving it costs.`;
}

/** Older and current card templates append an unconditional assertion of
 * consent. Omit only these fixed suffixes in the UI, preserving the saved text. */
const decisionSuffixes = [
  ' You have a chosen candidate and a settled route, so for the next numbers to mean anything these have to change first.',
  ' They are here now because a candidate is chosen and this is heading for a bench.',
  '现在你已经选定候选、也定了做法，接下来测出来的数要算数，就得先把下面这几条改掉。',
  '现在给出来，是因为你已经选定候选、准备往实验走了。',
];
export function cardContext(card: Row, zh: boolean): string {
  const text = String((zh ? card.provenance_zh : card.provenance_en) || '').trimEnd();
  const suffix = decisionSuffixes.find(value => text.endsWith(value));
  return suffix ? text.slice(0, -suffix.length) : text;
}
