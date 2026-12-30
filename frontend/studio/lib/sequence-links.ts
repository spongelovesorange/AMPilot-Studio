export type SequenceVersionLinks = Record<string, { version: number; figure_id: string }>;

// The model sometimes writes a "sequence:" scheme prefix in front of a
// sequence link (pattern-matching the source:/document: link conventions it
// sees elsewhere), but no such scheme is ever registered by the app's own
// router -- the link is otherwise well-formed (a plain /#sequence/... path
// the router already handles), so this strips only the bogus prefix rather
// than leaving the whole link dead.
export function stripBogusSequenceScheme(text: string) {
  return text.replace(/\]\(sequence:(\/#sequence\/)/g, ']($1');
}

// A bare `[source:s_xxx]` is a reference the model wrote without link text, so
// Markdown leaves it as literal brackets and the researcher gets an identifier
// instead of something to click. The identifier is all there is to label it with,
// but a link to the source beats a string.
export function linkBareReferences(text: string, zh = true) {
  // The label goes INTO the answer being read, so it has to be in that answer's language.
  // 来源 and 文档 were hard-coded, so an English thread rendered "see [来源](source:s_...)"
  // -- two Chinese characters dropped into an otherwise English sentence, in the one word
  // the reader has to click. Markdown.vue already decides the language of the text it is
  // rendering; the default stays Chinese so a caller that cannot tell is unchanged.
  return text.replace(/(?<!\]\()\[(source:s_[a-f0-9]{12}|document:artifact_[a-f0-9]{20})\]/g,
    (_match, ref: string) => {
      const isSource = ref.startsWith('source:');
      return `[${zh ? (isSource ? '来源' : '文档') : (isSource ? 'source' : 'document')}](${ref})`;
    });
}

// The model also escapes the opening bracket of its own reference links now and
// then -- a live answer ended `\[Report title](document:artifact_...)`, and the
// Markdown parser read the escape literally, so a saved report arrived in the
// conversation as its own raw link text with the identifier on the next line.
// The escape is never meaningful in front of one of these schemes, so it goes.
const APP_SCHEMES = 'source|document|candidates|figure|sequence';
export function unescapeReferenceLinks(text: string) {
  return text.replace(new RegExp(`\\\\(!?\\[[^\\]\n]*\\]\\((?:${APP_SCHEMES}):[^)\\s]*\\))`, 'g'), '$1');
}

// Resolve only the main map identity verified by the backend against this
// research's immutable history. An edited preview must still contain that map.
export function pinDocumentSequenceLinks(text: string, threadId: string | undefined, versions: SequenceVersionLinks) {
  if (!threadId || !/^thread_[a-f0-9]{20}$/.test(threadId)) return text;
  const figures = new Set(Array.from(text.matchAll(/!\[[^\]]*\]\(figure:(research_[a-f0-9]{20})\)/g), m => m[1]));
  const links = new RegExp(`(?<!!)\\[([^\\]]*)\\]\\((/#sequence/${threadId}/(research_[a-f0-9]{20}))\\)`, 'g');
  return text.replace(links, (_, label, href, id) => {
    const saved = versions[id];
    if (saved && figures.has(saved.figure_id) && Number.isInteger(saved.version) && saved.version > 0) return `[${label}](${href}?version=${saved.version})`;
    const suffix = ' · current review; original version unspecified';
    return `[${label.endsWith(suffix) ? label : label + suffix}](${href})`;
  });
}
