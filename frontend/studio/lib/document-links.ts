const artifactPattern = /^artifact_[a-f0-9]{20}$/;
const threadPattern = /^thread_[a-f0-9]{20}$/;

export function documentIdFromLink(href: string, threadId?: string): string | null {
  const match = href.match(/^#?document:(artifact_[a-f0-9]{20})$/);
  if (match) return match[1];
  // A document link rendered inside a message names its own research, so that
  // reloading on it, opening it in a new tab, or pasting it to a colleague lands on
  // the document rather than the chat. Only the open research's own links are
  // handled here; one naming another research is left to the router to navigate.
  const scoped = href.match(/^#document\/(thread_[a-f0-9]{20})\/(artifact_[a-f0-9]{20})$/);
  return scoped && threadId && threadPattern.test(threadId) && scoped[1] === threadId ? scoped[2] : null;
}

export function documentIdFromExport(href: string, threadId: string | undefined, origin: string): string | null {
  if (!threadId || !threadPattern.test(threadId)) return null;
  // Existing exports keep their own action. This only identifies when a
  // separate, explicit workspace-editor link can be offered next to one.
  if (!href.startsWith('/') && !/^https?:\/\//.test(href)) return null;
  let url: URL;
  try { url = new URL(href, origin); } catch { return null; }
  if (url.origin !== origin || url.username || url.password || url.hash) return null;
  const match = url.pathname.match(/^\/api\/studio\/threads\/(thread_[a-f0-9]{20})\/documents\/(artifact_[a-f0-9]{20})\/export$/);
  return match && match[1] === threadId ? match[2] : null;
}

export function currentDocument<T extends { id: string; kind?: string }>(id: string, documents: T[]): T | undefined {
  return artifactPattern.test(id) ? documents.find(doc => doc.id === id && doc.kind === 'document') : undefined;
}


export function sourceIdFromLink(href: string, threadId?: string): string | null {
  const match = href.match(/^#?source:(s_[a-f0-9]{12})$/);
  if (match) return match[1];
  // The same fix the document link needed: a citation in an answer is worth sending to
  // a colleague, and a bare #source: fragment names no research, so opening it in a new
  // tab or reloading on it landed on the chat.
  const scoped = href.match(/^#source\/(thread_[a-f0-9]{20})\/(s_[a-f0-9]{12})$/);
  return scoped && threadId && threadPattern.test(threadId) && scoped[1] === threadId ? scoped[2] : null;
}
