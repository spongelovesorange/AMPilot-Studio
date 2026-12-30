/** Async results are owned by the view or operation that requested them. */
export function createOperationScope() {
  let revision = 0;
  const capture = () => { const current = revision; return () => current === revision; };
  return { capture, begin() { revision++; return capture(); }, invalidate() { revision++; } };
}
export function appendDirection(existing: string, addition: string): string {
  if (!addition.trim()) return existing;
  return existing.trim() ? existing.trimEnd() + '\n\n' + addition.trim() : addition.trim();
}
export function canSubmit(text: string, sending: boolean, uploading: boolean, loading: boolean): boolean { return !!text.trim() && !sending && !uploading && !loading; }
export function composeDirection(choice: string, context: string): string { return [choice.trim(), context.trim()].filter(Boolean).join('\n\n'); }
// composeDirection joins the chosen label and any free text with a blank line, so a
// saved answer starts with the label when one was picked. Recovering it lets an
// answered question still show what was decided instead of collapsing to one line.
export function chosenOption(response: unknown, options: { label: string }[]): string {
  const text = String(response || '').trim();
  if (!text) return '';
  const first = text.split('\n')[0].trim();
  return options.find(option => option.label === first)?.label || '';
}
/** What was chosen, stated rather than pointed at.
 *
 * A resolved card collapsed to "已回答 · 就按这个方案", and the plan it referred to was inside the
 * thing that had just been collapsed: scrolling back, a researcher saw a pointer to content they
 * could not see. The decision-history literature is specific about this -- an entry should say
 * what was chosen, the way "Use the existing billing provider for this launch" does, and a label
 * like "go with this one" is a deictic that does not survive being read later.
 *
 * The option already carries its own description, which is the substance. Default-opening every
 * resolved card would bury the conversation instead; one line of substance is what the summary
 * was missing.
 */
export function chosenSummary(response: unknown, options: { label: string; description?: string }[],
                              limit = 64): { label: string; detail: string } {
  const label = chosenOption(response, options);
  if (!label) return { label: '', detail: '' };
  const option = options.find(entry => entry.label === label);
  const described = String(option?.description || '').replace(/\s+/g, ' ').trim();
  // A description that only repeats the label adds nothing to the row.
  if (!described || described === label) return { label, detail: '' };
  return { label, detail: described.length > limit ? described.slice(0, limit) + '…' : described };
}
export function validChoice(choice: unknown, options: { label: string }[]): string { return typeof choice === 'string' && options.some(option => option.label === choice) ? choice : ''; }
export function hasReportedValue(value: unknown): boolean { return value !== null && value !== undefined && value !== ''; }
export function lengthFilterError(minimum: string | number, maximum: string | number): string {
  for (const value of [minimum, maximum]) if (value !== '' && (!Number.isInteger(Number(value)) || Number(value) < 1 || Number(value) > 50000)) return 'Use a whole number from 1 to 50,000 residues.';
  return minimum !== '' && maximum !== '' && Number(minimum) > Number(maximum) ? 'Minimum length must not exceed maximum length.' : '';
}

export function uploadValidation(files: { name: string; size: number }[]): string {
  if (files.length > 10) return 'Choose up to 10 files at a time.';
  for (const file of files) {
    if (file.size > 8 * 1024 * 1024) return `${file.name} exceeds 8 MB. Please split the file before uploading.`;
    if (!/\.(csv|tsv|xlsx|pdf|md|txt|json|fasta|fa|gb|gbk|genbank)$/i.test(file.name)) return `${file.name} is not a supported research file. Use PDF, Excel, CSV, text, FASTA, or GenBank.`;
  }
  return '';
}
