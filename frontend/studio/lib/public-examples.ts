/** Only deliberately published, read-only demonstrations belong here. */
export const publicExamples = [
  { id: 'milk-spoilage', title: 'Chilled milk · spoilage control', description: '7 turns · GPT-6.1 Sol · full 12-step run', keywords: 'pasteurised whole milk dairy pseudomonas fluorescens refrigerated synthesis handoff complete', opening: 'I want to design an antimicrobial peptide that targets food spoilage bacteria. Could you help me with that?' },
  { id: 'coating-wash', title: 'Dry-food coating · wash durability', description: '7 turns · GPT-6.1 Sol · chemical synthesis', keywords: 'polypropylene coating hand washing dry food synthesis complete', opening: 'Design a research-only antimicrobial coating for reusable polypropylene food containers holding dry, low-moisture food. Compare four short peptides with a C-terminal amide, help me choose two for chemical synthesis, and save an English illustrated report showing the coating options, synthesis route and evidence limits.' },
  { id: 'coating-routes', title: 'Dry-food coating · route comparison', description: '5 turns · Claude Sonnet 5.5 · chemical synthesis', keywords: 'polypropylene coating formulation synthesis complete', opening: 'Design a research-only antimicrobial coating for reusable polypropylene food containers holding dry, low-moisture food. Compare four short peptides with a C-terminal amide, help me choose two for chemical synthesis, and save an English illustrated report showing the coating options, synthesis route and evidence limits.' },
  { id: 'magainin-sumo', title: 'Magainin 2 · SUMO plan', description: 'Recombinant planning · reference map', keywords: 'ecoli e. coli fusion tag protein recombinant sol', opening: 'Help me plan recombinant production of magainin 2 in E. coli for a materials research study. Compare suitable fusion-tag strategies, help me choose one, and save an English illustrated report with a plasmid map, the main evidence and unresolved decisions.' },
  { id: 'nisin-lysozyme', title: 'Nisin vs lysozyme', description: 'Literature comparison · revised use', keywords: 'dry crackers cheese food packaging evidence sol', opening: 'Compare nisin and lysozyme for a packaging film for chilled cheese. Save a concise English report with a comparison table, source links, evidence limits and open questions. I only want a literature-based feasibility comparison, not new peptide sequences.' },
  { id: 'cheese-film', title: 'Cheese film · two routes', description: 'Chemical + recombinant design', keywords: 'food film plasmid synthesis complete', opening: 'Help me design an antimicrobial peptide–based packaging film for chilled fresh cheese. Compare chemical synthesis and recombinant production, and recommend a practical film design with a clear validation plan.' },
] as const;

export function sharedResearchId(hash: string) {
  const id = hash.match(/^#shared\/([a-z0-9-]+)(?:\?[^#]*)?$/)?.[1];
  return id && publicExamples.some(item => item.id === id) ? id : '';
}

export function findPublicExamples(query = '') {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  return publicExamples.filter(example => words.every(word => `${example.title} ${example.description} ${example.keywords}`.toLowerCase().includes(word)));
}

/** The question that actually started a published conversation.
 *
 * Offered to a visitor as the opening of THEIR OWN research, in their own live workspace --
 * never sent for them. Reading a finished run and then landing on a blank page lost the
 * thread; this carries the subject across and they edit it from there.
 */
export function openingQuestion(id: string) {
  return publicExamples.find(item => item.id === id)?.opening || '';
}

/** `#new?from=<published id>`, the standalone viewer's way back into a live workspace. */
export function openingFromRoute(hash: string) {
  const id = hash.match(/^#new\?from=([a-z0-9-]+)$/)?.[1];
  return id ? openingQuestion(id) : '';
}
