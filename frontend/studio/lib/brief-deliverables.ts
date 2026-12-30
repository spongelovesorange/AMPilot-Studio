// What a design brief promises, split into what this run returns and what waits.
//
// A live first-round brief listed the plasmid construct map under 交付 -- what you get
// back -- to a researcher whose opening message was "走 E. coli 重组表达". They read the
// card and said 我这一轮拿不到质粒构建图吧. They were right: a construct is built for one
// peptide and a formulation is developed for one peptide, so both wait on a candidate
// being chosen, and choosing one is a later turn than the batch that produces it.
//
// The waiting ones stay on the card under their own heading rather than moving to
// "这轮不含", which means "you did not ask for these" and invites the researcher to ask.

export const ALL_DELIVERABLES = ['candidates', 'evaluation', 'formulation', 'interactive_map',
                                 'experiment_plan', 'illustrated_report'];

/** Deliverables the researcher did not ask for at all. */
export function excludedDeliverables(list: unknown): string[] {
  if (!Array.isArray(list)) return [];
  return ALL_DELIVERABLES.filter(item => !list.includes(item));
}

/** Of what they asked for, the part this run actually returns. */
export function thisRound(brief: Record<string, any> | null | undefined): string[] {
  const asked = Array.isArray(brief?.deliverables) ? brief!.deliverables : [];
  const later = Array.isArray(brief?.later_rounds) ? brief!.later_rounds : [];
  return asked.filter((item: string) => !later.includes(item));
}
