/* What a turn did, in one line.
 *
 * A run of tool calls reads better collapsed into plain language -- "Ran 4 commands, used a
 * tool" -- rather than listing them. The list is still there behind a chevron; what the
 * reader gets by default is a sentence they can skim.
 *
 * The same idea in this domain has to name the work, because "ran 12 tools" tells a
 * researcher nothing while "searched 4 times, read 6 sources, generated candidates" tells
 * them what the turn spent itself on. So tools are bucketed by what they did to the research,
 * and each bucket has its own verb.
 *
 * Buckets are ordered by how much they matter to the reader, and the line names at most three
 * of them: a summary that runs to five clauses is a list again.
 */

export type ActivityGroup = { name: string | null; kind: string; events: unknown[] };

/* Every tool, by what it did. A name not listed here falls into `worked`, which is honest --
 * the line says something happened without inventing a verb for it. */
const BUCKETS: [RegExp, string][] = [
  [/^(search_evidence|search_papers_online|search_sequence_references|clinical_precedent|compare_reference_peptide)$/, 'searched'],
  [/^(read_source|read_paper_full_text)$/, 'read'],
  [/^(read_document|read_research_item)$/, 'read_saved'],
  [/^prepare_candidates$/, 'generated'],
  [/^evaluate_candidates$/, 'evaluated'],
  [/^screen_candidates$/, 'screened'],
  [/^(design_expression_insert|preview_construct|open_sequence_map|import_sequence_reference|inspect_production_options|synthesis_order_form)$/, 'built'],
  [/^(review_formulation|inspect_measurements)$/, 'reviewed'],
  [/^(assemble_research_report|create_document|update_document|save_document)$/, 'wrote'],
  [/^(update_research_plan|propose_decision)$/, 'planned'],
  [/^ask_researcher$/, 'asked'],
];

const ORDER = ['generated', 'evaluated', 'screened', 'built', 'wrote', 'reviewed', 'read', 'read_saved', 'searched', 'asked', 'planned', 'worked'];

const PHRASE: Record<string, [(n: number) => string, (n: number) => string]> = {
  searched: [n => n > 1 ? `检索了 ${n} 次` : '检索了一次', n => `searched ${n} time${n > 1 ? 's' : ''}`],
  read: [n => n > 1 ? `读了 ${n} 篇来源` : '读了一篇来源', n => `read ${n} source${n > 1 ? 's' : ''}`],
  read_saved: [n => `查看了 ${n} 条已保存记录`, n => `read ${n} saved record${n > 1 ? 's' : ''}`],
  generated: [() => '生成了候选', () => 'generated candidates'],
  evaluated: [() => '评估了候选', () => 'evaluated candidates'],
  screened: [() => '筛选了候选', () => 'screened candidates'],
  built: [() => '做了构建与订购', () => 'worked on the construct and the order'],
  reviewed: [() => '做了制剂与实测评审', () => 'reviewed formulation and measurements'],
  wrote: [() => '写了文档', () => 'wrote the document'],
  planned: [() => '更新了研究计划', () => 'updated the plan'],
  asked: [() => '提了一个问题', () => 'asked a question'],
  worked: [n => n > 1 ? `做了 ${n} 步` : '做了一步', n => `took ${n} step${n > 1 ? 's' : ''}`],
};

/** Snapshots contain the entire thread's activity; a turn summary must not. */
export function activityForTask(groups: ActivityGroup[], taskId: string | undefined): ActivityGroup[] {
  if (!taskId) return [];
  return groups.map(group => ({ ...group, events: group.events.filter(event => (event as any).task_id === taskId) }))
    .filter(group => group.events.length > 0);
}

function bucket(name: string | null): string {
  if (!name) return 'worked';
  for (const [pattern, key] of BUCKETS) if (pattern.test(name)) return key;
  return 'worked';
}

/** One skimmable sentence for a finished turn, or '' when there is nothing to summarise. */
export function activitySummary(groups: ActivityGroup[], zh: boolean): string {
  const counts = new Map<string, number>();
  // A call that failed did not do the work, so it does not count towards "searched 4 times".
  // It used to, which is how a turn whose searches all failed still reported searching.
  let faults = 0;
  for (const group of groups) {
    // engine.started is not work; it is the turn talking about itself.
    if (group.kind === 'tool.failed') {
      // Only a step that broke. A guard redirecting the agent, or a call that succeeded on
      // the retry, is not something to report as a failure -- and an event recorded before
      // the flag existed says nothing either way, so it is not counted.
      faults += group.events.filter(event => (event as any).data?.guidance === false).length;
      continue;
    }
    if (group.kind !== 'tool.completed') continue;
    const key = bucket(group.name);
    counts.set(key, (counts.get(key) || 0) + group.events.length);
  }
  if (!counts.size) return '';
  const named = ORDER.filter(key => counts.has(key)).slice(0, 3)
    .map(key => PHRASE[key][zh ? 0 : 1](counts.get(key)!));
  const rest = counts.size - named.length;
  const tail = rest > 0 ? (zh ? `，还有 ${rest} 类` : `, and ${rest} more`) : '';
  // Said in the summary rather than only inside the list, which is where the products this
  // follows put it: "ran 3 commands (1 failed)".
  const failed = faults > 0 ? (zh ? `（${faults} 处未成功）` : ` (${faults} failed)`) : '';
  return (zh ? named.join('，') : named.join(', ')) + tail + failed;
}

/** The summary split at its first clause, so the leading verb can carry the accent and the
 * rest of the sentence can stay quiet: the verb carries the colour, the count does not. */
export function activityParts(groups: ActivityGroup[], zh: boolean): { lead: string; rest: string } {
  const line = activitySummary(groups, zh);
  if (!line) return { lead: '', rest: '' };
  const cut = zh ? line.indexOf('\uff0c') : line.indexOf(', ');
  if (cut < 0) return { lead: line, rest: '' };
  return { lead: line.slice(0, cut), rest: line.slice(cut) };
}
