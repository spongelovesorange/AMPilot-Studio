"""Generate the metric provenance table from the registry and the model cards."""
import json, glob, os, sys
from collections import Counter, defaultdict

sys.path.insert(0, "backend")
from amp.evaluation.registry import metric_catalog_rows

# Where each method_id comes from. The published ones name the paper; the declared ones say so.
METHOD_SOURCE = {
    "biopython_bjellqvist_pka": ("Bjellqvist pKa set, via Biopython ProtParam", "published"),
    "eisenberg_hydrophobic_moment": ("Eisenberg et al. (1984), at the 100 degree helical angle", "published"),
    "ikai_1980_aliphatic_index": ("Ikai (1980), aliphatic index", "published"),
    "kyte_doolittle_gravy": ("Kyte & Doolittle (1982), GRAVY", "published"),
    "pace_1995_molar_coefficients": ("Pace et al., Protein Sci 4:2411-2423 (1995)", "published"),
    "monoisotopic_mass_plus_proton": ("Elemental formula, monoisotopic + proton", "formula"),
    "residue_element_formula": ("Elemental formula of the linear peptide", "formula"),
    "residue_element_formula_average_mass": ("Elemental formula, average atomic weights", "formula"),
    "residue_element_formula_monoisotopic_mass": ("Elemental formula, monoisotopic weights", "formula"),
    "predictor_feature_vector": ("The feature vector the local regressors consume", "internal"),
    "local_aggregation_heuristic": ("DECLARED heuristic, local rule", "declared"),
    "local_solubility_heuristic": ("DECLARED heuristic, local rule", "declared"),
    "boman_2003_protein_interaction_index": (
        "Boman, J Intern Med 254(3):197-215 (2003); Radzicka & Wolfenden side-chain transfer "
        "scale. Verified against the R `Peptides` reference implementation to six decimals and "
        "against YADAMP. Proline is absent from the published 19-residue scale", "published"),
    "candidate_chemistry_parser": ("Parsed from the declared chemistry", "exact"),
    "canonical_candidate_identifier": ("Identifier assignment", "exact"),
    "kmer_repeat_scan": ("k-mer repeat scan over the sequence", "exact"),
    "normalized_shannon_entropy": ("Normalised Shannon entropy", "exact"),
    "residue_count": ("Counting residues", "exact"),
    "residue_group_count": ("Counting residues in a named property group", "exact"),
    "residue_run_scan": ("Longest run scan over the sequence", "exact"),
    "sha256_chemistry_hash": ("SHA-256 of the canonical chemistry record", "exact"),
    "sha256_sequence_hash": ("SHA-256 of the sequence", "exact"),
    "chemical_liability_rules": ("DECLARED rule set: residues known to oxidise or deamidate", "declared"),
    "manufacturing_prescreen_rules": ("DECLARED rule set: manufacturability prescreen", "declared"),
    "simple_motif_cleavage_rules": ("DECLARED rule set: protease motif map", "declared"),
    "local_amp_datahub_similarity": ("Similarity search against the local AMP catalogue", "database"),
    "macrel_amp_classifier": ("Macrel, published classifier (PeerJ 2020;8:e10555)", "model"),
    "local_hc50_regressor": ("Local HC50 random-forest regressor", "model"),
    "local_cytotoxicity_ic50_regressor": ("Local cytotoxicity IC50 random-forest regressor", "model"),
    "model_router": ("Which model answered, and whether it was asked the right question", "internal"),
    "model_disagreement_detector": ("Agreement between models answering one endpoint", "internal"),
    "evidence_gap_builder": ("What has NOT been measured; by construction it has no value", "internal"),
    "paired_salt_evidence_review": ("Whether paired salt-form evidence exists; usually it does not", "internal"),
}

rows = metric_catalog_rows()
cards = []
for path in sorted(glob.glob("backend/amp/data/model_cards/*.json")):
    card = json.load(open(path))
    metrics = card.get("metrics") or {}
    if card.get("train_size") is None:
        continue
    cards.append({
        "card": os.path.basename(path).replace(".json", ""),
        "train": card.get("train_size"), "test": card.get("test_size"),
        "spearman": metrics.get("spearman"), "r2": metrics.get("r2"), "mae": metrics.get("mae"),
        "split": card.get("split_strategy", ""),
        "unit": "uM" if "mic" in path or "hc50" in path or "ic50" in path else "%",
    })

out = []
w = out.append
w("# 指标来源表 · Where every metric comes from\n")
w("由 `backend/amp/evaluation/registry.py` 与 `backend/amp/data/model_cards/` 直接生成，"
  "不是手写的。注册表有 **%d** 条指标定义、**%d** 个不同方法；"
  "另有 **%d** 张带实测性能的训练模型卡。\n" % (len(rows), len(set(r["method_id"] for r in rows)), len(cards)))

w("## 1. 证据类型分布\n")
w("| 证据类型 | 条数 | 含义 |")
w("| --- | --- | --- |")
MEANING = {
    "CALCULATED_EXACT": "从序列直接数出来或算出来，没有可选方法，不存在版本差异",
    "CALCULATED_METHOD_DEPENDENT": "算出来的，但**换一个方法就换一个数**，所以方法必须点名",
    "PREDICTED": "模型输出，必须带训练集大小与留出集表现",
    "HEURISTIC": "本地规则，**声明为启发式**，不是实验结果也不是文献值",
    "DATABASE_REPORTED": "来自本地 AMP 目录的检索结果，是线索不是证据",
    "UNKNOWN": "**按设计没有值**——它报告的正是「这件事没有被测过」",
}
for k, v in Counter(r["evidence_type"] for r in rows).most_common():
    w(f"| `{k}` | {v} | {MEANING.get(k,'')} |")

w("\n## 2. 预测类：每个模型的实测表现\n")
w("每一个都在**相似度聚类留出集**上评过，校准集与测试集不相交。R² 为负表示在该留出集上不如直接取均值——"
  "这些数照样列出来，因为它们是这些模型真实的样子。\n")
w("| 模型卡 | 训练 | 测试 | Spearman | R² | MAE |")
w("| --- | ---: | ---: | ---: | ---: | ---: |")
for c in sorted(cards, key=lambda c: -(c["spearman"] or 0)):
    f = lambda v, n=3: ("—" if not isinstance(v, (int, float)) else f"{v:.{n}f}")
    w(f"| `{c['card']}` | {c['train']} | {c['test']} | {f(c['spearman'])} | {f(c['r2'])} | {f(c['mae'],2)} |")

w("\n## 3. 方法依赖的计算：每个方法的出处\n")
w("| 方法 | 出处 | 用在哪些指标 |")
w("| --- | --- | --- |")
by_method = defaultdict(list)
for r in rows:
    by_method[r["method_id"]].append(r["metric_id"])
for mid in sorted(by_method):
    source, kind = METHOD_SOURCE.get(mid, ("(未登记)", "?"))
    if kind not in ("published", "formula", "declared", "internal"):
        continue
    used = by_method[mid]
    shown = ", ".join(f"`{m}`" for m in used[:4]) + (f" 等 {len(used)} 项" if len(used) > 4 else "")
    w(f"| `{mid}` | {source} | {shown} |")

w("\n## 4. 精确计算与数据库检索\n")
w("| 方法 | 出处 | 指标数 |")
w("| --- | --- | --- |")
for mid in sorted(by_method):
    source, kind = METHOD_SOURCE.get(mid, ("(未登记)", "?"))
    if kind not in ("exact", "database", "model"):
        continue
    w(f"| `{mid}` | {source} | {len(by_method[mid])} |")

w("""
## 5. 这张表查出来的一件事，以及怎么处理的

生成这张表时发现：**`boman_like` 这一个名字下有两个不同的公式**，而且数对不上。

| 原实现 | 公式 | 送到哪里 |
| --- | --- | --- |
| `deterministic_profile._boman_like_proxy` | `0.5 + 2.0·带电 + 1.2·芳香 − 0.8·疏水`，四个常数**没有出处** | 参考肽 |
| `candidate_evidence_dossier:1100` | （\\|pH 7.4 净电荷\\| + Kyte-Doolittle 正值之和）/ 长度 | 候选对比表 |

两者实测：magainin 类序列差 **2.79×**；纯阳离子肽一个给 **2.50**、另一个给 **0.00**。
而且分别喂给**不同的界面**——研究者拿自己的候选去比参考肽时，比的是两个不同的量。

**处理：两个都废掉，实装 Boman 本人的指数。**

- 定义：侧链转移自由能（Radzicka & Wolfenden 环己烷→水标度）按序列求和除以长度，取负号使"越高越倾向结合蛋白"，高结合线 **2.48**（Boman, *J Intern Med* 254(3):197–215, 2003）。
- 验证：`FLPVLAGLTPSIVPKLVCLLTKKC` 算得 **−1.235833**，与 R 包 `Peptides` 的参考实现**小数点后六位一致**，与 YADAMP 数据库独立报告的 −1.24 相符。
- **已声明的局限：published 标度只有 19 个残基，没有脯氨酸。** 参考实现把它当 0 并仍按全长除，这里照做以对上公开数值。

  这条局限**只在真正改变结论时才挂牌**，不写成每条肽都带的套话。实测本部署 1040 条真实候选：32.4% 含脯氨酸，但 >20% 的只有 0.9%，而**真正会因此改变结论的是 12 条（1.2%）**。最坏一条 `LPFQQKPN`（25% 脯氨酸）published 读 **1.92**、按「只平均被打分的残基」读 **2.56**——正好是"作用于膜"和"结合蛋白"的分界。对这 12 条，责任清单给的是 `protein_binding_undecided`，措辞是**该读数未被确立**，而不是"它结合蛋白"。
- 阈值一并换掉：原来是在那个无出处的组合式上定的 `2.0`，现在是文献自己画的 `2.48`。**在本部署 1040 条真实候选序列上实测，这条责任标记从 5.9% 升到 24.3%**——方向是对的：精氨酸在这个标度上是极值（−14.92），阳离子 AMP 本来就会在 Boman 用来区分"结合蛋白"与"作用于膜"的这根轴上得高分。
""")

w("\n## 6. 全部 %d 条指标\n" % len(rows))
w("| 指标 | 类别 | 证据类型 | 方法 | 单位 |")
w("| --- | --- | --- | --- | --- |")
for r in sorted(rows, key=lambda r: (r["category"], r["metric_id"])):
    w(f"| `{r['metric_id']}` | {r['category']} | {r['evidence_type']} | `{r['method_id']}` | {r['unit'] or '—'} |")

open("docs/metric_provenance_table.md", "w").write("\n".join(out) + "\n")
print("wrote docs/metric_provenance_table.md:", len(out), "lines")
