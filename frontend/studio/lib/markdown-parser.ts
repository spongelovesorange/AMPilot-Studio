import { Marked } from 'marked';
import markedCjkFriendly from 'marked-cjk-friendly';

// A private parser keeps Chinese punctuation compatible with emphasis without
// rewriting source text, escapes, URLs or code. Sanitize its HTML before display.
const parser = new Marked(markedCjkFriendly(), { gfm: true, async: false });
export function parseResearchMarkdown(text: string): string {
  return parser.parse(text, { async: false }) as string;
}
