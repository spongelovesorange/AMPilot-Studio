export type FeedbackDraft = {
  category: 'problem' | 'research_quality' | 'idea'; title: string; text: string;
  replyEmail: string; includeContext: boolean; threadId: string;
};
export type FeedbackContext = { page: 'research' | 'measurement_planning'; model: string; language: 'en' | 'zh' };
export type FeedbackPayload = { category: string; title: string; text: string; reply_email: string; thread_id: string | null; context: FeedbackContext | null };
export type FeedbackAttempt = { signature: string; clientId: string };
export type FeedbackReceipt = { id: string; created: number; saved: true };
export const blankFeedback = (): FeedbackDraft => ({ category:'problem', title:'', text:'', replyEmail:'', includeContext:false, threadId:'' });
export function feedbackIssues(draft: FeedbackDraft) {
  return {
    title: !draft.title.trim() || draft.title.length > 140,
    text: draft.text.trim().length < 5 || draft.text.length > 5000,
    email: !!draft.replyEmail.trim() && (draft.replyEmail.trim().length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(draft.replyEmail.trim())),
  };
}
export function feedbackPayload(draft: FeedbackDraft, context: FeedbackContext, currentThread: string): FeedbackPayload {
  return { category:draft.category, title:draft.title.trim(), text:draft.text.trim(), reply_email:draft.replyEmail.trim(),
    thread_id:draft.threadId && draft.threadId === currentThread ? draft.threadId : null,
    context:draft.includeContext ? { page:context.page, model:context.model, language:context.language } : null };
}
export function feedbackAttempt(payload: FeedbackPayload, previous: FeedbackAttempt | null, newId = () => crypto.randomUUID()): FeedbackAttempt {
  const signature = JSON.stringify(payload);
  return previous?.signature === signature ? previous : {signature, clientId:newId()};
}
export class FeedbackError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.status = status; }
}
/** A lost response is ambiguous. Retries reuse client_id, and only a real receipt clears a draft. */
export async function submitFeedback(payload: FeedbackPayload, attempt: FeedbackAttempt, options: {
  fetcher?: typeof fetch; timeoutMs?: number; signal?: AbortSignal;
} = {}): Promise<FeedbackReceipt> {
  const controller = new AbortController();
  const abort = () => controller.abort();
  options.signal?.addEventListener('abort', abort, {once:true});
  if (options.signal?.aborted) abort();
  const timer = setTimeout(abort, options.timeoutMs ?? 25000);
  try {
    const response = await (options.fetcher || fetch)('/api/studio/feedback', {
      method:'POST', headers:{'Content-Type':'application/json','X-AMPilot-Client':'studio'},
      body:JSON.stringify({...payload, client_id:attempt.clientId}), signal:controller.signal,
    });
    if (!response.ok) throw new FeedbackError(response.status, 'The server did not accept this feedback.');
    const receipt = await response.json();
    if (receipt?.saved !== true || !/^[a-f0-9]{32}$/.test(receipt.id) || !Number.isFinite(receipt.created)) throw new FeedbackError(0, 'Receipt was not confirmed.');
    return receipt;
  } finally { clearTimeout(timer); options.signal?.removeEventListener('abort', abort); }
}
