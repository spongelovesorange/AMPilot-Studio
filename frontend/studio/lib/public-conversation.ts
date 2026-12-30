import { publicExamples } from './public-examples.ts';
export type PublicLink = { kind: 'source' | 'document' | 'candidates' | 'sequence' | 'research' | 'file'; id: string }
  | { kind: 'external'; url: string } | { kind: 'none' };

/** Shared examples resolve only within their exported data, never private APIs. */
export function publicConversationLink(href: string): PublicLink {
  const raw = href.trim();
  const source = raw.match(/(?:source:|#source\/[^/]+\/)(s_[a-f0-9]{12})/);
  if (source) return { kind: 'source', id: source[1] };
  const doc = raw.match(/(?:document:|#document\/[^/]+\/|\/documents\/)(artifact_[a-f0-9]{20})/);
  if (doc) return { kind: 'document', id: doc[1] };
  const candidates = raw.match(/candidates:((?:file)_[a-f0-9]{20})/);
  if (candidates) return { kind: 'candidates', id: candidates[1] };
  const sequence = raw.match(/#sequence\/[^/]+\/((?:file|research)_[a-f0-9]{20})/);
  if (sequence) return { kind: 'sequence', id: sequence[1] };
  const file = raw.match(/\/api\/studio\/threads\/[^/]+\/files\/(file_[a-f0-9]{20})\/download/);
  if (file) return { kind: 'file', id: file[1] };
  const research = raw.match(/(?:research:|figure:|#research\/[^/]+\/)(research_[a-f0-9]{20})/);
  if (research) return { kind: 'research', id: research[1] };
  if (/^https?:\/\//i.test(raw) && !/^https?:\/\/ampilotlab\.com\/(?:api|#)/i.test(raw)) return { kind: 'external', url: raw };
  const asset = raw.match(/^\/public\/examples\/([a-z0-9-]+)\/(?:figures\/)?[\w-]+\.[\w]+(?:#[\w-]+)?$/);
  if (asset && publicExamples.some(item => item.id === asset[1])) return { kind: 'external', url: raw };
  return { kind: 'none' };
}

export function activityLabel(name: string): string {
  const names: Record<string, string> = {
    search_papers_online: 'Search the literature', search_evidence: 'Search the evidence library',
    read_source: 'Read a source', read_paper_full_text: 'Read the full paper',
    ask_researcher: 'Ask the researcher', update_research_plan: 'Update the research plan',
    prepare_candidates: 'Generate candidate peptides', profile_attachment_sequences: 'Evaluate the candidates',
    read_research_item: 'Review saved analysis', review_formulation: 'Evaluate the formulation',
    synthesis_order_form: 'Prepare the synthesis specification', search_sequence_references: 'Find a reference backbone',
    import_sequence_reference: 'Import the reference sequence', design_expression_insert: 'Design the recombinant insert',
    open_sequence_map: 'Open the plasmid map', create_document: 'Save a document', update_document: 'Update the document',
    read_document: 'Read the saved document', assemble_research_report: 'Assemble the illustrated report',
  };
  return names[name] || name.replaceAll('_', ' ');
}
