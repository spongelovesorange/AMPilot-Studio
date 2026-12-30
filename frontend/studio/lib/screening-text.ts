type Claim = Record<string, any>;
const hasChinese = (value: string) => /[\u3400-\u9fff]/u.test(value);

// Only program-generated screening explanations are localized here. Keep the
// saved model names and validation statistics; never recalculate the gate.
function legacyMeans(claim: Claim, verdict: string, zh: boolean): string {
  const saved = String(claim.means || '');
  if (saved && hasChinese(saved) === zh) return saved;
  const chinese = saved.match(/^(?:清过这条线，说明在 |这条线由 )(.+?)（([^）]*)）/u);
  const english = saved.match(/^(?:Clearing this line means they rank above it on the ordering from |This line is drawn on the ordering from )(.+?) \((.*?)\)\./u);
  const matched = chinese || english;
  if (!matched) return zh
    ? '这是已保存的模型筛选说明，不是疗效、低溶血或体内安全性的实验证据。'
    : 'This saved result is a model-based screen, not experimental evidence of efficacy, low hemolysis or in-vivo safety.';
  const named = matched[1].replaceAll('、', zh ? '、' : ', ');
  const stats = matched[2].replaceAll('；', zh ? '；' : '; ');
  const none = verdict === 'none_pass';
  if (zh) {
    const tail = claim.is_a_safety_requirement
      ? '这不等于它们低溶血。这些模型能给批内排序，证明不了任何一条在小鼠身上安全。'
      : '预测 MIC 换实验室就不可比，所以这是批内排序，不是绝对门槛。';
    return (none ? `这条线由 ${named}（${stats}）的排序来画。没有候选清过它，而就算清过了，`
      : `清过这条线，说明在 ${named}（${stats}）给出的排序里，它们排在你画的线之上。`) + tail;
  }
  const tail = claim.is_a_safety_requirement
    ? ' It does not mean they are low-hemolysis. These models can order a batch; they cannot establish that any of them is safe in a mouse.'
    : ' A predicted MIC is not comparable between laboratories, so this orders the batch rather than setting an absolute bar.';
  return (none ? `This line is drawn on the ordering from ${named} (${stats}). Nothing cleared it, and clearing it would not have shown what you asked either.`
    : `Clearing this line means they rank above it on the ordering from ${named} (${stats}).`) + tail;
}

const MEASUREMENTS: [string, string][] = [
  ['实测溶血（RBC）实验', 'a measured red-cell hemolysis assay'],
  ['实测 MIC', 'a measured MIC assay'],
];

export function screeningClaim(claim: Claim, verdict: string, zh = false): Claim {
  const lang = zh ? 'zh' : 'en';
  const localized = claim[`means_${lang}`];
  const means = typeof localized === 'string' && localized.trim()
    ? localized : legacyMeans(claim, verdict, zh);
  const measurements = claim[`what_would_establish_it_${lang}`];
  return {...claim, means, what_would_establish_it: Array.isArray(measurements) ? measurements
    : (claim.what_would_establish_it || []).map((value: string) => {
      const pair = MEASUREMENTS.find(pair => pair.includes(value));
      return pair ? pair[zh ? 0 : 1] : value;
    })};
}
