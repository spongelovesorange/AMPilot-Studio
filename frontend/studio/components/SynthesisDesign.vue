<script setup lang="ts">
import { computed, ref } from 'vue';
import { ChevronDown } from './icons';

type Row = Record<string, any>;
const props = defineProps<{ design: Row; zh?: boolean }>();
const t = (cn: string, en: string) => (props.zh ? cn : en);

const candidates = computed<Row[]>(() => props.design?.candidates || []);
const fields = computed<Row[]>(() => props.design?.fields || []);
// Grouped into the order the work actually happens in, from the segment the backend already
// stamped on each field. Titles come from the payload too: restating them here would be a
// second definition, and the report and this panel would drift apart in wording.
const segments = computed<Row[]>(() => {
  const groups: Row[] = [];
  for (const field of fields.value) {
    const key = field.segment || 'order';
    let group = groups.find((g) => g.key === key);
    if (!group) {
      group = { key, title_en: '', title_zh: '', note_en: '', note_zh: '', fields: [] };
      groups.push(group);
    }
    group.fields.push(field);
  }
  for (const group of groups) {
    const meta = (props.design?.segments || []).find((s: Row) => s.key === group.key);
    if (meta) Object.assign(group, { ...meta, fields: group.fields });
  }
  // An empty group is never created, so the panel and the report agree on which sections exist.
  return groups.filter((g) => g.fields.length);
});
// Only the rows computed from THESE sequences are opened by default. The seven generic rows are
// the same on every order and a researcher who has placed one before does not need them again;
// the three that are about their own peptides are the reason this panel exists.
const SEQUENCE_SPECIFIC = ['sequence_specific_risks', 'concentration_basis',
                           'comparability_across_candidates'];
const openFields = ref<string[]>([...SEQUENCE_SPECIFIC]);
const toggleField = (key: string) => {
  const at = openFields.value.indexOf(key);
  if (at < 0) openFields.value.push(key); else openFields.value.splice(at, 1);
};

const markerAt = (candidate: Row, position: number): Row | null =>
  (candidate.markers || []).find((m: Row) => m.position === position) || null;

// A peptide is short enough to draw residue by residue, which a plasmid is not -- so the
// chemical route gets the thing the recombinant route has had all along: the liability drawn
// where it sits, rather than named in a sentence the reader has to search.
const residues = (candidate: Row) =>
  String(candidate.sequence || '').split('').map((residue, i) => ({
    residue, position: i + 1, marker: markerAt(candidate, i + 1),
  }));

const KIND_LABEL: Record<string, [string, string]> = {
  aspartimide: ['天冬氨酰亚胺', 'Aspartimide'],
  racemisation: ['消旋', 'Racemisation'],
  oxidation: ['氧化', 'Oxidation'],
};
const kindLabel = (kind: string) => t(...(KIND_LABEL[kind] || [kind, kind]));
const kindsPresent = computed(() => {
  const seen = new Set<string>();
  for (const candidate of candidates.value) {
    for (const marker of candidate.markers || []) seen.add(marker.kind);
  }
  return [...seen];
});
const percent = (value: number | null | undefined) =>
  typeof value === 'number' ? `${Math.round(value * 100)}%` : '—';
// 4254.6 uL is a number nobody pipettes. Above a millilitre a bench biologist reads mL, and
// the trailing precision is false anyway: the volume comes from a peptide fraction that is an
// upper bound, so three significant figures is as far as it can honestly be carried.
const volume = (microlitres: number | null | undefined) => {
  if (typeof microlitres !== 'number' || !Number.isFinite(microlitres)) return '—';
  return microlitres >= 1000
    ? `${(microlitres / 1000).toFixed(2)} mL`
    : `${Math.round(microlitres)} µL`;
};
const milligrams = (value: number | null | undefined) =>
  typeof value === 'number' ? `${value.toFixed(2)} mg` : '—';
// These strings carry Markdown emphasis because their first consumer was the saved report,
// which is Markdown. This panel renders them through plain interpolation, so `**` arrived on
// screen as two asterisks -- eighteen pairs of them, in the sentences a researcher copies into
// a message to the vendor. Split into runs and let the template mark the emphasised ones, so
// no v-html is needed and there is no injection surface to think about.
const emphasis = (text: string | null | undefined) =>
  String(text || '')
    .split(/\*\*(.+?)\*\*/g)
    .map((part, index) => ({ text: part, strong: index % 2 === 1 }))
    .filter((part) => part.text !== '');
</script>

<template>
  <section class="synthesis-design" :aria-label="t('化学合成设计', 'Chemical synthesis design')">
    <header>
      <strong>{{ t('化学合成 · 这几条序列自己的问题', 'Chemical synthesis · what these sequences carry') }}</strong>
      <small>{{ t('位点是从序列算出来的，下单前就能知道，供应商不会主动提。',
                  'Positions are computed from the sequence. They are knowable before the order goes in, and a vendor will not raise them unprompted.') }}</small>
    </header>

    <ul v-if="kindsPresent.length" class="synthesis-legend">
      <li v-for="kind in kindsPresent" :key="kind" :class="'marker-' + kind">
        <span class="legend-swatch" />{{ kindLabel(kind) }}
      </li>
    </ul>

    <ol class="synthesis-candidates">
      <li v-for="candidate in candidates" :key="candidate.sequence">
        <div class="synthesis-sequence" role="list"
             :aria-label="t('序列与风险位点', 'Sequence with liability positions')">
          <span v-for="cell in residues(candidate)" :key="cell.position" role="listitem"
                class="residue" :class="cell.marker ? ['marked', 'marker-' + cell.marker.kind, cell.marker.severity] : []"
                :title="cell.marker ? `${cell.position} ${zh ? cell.marker.label_zh : cell.marker.label_en}` : String(cell.position)">
            {{ cell.residue }}<i v-if="cell.marker">{{ cell.position }}</i>
          </span>
        </div>

        <dl class="synthesis-facts">
          <div><dt>{{ t('长度', 'Length') }}</dt><dd>{{ candidate.length }} aa</dd></div>
          <!-- The free-base mass, which is what the moles are. It was absent, and without it
               nothing on this screen connects a predicted MIC in uM to the ug/mL the order
               form and the plate are written in. -->
          <div v-if="candidate.mass_da">
            <dt>{{ t('分子量（自由碱）', 'MW (free base)') }}</dt>
            <dd>{{ candidate.mass_da }} Da</dd>
          </div>
          <!-- Which salt this figure is for. It is computed for the acetate the form tells
               them to ORDER, and the same peptide as a TFA salt is about eleven percentage
               points lower -- so a bare percentage would be the best case, silently. -->
          <div>
            <dt>{{ t('理论净肽含量', 'Peptide per mg') }}</dt>
            <dd>{{ percent(candidate.theoretical_peptide_fraction) }}<i v-if="candidate.counterion">{{ t('按 ', 'as ') }}{{ candidate.counterion }}<template v-if="candidate.peptide_fraction_is_an_upper_bound">{{ t(' · 上界', ' · upper bound') }}</template></i><i v-else-if="candidate.peptide_fraction_is_an_upper_bound">{{ t('上界', 'upper bound') }}</i></dd>
          </div>
          <div>
            <dt>{{ t('碱性位点', 'Basic sites') }}</dt>
            <dd>{{ candidate.basic_sites }}<i>{{ t('每个带一个反离子', 'one counter-ion each') }}</i></dd>
          </div>
          <div>
            <dt>A280</dt>
            <dd v-if="candidate.a280_usable">ε {{ candidate.extinction_coefficient_m1cm1 }}</dd>
            <!-- Zero is the answer that matters: no aromatic residue means absorbance cannot
                 check the vial at all, and that is common in antimicrobial peptides. -->
            <dd v-else class="unavailable">{{ t('用不了（无 Trp/Tyr）', 'unusable — no Trp or Tyr') }}</dd>
          </div>
          <!-- One cysteine has no partner, so the pairing count is zero. Reporting only that
               reads as "nothing here"; a free thiol oxidises and dimerises, so it is named. -->
          <div v-if="candidate.free_thiol">
            <dt>{{ t('半胱氨酸', 'Cysteine') }}</dt>
            <dd class="unavailable">{{ candidate.cysteines }}<i>{{ t('有游离巯基 · 会氧化二聚', 'free thiol — oxidises and dimerises') }}</i></dd>
          </div>
          <div v-else-if="candidate.cysteines">
            <dt>{{ t('二硫键配对', 'Disulfide pairings') }}</dt>
            <dd>{{ candidate.possible_disulfide_pairings }}<i>{{ t('种可能', 'possible') }}</i></dd>
          </div>
        </dl>

        <!-- From the vial to the stock. The two numbers this needed were already on the
             screen above and were only ever DISPLAYED: the peptide fraction and the mass.
             Here they are the divisors that set what to weigh and what the plate really is. -->
        <dl v-if="candidate.stock" class="synthesis-stock">
          <div>
            <dt>{{ t('称', 'Weigh') }}</dt>
            <dd>{{ t('整瓶', 'the whole vial') }} · {{ milligrams(candidate.stock.gross_mg) }}
              <i>{{ t('亚毫克称不准，也别分瓶', 'sub-milligram weighing is inaccurate — do not split it') }}</i></dd>
          </div>
          <div>
            <dt>{{ t('其中真正是肽', 'Actual peptide') }}</dt>
            <dd>{{ milligrams(candidate.stock.peptide_mg) }}
              <i>{{ percent(candidate.stock.peptide_fraction) }} × {{ percent(candidate.stock.purity) }}</i></dd>
          </div>
          <div>
            <dt>{{ t('溶到', 'Dissolve in') }}</dt>
            <dd>{{ volume(candidate.stock.vehicle_ul) }}
              <i>{{ t('得 ', 'gives ') }}{{ candidate.stock.stock_fold }}× = {{ candidate.stock.stock_ug_per_ml }} µg/mL</i></dd>
          </div>
          <!-- Weigh, dissolve, CONFIRM, plate. The confirm step had a function named after it
               that returned only an extinction coefficient, so the panel printed "e 5500" and
               the researcher still had no reading to compare against. An epsilon is not a
               check; A = ecl is. And for a peptide with no Trp or Tyr the honest answer is
               that there is no absorbance method at all. -->
          <div v-if="candidate.stock.confirm">
            <dt>{{ t('配好后核对', 'Confirm it') }}</dt>
            <dd v-if="candidate.stock.confirm.a280_usable">
              A280 ≈ {{ candidate.stock.confirm.expected_a280_diluted }}
              <i><template v-if="candidate.stock.confirm.dilution > 1">{{ t('稀释 ', 'at ') }}{{ candidate.stock.confirm.dilution }}×{{ t(' 后', '') }} · </template>ε {{ candidate.stock.confirm.extinction_coefficient_m1cm1 }} · {{ t('1 cm 光程', '1 cm path') }}</i>
            </dd>
            <dd v-else class="unavailable">
              {{ t('A280 用不了', 'no A280 method') }}
              <i>{{ t('浓度只能靠天平和厂家数字 · 这条要做定量氨基酸分析', 'rests on the balance and the vendor figure — request amino-acid analysis') }}</i>
            </dd>
          </div>
          <!-- The conversion that was missing entirely: this pipeline predicts MIC in uM and
               plans the plate in ug/mL. A candidate whose predicted MIC sits above the top
               well comes back as "> top", a censored row that measures nothing. -->
          <div>
            <dt>{{ t('板上最高孔', 'Top well') }}</dt>
            <dd>{{ candidate.stock.top_well_ug_per_ml }} µg/mL
              <i>= {{ candidate.stock.top_well_um }} µM {{ t('· 预测 MIC 高于这个数就测不出来', '· a predicted MIC above this cannot be read') }}</i></dd>
          </div>
        </dl>

        <!-- Outside the stock block on purpose. `stock` needs a quantity to dissolve and five
             call sites pass none; this needs only a mass and a prediction, and putting it
             inside would have produced a value the backend computes and the screen never
             shows. The line above says "a predicted MIC above this cannot be read" -- this is
             the line that knows whether it IS above. -->
        <p v-if="candidate.plate_bracket" class="plate-bracket"
           :class="candidate.plate_bracket.state">
          <template v-if="candidate.plate_bracket.state === 'bracketed'">
            {{ t('预测 MIC ', 'Predicted MIC ') }}{{ candidate.plate_bracket.predicted_mic_ug_per_ml }} µg/mL<!--
            -->{{ t('，这块板读得到，上面还留 ', ' — the plate reaches it, with ') }}<!--
            -->{{ candidate.plate_bracket.headroom_dilutions }}{{ t(' 格稀释余量。', ' doubling dilutions above it.') }}
          </template>
          <template v-else>
            <strong>{{ t('这块板读不出这条。', 'This plate cannot read this one.') }}</strong>
            {{ t('预测 MIC ', 'Predicted MIC ') }}{{ candidate.plate_bracket.predicted_mic_ug_per_ml }} µg/mL<!--
            -->{{ candidate.plate_bracket.state === 'below_prediction'
                  ? t('，高于最高孔 ', ' is above the ') : t('，和最高孔 ', ' sits at the ') }}<!--
            -->{{ candidate.plate_bracket.top_well_ug_per_ml }} µg/mL<!--
            -->{{ candidate.plate_bracket.state === 'below_prediction'
                  ? t('，结果会是「> ', ' top well, so the result will be "> ')
                  : t(' 之间没有稀释余量，MIC 会落在最高孔本身，结果大概率是「> ', ' top well with no dilution above it, so the MIC lands in the top well itself and the result is likely "> ') }}<!--
            -->{{ candidate.plate_bracket.top_well_ug_per_ml }}{{ t('」，测不到数。', '" — a bound, not a number.') }}
            {{ t('把最高孔提到 ', 'Raise the top well to ') }}<strong>{{ candidate.plate_bracket.recommended_top_ug_per_ml }} µg/mL</strong><!--
            -->{{ t('。', '.') }}
            <i v-if="candidate.plate_bracket.above_what_assays_reach">{{
              t('注意：这已经超过已发表抗菌实验实际跑到的 p90（' + candidate.plate_bracket.assays_reach_p90_ug_per_ml + ' µg/mL）——更可能说明这条候选本身弱，而不是板子设错了。',
                'Note: that is past the p90 of what published antibacterial assays actually reach (' + candidate.plate_bracket.assays_reach_p90_ug_per_ml + ' µg/mL) — more likely a weak candidate than a mis-planned plate.') }}</i>
          </template>
        </p>

        <!-- The five values the order tells a researcher to demand from the vendor. They had
             a bar each and nowhere to write the answer, so this is the printable half: the
             number to check against, and what taking the vendor's default costs. Nothing is
             stored -- a certificate value belongs to a batch of powder, not to a candidate. -->
        <ol v-if="candidate.acceptance" class="acceptance-list">
          <li v-for="item in candidate.acceptance" :key="item.key"
              :title="(zh ? item.basis_zh : item.basis_en) + ' — ' + (zh ? item.cost_zh : item.cost_en)">
            <span class="acceptance-box" aria-hidden="true" />
            <span class="acceptance-ask"><template v-for="(run, i) in emphasis(zh ? item.ask_zh : item.ask_en)"
              :key="i"><strong v-if="run.strong">{{ run.text }}</strong><template
              v-else>{{ run.text }}</template></template></span>
            <span class="acceptance-bar">{{ zh ? item.bar_zh : item.bar_en }}</span>
            <i v-if="zh ? item.this_candidate_zh : item.this_candidate_en">{{ zh ? item.this_candidate_zh : item.this_candidate_en }}</i>
          </li>
        </ol>

        <ul v-if="(candidate.markers || []).length" class="synthesis-markers">
          <li v-for="marker in candidate.markers" :key="marker.position + marker.kind"
              :class="['marker-' + marker.kind, marker.severity]">
            <strong>{{ marker.position }} · {{ zh ? marker.label_zh : marker.label_en }}</strong>
            <span><template v-for="(run, i) in emphasis(zh ? marker.detail_zh : marker.detail_en)"
                            :key="i"><strong v-if="run.strong">{{ run.text }}</strong><template
                            v-else>{{ run.text }}</template></template></span>
            <!-- The standard Asp-Gly fix reacts with tryptophan already in the chain, and
                 antimicrobial peptides are often Trp-rich, so the two can collide. -->
            <em v-if="marker.conflicts_with_tryptophan">{{ t('这条同时含色氨酸：Dmb/Hmb 这个标准解法据厂商说明会与它反应，要把两件事一起告诉供应商。',
                                                            'This one also carries a tryptophan: the standard Dmb/Hmb fix is reported to react with it, so tell the vendor about both.') }}</em>
          </li>
        </ul>
        <p v-else class="synthesis-clean">{{ t('这条序列没有可从序列读出的合成风险位点。',
                                               'No sequence-readable synthesis liability on this one.') }}</p>
      </li>
    </ol>

    <div class="synthesis-fields">
      <strong>{{ t('订购表', 'The order form') }}</strong>
      <template v-for="segment in segments" :key="segment.key">
        <div class="field-segment">
          <b>{{ zh ? segment.title_zh : segment.title_en }}</b>
          <small v-if="zh ? segment.note_zh : segment.note_en">{{ zh ? segment.note_zh : segment.note_en }}</small>
        </div>
      <div v-for="field in segment.fields" :key="field.key" class="synthesis-field"
           :class="{ computed: SEQUENCE_SPECIFIC.includes(field.key) }">
        <button class="field-toggle" :aria-expanded="openFields.includes(field.key)"
                @click="toggleField(field.key)">
          <span>
            <strong>{{ zh ? field.field_zh : field.field_en }}</strong>
            <small><template v-for="(run, i) in emphasis(zh ? field.value_zh : field.value_en)"
                             :key="i"><strong v-if="run.strong">{{ run.text }}</strong><template
                             v-else>{{ run.text }}</template></template></small>
          </span>
          <ChevronDown :size="15" :class="{ rotated: openFields.includes(field.key) }" />
        </button>
        <div v-if="openFields.includes(field.key)" class="field-body">
          <p><b>{{ t('为什么', 'Why') }}</b><template v-for="(run, i) in emphasis(zh ? field.why_zh : field.why_en)" :key="i"><strong v-if="run.strong">{{ run.text }}</strong><template v-else>{{ run.text }}</template></template></p>
          <p><b>{{ t('填错的代价', 'If the default is taken') }}</b><template v-for="(run, i) in emphasis(zh ? field.cost_zh : field.cost_en)" :key="i"><strong v-if="run.strong">{{ run.text }}</strong><template v-else>{{ run.text }}</template></template></p>
          <!-- Every field names its basis: a citation, or a declaration that it is arithmetic
               or an industry convention. Silence was what this form used to offer. -->
          <p v-if="field.reference" class="field-reference">{{ field.reference }}</p>
        </div>
      </div>
      </template>
    </div>
  </section>
</template>
