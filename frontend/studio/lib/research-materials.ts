type Material = { id: string; kind: string; title: string; summary?: string; updated?: string; candidate_ids?: string[] };

export const analysisKinds: Record<string, string> = {
  evaluation: 'Candidate evaluation', formulation: 'Formulation review', construct: 'Construct review', plan: 'Working plan', generation: 'Candidate generation',
};
export const analysisKindsZh: Record<string, string> = {
  evaluation: '候选评估', formulation: '制剂综述', construct: '构建体审查', plan: '工作计划', generation: '候选生成',
};
export function analysisLabel(kind: string, zh = false) { return (zh ? analysisKindsZh : analysisKinds)[kind] || (zh ? '已保存分析' : 'Saved analysis'); }

/** Search only saved labels and identities; no inferred links or scientific ranking. */
export function findAnalyses<T extends Material>(items: T[], query = '', kind = ''): T[] {
  const words = query.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
  return items.filter(item => {
    if (item.kind === 'figure' || (kind && item.kind !== kind)) return false;
    const searchable = [item.title, item.summary, analysisLabel(item.kind), ...(item.candidate_ids || [])].join(' ').toLocaleLowerCase();
    return words.every(word => searchable.includes(word));
  }).sort((a, b) => (b.updated || '').localeCompare(a.updated || '') || a.id.localeCompare(b.id));
}
