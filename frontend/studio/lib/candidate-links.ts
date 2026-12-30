/**
 * The `candidates:` link scheme, which turns a saved peptide file into a table.
 *
 * The assistant writes `[label](candidates:file_<id>)`, optionally narrowed to
 * specific candidates with `#AMP-1,AMP-2`. Complete sequences are held locally and
 * never enter model context, so this is how a recommendation and the letters
 * somebody needs in order to order the peptides end up in the same place.
 */
export type CandidateBlock =
  | { kind: 'html'; html: string }
  | { kind: 'table'; attachmentId: string; candidateIds?: string[]; label?: string };

const FILE_ID = '(?:file|research)_[a-f0-9]{20}';
// Candidate IDs are generated locally; keep the character class narrow so a
// crafted fragment cannot smuggle anything into the request that reads them.
const CANDIDATE_ID = /^[A-Za-z0-9._-]{1,64}$/;
// The marker is alphanumeric with dashes, so it survives Markdown parsing and
// sanitizing unchanged and can be matched in the output string without parsing
// the DOM. The optional paragraph wrapper around it is consumed with it, so the
// prose either side keeps its own markup intact.
const MARKER = new RegExp(
  `(?:<p>\\s*)?AMPILOTCANDIDATES-([0-9a-f]*)-(${FILE_ID})-([A-Za-z0-9._,-]*)-END(?:\\s*</p>)?`, 'g');

/** Labels travel through the sanitizer as hex, so no markup can ride along inside one. */
export function encodeLabel(label: string) {
  return Array.from(new TextEncoder().encode(label.slice(0, 80)))
    .map(byte => byte.toString(16).padStart(2, '0')).join('');
}

export function decodeLabel(hex: string) {
  if (!hex || hex.length % 2) return undefined;
  const bytes = new Uint8Array(hex.length / 2);
  for (let index = 0; index < bytes.length; index++) bytes[index] = parseInt(hex.slice(index * 2, index * 2 + 2), 16);
  const label = new TextDecoder().decode(bytes).trim();
  return label || undefined;
}

/**
 * Rewrite `candidates:` links into markers before the Markdown is parsed.
 *
 * Each becomes its own paragraph, so the marker survives sanitizing as a single
 * recognizable node instead of an inline fragment glued to neighbouring prose.
 */
export function markCandidateLinks(markdown: string) {
  const pattern = new RegExp(`\\[([^\\]]*)\\]\\(candidates:(${FILE_ID})((?:#[^)\\s]*)?)\\)`, 'g');
  return markdown.replace(pattern, (_whole, label: string, attachmentId: string, fragment: string) => {
    const ids = fragment.slice(1).split(',').map(part => part.trim()).filter(part => CANDIDATE_ID.test(part));
    return `\n\nAMPILOTCANDIDATES-${encodeLabel(label.trim())}-${attachmentId}-${ids.slice(0, 64).join(',')}-END\n\n`;
  });
}

/**
 * Split sanitized HTML into prose and table blocks.
 *
 * Markers are read back out of the HTML rather than tracked in a parallel list:
 * the reading view splits one response into sections and renders each from its own
 * slice of that same string, so the marker has to carry its own meaning.
 */
export function candidateBlocks(html: string, threadId?: string): CandidateBlock[] {
  if (!threadId || !/^thread_[a-f0-9]{20}$/.test(threadId) || !html.includes('AMPILOTCANDIDATES-')) {
    return [{ kind: 'html', html }];
  }
  const blocks: CandidateBlock[] = [];
  let cursor = 0;
  MARKER.lastIndex = 0;
  for (const match of html.matchAll(MARKER)) {
    const before = html.slice(cursor, match.index);
    if (before.trim()) blocks.push({ kind: 'html', html: before });
    const ids = match[3].split(',').filter(part => CANDIDATE_ID.test(part));
    blocks.push({ kind: 'table', attachmentId: match[2], candidateIds: ids.length ? ids : undefined, label: decodeLabel(match[1]) });
    cursor = (match.index ?? 0) + match[0].length;
  }
  const rest = html.slice(cursor);
  if (rest.trim()) blocks.push({ kind: 'html', html: rest });
  return blocks.length ? blocks : [{ kind: 'html', html }];
}
