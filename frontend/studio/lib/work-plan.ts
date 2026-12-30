type Row = Record<string, any>;
export function conversationLanguage(state: Row, override?: 'zh' | 'en'): 'zh' | 'en' {
  // An explicit researcher setting always wins over guessing from message
  // text -- the auto-detect heuristic below exists only for the case where
  // no one has actually chosen, and it can never be fully reliable (a
  // decision reply is sometimes just a technical label with no language
  // signal at all; see the regression this guards against further down).
  if (override === 'zh' || override === 'en') return override;
  const users = [...(state.messages || [])].reverse().filter((m: Row) => m.role === 'user' && m.text?.trim());
  // What a researcher types here is very often not prose in any language: a
  // vector name, a candidate id, a sequence, a measurement, a set of assay
  // conditions. None of those state a language, and treating them as if they
  // did flips the whole interface. Requiring only "has a space" was not enough
  // -- "MIC 128 ug/mL", "pH 5.5, 4C, 7 days" and a pasted sequence all cleared
  // it, and each one turned an otherwise Chinese thread English. So an English
  // cue has to be actual prose, while any CJK character is unambiguous on its
  // own. A genuine reply, including "Continue in English.", still switches
  // immediately; walk back until a message carries a real cue.
  for (const message of users) {
    if (/[\u3400-\u9fff]/u.test(message.text)) return 'zh';
    if (proseWords(message.text) >= 3) return 'en';
  }
  return /[\u3400-\u9fff]/u.test(state.plan?.objective || '') ? 'zh' : 'en';
}

// Words that are prose rather than notation: alphabetic throughout, at least two
// letters, and carrying a lower-case letter. That last test is what excludes a
// peptide sequence and a bare acronym (KWKLFKKIGAVLKVL, MIC, HPLC) while keeping
// ordinary words, and leading or trailing punctuation is stripped first so that
// the full stop in "Continue in English." does not disqualify the word.
function proseWords(text: string): number {
  return text.trim().split(/\s+/)
    .map(word => word.replace(/^[^A-Za-z]+/, '').replace(/[^A-Za-z]+$/, ''))
    .filter(word => /^[A-Za-z]{2,}$/.test(word) && /[a-z]/.test(word)).length;
}
