<script setup lang="ts">
/**
 * Your own readings, your own laboratory, and which measurement to take next.
 *
 * Every other surface in this workbench computes something about a sequence. This one takes
 * the researcher's measurements as input, which is the only way to answer the question a
 * database cannot: the catalogue says this peptide is good, and you are in a different
 * laboratory with a different strain, medium and inoculum -- does that still hold, and if you
 * can afford three more measurements, which three?
 *
 * Three things it refuses to blur, because they are the method rather than the presentation:
 *
 *  - A bound is a bound. "> 64" is entered as a bound and stays one; it is never read as 64.
 *  - A candidate the evidence cannot place shows as 未确定 / not established, not as a call.
 *  - A reference reading cannot improve a RANKING -- a laboratory's overall offset cancels in
 *    the comparison between two candidates -- so the panel says so where a reader would
 *    otherwise assume the opposite.
 *
 * It calls POST /api/v1/measurements/plan, which is published, deterministic and stateless.
 */
import { computed, ref, watch, nextTick } from 'vue';
import UiIcon from './UiIcon.vue';
import { LoaderCircle, Download, FlaskConical, ArrowUpRight, Check } from './icons';
import { candidateSequences, planRequest, readyToPlan, planIssues } from '../lib/measurement-plan';
import { accountStorage } from '../lib/account-storage';
type Row = Record<string, any>;
const props = withDefaults(defineProps<{ zh?: boolean }>(), { zh: false });
const t = (cn: string, en: string) => (props.zh ? cn : en);

const organism = ref('');
const decision = ref<'ranking' | 'threshold'>('threshold');
const thresholdUm = ref(8);
const budget = ref(2);
const selectionPolicy = ref<'greedy_mean' | 'random' | 'target_contrast_weighted'>('greedy_mean');
const candidateText = ref('');
const readings = ref<Row[]>([{ sequence: '', value_um: null, qualifier: '=' }]);
const plan = ref<Row | null>(null);
const busy = ref(false);
const error = ref('');
const example = ref(false);
const resultInput = ref<Row | null>(null);
const resultSignature = ref('');
const resultExample = ref(false);
const resultPanel = ref<HTMLElement | null>(null);
const draftStorage = accountStorage();
try {
  const saved = JSON.parse(draftStorage.getItem('measurement-planner.v1') || 'null');
  if (saved && typeof saved.candidateText === 'string' && Array.isArray(saved.readings)) {
    organism.value = typeof saved.organism === 'string' ? saved.organism : '';
    candidateText.value = saved.candidateText;
    readings.value = saved.readings.filter((r: any) => r && typeof r === 'object').slice(0, 50);
    decision.value = saved.decision === 'ranking' ? 'ranking' : 'threshold';
    thresholdUm.value = saved.thresholdUm ?? 8; budget.value = saved.budget ?? 2;
    if (['greedy_mean', 'random', 'target_contrast_weighted'].includes(saved.selectionPolicy)) selectionPolicy.value = saved.selectionPolicy;
    example.value = saved.example === true;
  }
} catch { /* A damaged local draft must not prevent opening the planner. */ }

// The request is assembled in lib/measurement-plan.ts, where it can be tested: a blank row
// in the readings table, a sequence typed in lower case and a value nobody filled in each
// reach the endpoint as a 400, which is a worse way to find out than a test.
const formState = computed(() => ({
  organism: organism.value, candidateText: candidateText.value, readings: readings.value,
  decision: decision.value, thresholdUm: thresholdUm.value, budget: budget.value, selectionPolicy: selectionPolicy.value,
}));
const candidates = computed(() => candidateSequences(candidateText.value));
const usable = computed(() => readyToPlan(formState.value));
const issues = computed(() => planIssues(formState.value));
const issueFor = (field: string) => issues.value.filter(issue => issue.field === field).map(issue => t(issue.zh, issue.en)).join(' ');
const signature = computed(() => JSON.stringify(formState.value));
const stale = computed(() => !!plan.value && signature.value !== resultSignature.value);
const canLoadExample = computed(() => !candidateText.value.trim() && !readings.value.some(row => row.sequence || row.value_um));
watch([formState, example], () => draftStorage.setItem('measurement-planner.v1', JSON.stringify({ ...formState.value, example: example.value })), { deep: true });
function loadExample() {
  organism.value = 'Staphylococcus aureus';
  candidateText.value = 'KRWWKWWRRWKK\nFLPIIGKLLSGLL';
  readings.value = [{ sequence: 'GLFDIIKKIAESF', value_um: 16, qualifier: '=' }];
  decision.value = 'threshold'; thresholdUm.value = 8; budget.value = 2; selectionPolicy.value = 'greedy_mean';
  example.value = true;
}
function clearDraft() {
  organism.value = ''; candidateText.value = ''; readings.value = [{ sequence: '', value_um: null, qualifier: '=' }];
  decision.value = 'threshold'; thresholdUm.value = 8; budget.value = 2; selectionPolicy.value = 'greedy_mean';
  example.value = false; plan.value = null; resultInput.value = null; error.value = '';
}
function downloadPlan() {
  if (!plan.value || !resultInput.value) return;
  const blob = new Blob([JSON.stringify({ illustrative_inputs: resultExample.value, inputs: resultInput.value, result: plan.value }, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob), anchor = document.createElement('a');
  anchor.href = url; anchor.download = 'ampilot-measurement-plan.json'; anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function addReading() { readings.value.push({ sequence: '', value_um: null, qualifier: '=' }); }
function removeReading(index: number) { readings.value.splice(index, 1); }

async function run() {
  if (!usable.value || busy.value) return;
  busy.value = true; error.value = '';
  const submittedSignature = signature.value, submittedExample = example.value;
  try {
    const body = planRequest(formState.value);
    const response = await fetch('/api/v1/measurements/plan', {
      method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof payload?.detail === 'string' ? payload.detail : t('这次规划没有完成，请检查输入后重试。', 'The plan did not complete. Check your inputs and try again.'));
    plan.value = payload; resultInput.value = body; resultSignature.value = submittedSignature; resultExample.value = submittedExample;
    await nextTick();
    resultPanel.value?.focus({ preventScroll: true });
    resultPanel.value?.scrollIntoView({ block: 'start', behavior: 'smooth' });
  } catch (e: any) { error.value = e.message; }
  finally { busy.value = false; }
}

const fixed = (value: any, places = 2) => (typeof value === 'number' ? value.toFixed(places) : '—');
const percent = (value: any) => (typeof value === 'number' ? `${(value * 100).toFixed(0)}%` : '—');
</script>

<template>
  <section class="planner">
    <header class="planner-heading">
      <div class="planner-kicker"><FlaskConical :size="16" /><span>{{ t('从读数到下一步', 'From readings to next steps') }}</span><span class="experimental">{{ t('实验性', 'Experimental') }}</span></div>
      <h1>{{ t('下一次，测什么？', 'What should you measure next?') }}</h1>
      <p>{{ t('比较候选、加入已有 MIC 读数，并规划下一组测量。', 'Compare candidates, add your MIC readings, and plan the next measurements.') }}</p>
    </header>

    <div class="planner-body">
      <form class="planner-form" @submit.prevent="run" novalidate>
        <fieldset class="planner-inputs" :disabled="busy">
          <section class="planner-card">
            <header class="card-heading"><span class="step-number">1</span><h2>{{ t('候选与目标', 'Candidates & target') }}</h2><button v-if="canLoadExample" type="button" class="text-button" @click="loadExample">{{ t('试用示例', 'Try an example') }}<ArrowUpRight :size="13" /></button></header>
            <p v-if="example" class="example-note">{{ t('示例输入：16 µM 是演示用的虚构读数，不是实验数据。', 'Illustrative inputs: 16 µM is a made-up reading for this demo, not experimental evidence.') }}</p>
            <label class="field"><span>{{ t('菌种', 'Organism') }}</span><input v-model="organism" type="text" placeholder="e.g. Staphylococcus aureus" :aria-invalid="!!issueFor('organism')"><small v-if="!organism.trim()">{{ issueFor('organism') }}</small></label>
            <label class="field"><span>{{ t('候选序列', 'Candidate sequences') }}<small>{{ candidates.length }} / 50</small></span><textarea v-model="candidateText" rows="4" spellcheck="false" placeholder="KRWWKWWRRWKK&#10;FLPIIGKLLSGLL" :aria-invalid="!!issueFor('candidates')"></textarea><small>{{ t('每行一条 · 标准单字母氨基酸 · 最多 200 aa · 不含修饰', 'One per line · Standard amino acids · Up to 200 aa · Unmodified peptides') }}</small><small v-if="candidateText.trim() && issueFor('candidates')" class="field-error">{{ issueFor('candidates') }}</small></label>
          </section>

          <section class="planner-card">
            <header class="card-heading"><span class="step-number">2</span><h2>{{ t('已有读数', 'Your readings') }}</h2><span class="optional">{{ t('可选', 'Optional') }}</span></header>
            <p class="section-help">{{ t('输入同一菌种、可比较实验条件下的 MIC。没有读数也可以先查看模型基线。', 'Add MIC readings for this organism under comparable conditions. Leave blank to explore the model baseline.') }}</p>
            <div class="reading-labels" aria-hidden="true"><span>{{ t('肽序列', 'Peptide sequence') }}</span><span>{{ t('类型', 'Type') }}</span><span>MIC · µM</span></div>
            <div v-for="(row, index) in readings" :key="index" class="reading">
              <input v-model="row.sequence" type="text" spellcheck="false" :aria-label="t('读数序列', 'Reading sequence') + ' ' + (index + 1)" :placeholder="t('单字母序列', 'One-letter sequence')">
              <select v-model="row.qualifier" :aria-label="t('读数类型', 'Reading type') + ' ' + (index + 1)"><option value="=">=</option><option value=">">&gt;</option><option value="<">&lt;</option></select>
              <input v-model.number="row.value_um" type="number" min="0.000001" step="any" placeholder="µM" :aria-label="t('MIC 读数（µM）', 'MIC reading (µM)') + ' ' + (index + 1)">
              <button type="button" class="icon-button small" :aria-label="t('移除读数', 'Remove reading') + ' ' + (index + 1)" @click="removeReading(index)"><UiIcon name="close" :size="14" /></button>
            </div>
            <button type="button" class="text-button add-reading" :disabled="readings.length >= 50" @click="addReading">+ {{ t('添加读数', 'Add a reading') }}</button>
            <p v-if="issueFor('readings')" class="field-error">{{ issueFor('readings') }}</p>
            <p class="aside">{{ t('“> 64” 表示测试到 64 µM 仍未见抑制。它保留为边界，不会当成精确值 64。', '“> 64” means no inhibition at 64 µM. It stays a bound, never an exact reading of 64.') }}</p>
          </section>

          <section class="planner-card">
            <header class="card-heading"><span class="step-number">3</span><h2>{{ t('规划设置', 'Plan your comparison') }}</h2></header>
            <fieldset class="decision-options"><legend>{{ t('你希望回答的问题', 'What do you want to decide?') }}</legend>
              <label class="choice" :class="{ selected: decision === 'threshold' }"><input v-model="decision" type="radio" value="threshold"><span><strong>{{ t('比较活性阈值', 'Compare with a threshold') }}</strong><small>{{ t('哪些候选的预测 MIC 低于目标值？', 'Which candidates may fall below your target MIC?') }}</small></span></label>
              <label class="choice" :class="{ selected: decision === 'ranking' }"><input v-model="decision" type="radio" value="ranking"><span><strong>{{ t('比较候选排序', 'Compare candidate ranking') }}</strong><small>{{ t('哪条候选的预测 MIC 更低？', 'Which candidate has the lowest predicted MIC?') }}</small></span></label>
            </fieldset>
            <p v-if="decision === 'ranking'" class="aside">{{ t('参考读数只会调整整体偏移，不会改变这个模型中的候选排序。', 'Reference readings adjust the overall offset; they do not change candidate ranking in this model.') }}</p>
            <div class="field-row"><label v-if="decision === 'threshold'" class="field"><span>{{ t('MIC 阈值（µM）', 'MIC threshold (µM)') }}</span><input v-model.number="thresholdUm" type="number" min="0.000001" step="any"></label><label class="field"><span>{{ t('下一步测量数量', 'Next measurements') }}</span><input v-model.number="budget" type="number" min="0" max="10" step="1"><small>{{ t('0–10 条建议', '0–10 suggestions') }}</small></label></div>
            <p v-if="issueFor('settings')" class="field-error">{{ issueFor('settings') }}</p>
            <details class="advanced"><summary>{{ t('测量选择策略', 'Measurement selection strategy') }}</summary><label class="field"><span>{{ t('选择策略', 'Selection strategy') }}</span><select v-model="selectionPolicy"><option value="greedy_mean">{{ t('预测均值基线', 'Predicted mean baseline') }}</option><option value="random">{{ t('随机基线', 'Random baseline') }}</option><option value="target_contrast_weighted">{{ t('对比信息（实验性）', 'Target contrast (experimental)') }}</option></select><small>{{ t('假设相同测量成本。实验性策略尚未证明优于随机，基线也不保证最优。', 'Assumes equal measurement costs. The experimental strategy has not established superiority over random; no policy guarantees optimal choices.') }}</small></label></details>
          </section>
        </fieldset>
        <div class="planner-submit"><button class="primary" type="submit" :disabled="!usable || busy"><LoaderCircle v-if="busy" :size="16" class="spin" /><span>{{ busy ? t('正在规划…', 'Building your plan…') : plan ? t('更新规划', 'Update plan') : t('创建测量规划', 'Create measurement plan') }}</span></button><button type="button" class="text-button" :disabled="busy" @click="clearDraft">{{ t('清空', 'Clear') }}</button></div>
        <p class="aside" aria-live="polite">{{ usable ? t('输入保存在此浏览器中。下载结果可保留规划副本。', 'Inputs are kept in this browser. Download your result to keep a copy.') : t('完成上述输入后即可生成规划。', 'Complete the inputs above to create a plan.') }}</p>
        <p v-if="error" class="planner-error" role="alert">{{ error }}</p>
      </form>

      <aside v-if="!plan" class="planner-empty">
        <div class="empty-plan-icon"><FlaskConical :size="28" /></div><span class="eyebrow">{{ t('规划预览', 'Your plan, at a glance') }}</span>
        <h2>{{ t('让下一次测量更有依据', 'Make your next measurement count.') }}</h2>
        <p>{{ t('填写左侧内容后，这里会展示：', 'Once your inputs are ready, you will see:') }}</p>
        <ul><li><Check :size="16" /><span>{{ t('每条候选的 MIC 估计与不确定区间', 'MIC estimates and uncertainty for each candidate') }}</span></li><li><Check :size="16" /><span>{{ t('已有读数如何影响判断', 'How your readings change the comparison') }}</span></li><li><Check :size="16" /><span>{{ t('下一步建议测什么，以及为什么', 'What to measure next, and why') }}</span></li></ul>
        <div class="empty-plan-note"><strong>{{ t('模型建议，不是实验结论', 'Model guidance, not experimental findings') }}</strong><p>{{ t('阈值和预算是情景参数。结果不能证明活性、安全性或特定条件下的表现；边界读数的更新使用近似方法。', 'Threshold and budget are scenario settings. Predictions do not establish activity, safety or performance in specific conditions. Updates for bounded readings are approximate.') }}</p></div>
      </aside>
      <div class="planner-result" v-else ref="resultPanel" tabindex="-1" :aria-label="t('测量规划结果', 'Measurement plan results')">
        <header class="result-heading"><div><span class="eyebrow">{{ t('测量规划', 'Your measurement plan') }}</span><h2>{{ resultInput?.candidates?.[0]?.organism }}</h2><p>{{ plan.candidates.length }} {{ t('条候选', plan.candidates.length === 1 ? 'candidate' : 'candidates') }} · {{ plan.study_state.reference_readings_used }} {{ t('条读数', plan.study_state.reference_readings_used === 1 ? 'reading' : 'readings') }}<template v-if="plan.decision === 'threshold'"> · MIC ≤ {{ plan.threshold_um }} µM</template></p></div><button type="button" class="download-plan" @click="downloadPlan"><Download :size="16" />{{ t('下载', 'Download') }}</button></header>
        <p v-if="stale" class="stale-plan" role="status">{{ t('输入已更改。这里仍显示上次结果；点击“更新规划”重新计算。', 'Inputs have changed. This is the previous result; choose Update plan to recalculate.') }}</p>
        <p v-if="resultExample" class="example-note">{{ t('此结果基于演示输入，不代表实验数据。', 'This result uses illustrative inputs, not experimental data.') }}</p>

        <p class="aside">{{ t('MIC 为模型估计，不是实测浓度；请结合预测区间和目标适用范围解读。', 'MIC values are model estimates, not measured concentrations; interpret them with the predictive interval and target scope.') }}</p>
        <p v-if="plan.context_scope" class="aside">{{ t('环境适用范围：模型使用菌种及其类别，未独立编码菌株、培养基或盐浓度。参考读数可调整研究环境的整体偏移，但不构成高盐条件下 MIC 的验证。', 'Context scope: the model uses organism and class, without separate strain, medium or salt-concentration features. Reference readings can adapt a study-level offset; this does not validate MIC under high-salt conditions.') }}</p>
        <div class="state-card">
          <h3>{{ t('模型如何适配这些读数', 'How the model adapts to your readings') }}</h3>
          <dl>
            <div><dt>{{ t('实验室偏移', 'Laboratory offset') }}</dt>
              <dd>{{ fixed(plan.study_state.study_offset_log2) }}
                <small>{{ t('个倍比稀释 ±', 'doublings ±') }} {{ fixed(plan.study_state.study_offset_sd_log2) }}</small></dd></div>
            <div><dt>{{ t('用到的读数', 'Readings used') }}</dt>
              <dd>{{ plan.study_state.reference_readings_used }}
                <small v-if="plan.study_state.censored_reference_readings">
                  {{ t('其中边界读数', 'of which bounds') }} {{ plan.study_state.censored_reference_readings }}</small></dd></div>
            <div><dt>{{ t('研究内残差尺度', 'Within-study scale') }}</dt>
              <dd>{{ fixed(plan.study_state.within_study_sigma_log2) }}<small>log₂ µM</small></dd></div>
          </dl>
          <p class="aside">{{ plan.study_state.what_the_offset_means }}</p>
        </div>

        <div class="candidate-table-wrap" tabindex="0" :aria-label="t('候选比较表', 'Candidate comparison table')"><table class="candidate-plan">
          <thead><tr>
            <th>{{ t('候选', 'Candidate') }}</th>
            <th>{{ t('预测 MIC (µM)', 'Predicted MIC (µM)') }}</th>
            <th>{{ t('68% 区间', '68% interval') }}</th>
            <th v-if="plan.decision === 'threshold'">{{ t('低于阈值的概率', 'P(at or below threshold)') }}</th>
            <th v-if="plan.decision === 'threshold'">{{ t('判定', 'Call') }}</th>
          </tr></thead>
          <tbody><tr v-for="row in plan.candidates" :key="row.sequence">
            <td class="sequence">{{ row.sequence }}</td>
            <td class="numeric">{{ fixed(row.predicted_mic_um) }}</td>
            <td class="numeric">{{ fixed(row.central_68_percent_um?.[0]) }} – {{ fixed(row.central_68_percent_um?.[1]) }}</td>
            <td v-if="plan.decision === 'threshold'" class="numeric">{{ percent(row.probability_at_or_below_threshold) }}</td>
            <td v-if="plan.decision === 'threshold'">
              <span v-if="!row.determined" class="badge undetermined">{{ t('未确定', 'Not established') }}</span>
              <span v-else-if="row.called_active" class="badge active">{{ t('低于阈值', 'At or below') }}</span>
              <span v-else class="badge inactive">{{ t('高于阈值', 'Above') }}</span>
            </td>
          </tr></tbody>
        </table></div>

        <div class="recommendation" v-if="plan.decision === 'ranking'">
          <h3>{{ t('预测均值最低的候选', 'Lowest predicted MIC') }}</h3>
          <p><strong class="sequence">{{ plan.recommendation.sequence }}</strong>
            <span>{{ t('领先第二名', 'ahead of the runner-up by') }}
              {{ fixed(plan.recommendation.margin_over_runner_up_log2) }}
              {{ t('个倍比稀释', 'doublings') }}</span></p>
          <p class="aside">{{ plan.recommendation.note }}</p>
        </div>
        <div class="recommendation" v-else>
          <h3>{{ t('与阈值的比较', 'Threshold comparison') }}</h3>
          <p v-if="plan.recommendation.called_active.length">
            {{ t('低于阈值：', 'At or below the threshold: ') }}
            <strong class="sequence">{{ plan.recommendation.called_active.join(', ') }}</strong></p>
          <p v-if="plan.recommendation.undetermined.length">
            {{ t('证据不足，未判定：', 'Not established: ') }}
            <strong class="sequence">{{ plan.recommendation.undetermined.join(', ') }}</strong></p>
          <p class="aside">{{ plan.recommendation.note }}</p>
        </div>

        <p v-if="!plan.next_measurements?.length" class="aside">{{ t('本次未请求或未返回下一步测量建议。', 'No next measurements were requested or returned for this plan.') }}</p>
        <div class="next" v-if="plan.next_measurements?.length">
          <h3>{{ t('下一步测量建议', 'Suggested next measurements') }}</h3>
          <p v-if="plan.selection_policy" class="aside">{{ plan.selection_policy.name }} · {{ plan.selection_policy.status }}</p>
          <ol>
            <li v-for="(row, index) in plan.next_measurements" :key="index">
              <p><strong class="sequence">{{ row.sequence }}</strong>
                <span class="against">{{ t('对', 'against') }} {{ row.organism }}</span></p>
              <p class="aside">{{ t('检出上限会遮住的部分之后，这条测量仍保留',
                                    'Estimated information retained after censoring:') }}
                <strong>{{ percent(row.retained_after_detection_bound) }}</strong>
                <template v-if="row.detection_bound_um">
                  ({{ t('上限', 'bound') }} {{ fixed(row.detection_bound_um) }} µM)</template></p>
              <ul class="bears">
                <li v-for="(bear, position) in row.bears_on" :key="position">
                  <span class="sequence">{{ bear.candidate }}</span>
                  <span>{{ t('仍未定', 'still unsettled') }} {{ percent(bear.still_unsettled) }}</span>
                </li>
              </ul>
              <p class="why">{{ row.why }}</p>
            </li>
          </ol>
        </div>

        <details class="limits">
          <summary>{{ t('这些数字不能用来做什么', 'What these numbers cannot be used for') }}</summary>
          <ul><li v-for="(limit, index) in plan.limits" :key="index">{{ limit }}</li></ul>
          <p class="aside">{{ t('预测来自 r =', 'Predictions from r =') }}
            {{ plan.model.prediction_study_basis_dimension }},
            {{ t('测量建议来自 r =', 'suggestions from r =') }}
            {{ plan.model.planning_study_basis_dimension }} — {{ plan.model.why_two }}</p>
        </details>
      </div>
    </div>
  </section>
</template>

<style scoped>
.planner{width:100%;max-width:1240px;margin:0 auto;padding:32px clamp(18px,3vw,42px) 48px;color:var(--ink)}
.planner-heading{margin-bottom:28px}.planner-kicker{display:flex;align-items:center;gap:8px;color:var(--accent);font-size:12px}.experimental{margin-left:4px;border:1px solid var(--line);padding:3px 7px;border-radius:5px;font-size:10px;color:var(--muted)}
.planner-heading h1{font-size:clamp(25px,3vw,34px);font-weight:550;letter-spacing:-.035em;line-height:1.2;margin:13px 0 10px}.planner-heading p{margin:0;max-width:65ch;color:var(--secondary);font-size:14px;line-height:1.7}
.planner-body{display:grid;grid-template-columns:minmax(350px,1fr) minmax(0,1.05fr);gap:24px;align-items:start}.planner-form,.planner-inputs{display:flex;flex-direction:column;gap:16px;min-width:0}.planner-inputs{border:0;padding:0;margin:0}.planner-inputs:disabled{opacity:.65}
.planner-card{display:flex;flex-direction:column;gap:17px;border:1px solid var(--line);border-radius:15px;background:var(--paper);padding:22px;min-width:0}.card-heading{display:flex;align-items:center;gap:9px}.card-heading h2{font-size:15px;font-weight:550;margin:0}.step-number{display:grid;place-items:center;width:23px;height:23px;border:1px solid var(--line);border-radius:50%;font-size:11px;color:var(--muted);flex-shrink:0}.card-heading .text-button,.optional{margin-left:auto}.optional{font-size:11px;color:var(--muted)}
.field{display:flex;flex-direction:column;gap:8px;min-width:0}.field>span{display:flex;align-items:center;justify-content:space-between;font-size:12px;font-weight:500;gap:5px}.field small{font-size:11px;font-weight:400;line-height:1.5;color:var(--muted)}
.field input,.field textarea,.field select,.reading input,.reading select{width:100%;min-width:0;font:inherit;font-size:13px;color:var(--ink);background:var(--paper);border:1px solid var(--line);border-radius:8px;padding:10px 11px;line-height:1.4}.field input:focus,.field textarea:focus,.field select:focus,.reading input:focus,.reading select:focus{outline:2px solid color-mix(in srgb,var(--accent) 65%,transparent);outline-offset:1px}
.field textarea{resize:vertical;font-family:var(--mono,ui-monospace,monospace);letter-spacing:.03em;line-height:1.7}.field-row{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.section-help{margin:0;font-size:12px;line-height:1.65;color:var(--secondary)}
.decision-options{border:0;padding:0;margin:0;display:flex;flex-direction:column;gap:8px;min-width:0}.decision-options legend{font-size:12px;margin-bottom:9px}.choice{display:flex;align-items:flex-start;gap:9px;border:1px solid var(--line);border-radius:9px;padding:12px;cursor:pointer}.choice.selected{border-color:color-mix(in srgb,var(--accent) 60%,var(--line));background:color-mix(in srgb,var(--accent) 5%,var(--paper))}.choice input{margin:3px 0 0;accent-color:var(--accent);flex-shrink:0}.choice strong{display:block;font-size:12px;font-weight:500}.choice small{display:block;font-size:11px;line-height:1.5;color:var(--muted);margin-top:4px}
.reading,.reading-labels{display:grid;grid-template-columns:minmax(0,1fr) 55px 76px 26px;gap:6px;align-items:center}.reading{margin-top:-6px}.reading input:first-child{font-family:var(--mono,ui-monospace,monospace);font-size:11px}.reading input,.reading select{padding:9px 6px}.reading-labels{font-size:10px;color:var(--muted);margin-bottom:-4px}.reading .icon-button{width:26px;padding:0}.add-reading{align-self:flex-start;margin-top:-6px}
.text-button{display:inline-flex;align-items:center;gap:4px;border:0;background:transparent;color:var(--accent);font-size:12px;padding:3px 0;cursor:pointer}.text-button:hover{text-decoration:underline}.text-button:disabled{opacity:.4;cursor:default}.advanced{border-top:1px solid var(--line);padding-top:14px}.advanced summary{font-size:12px;color:var(--secondary);cursor:pointer}.advanced .field{margin-top:14px}.aside{margin:0;font-size:11.5px;line-height:1.65;color:var(--muted)}.field-error,.field .field-error{font-size:11.5px;line-height:1.6;color:var(--warn);margin:0}.planner-error{font-size:13px;line-height:1.6;color:var(--warn);margin:0;padding:12px;border:1px solid var(--line);border-radius:8px}
.planner-submit{display:flex;align-items:center;gap:18px}.primary{display:inline-flex;align-items:center;justify-content:center;gap:8px;flex:1;font:inherit;font-size:13px;font-weight:500;padding:13px 16px;border-radius:9px;border:1px solid var(--accent);background:var(--accent);color:var(--paper);cursor:pointer}.primary:disabled{opacity:.4;cursor:default}.spin{animation:planner-spin 1s linear infinite}@keyframes planner-spin{to{transform:rotate(360deg)}}
.planner-empty{position:sticky;top:24px;border:1px solid var(--line);border-radius:16px;padding:32px;background:color-mix(in srgb,var(--accent) 3%,var(--paper))}.empty-plan-icon{width:58px;height:58px;display:grid;place-items:center;background:color-mix(in srgb,var(--accent) 10%,var(--paper));color:var(--accent);border-radius:16px;margin-bottom:24px}.eyebrow{display:block;font-size:10px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}.planner-empty h2{font-size:24px;line-height:1.25;font-weight:500;letter-spacing:-.025em;max-width:20ch;margin:13px 0}.planner-empty>p{font-size:13px;line-height:1.6;color:var(--secondary)}.planner-empty ul{list-style:none;padding:8px 0 0;margin:0;display:grid;gap:18px}.planner-empty li{display:flex;align-items:flex-start;gap:10px;font-size:12px;line-height:1.6;color:var(--secondary)}.planner-empty li svg{margin-top:2px;color:var(--accent);flex-shrink:0}.empty-plan-note{border-top:1px solid var(--line);margin-top:28px;padding-top:20px}.empty-plan-note strong{font-size:12px;font-weight:500}.empty-plan-note p{font-size:11.5px;line-height:1.7;color:var(--muted);margin:7px 0 0}
.planner-result{display:flex;flex-direction:column;gap:18px;min-width:0;outline:none}.result-heading{display:flex;align-items:flex-start;gap:12px;padding:5px 0 16px;border-bottom:1px solid var(--line)}.result-heading>div{flex:1;min-width:0}.result-heading h2{font-size:21px;font-weight:500;margin:7px 0;overflow-wrap:anywhere}.result-heading p{font-size:12px;line-height:1.6;color:var(--muted);margin:0}.download-plan{display:flex;align-items:center;gap:6px;border:1px solid var(--line);border-radius:8px;padding:8px 10px;background:var(--paper);font-size:12px;cursor:pointer}.stale-plan,.example-note{font-size:12px;line-height:1.6;border-left:2px solid var(--accent);background:color-mix(in srgb,var(--accent) 6%,var(--paper));padding:10px 12px;margin:0;color:var(--secondary)}
.planner-result h3{margin:0 0 12px;font-size:14px;font-weight:550}.state-card,.recommendation,.next,.limits{border:1px solid var(--line);border-radius:12px;padding:18px;background:var(--paper);min-width:0}.state-card dl{display:flex;flex-wrap:wrap;gap:16px 24px;margin:0 0 14px}.state-card dt{font-size:11px;color:var(--muted)}.state-card dd{margin:5px 0 0;font-size:18px;font-variant-numeric:tabular-nums}.state-card dd small{display:block;margin-top:4px;font-size:10px;color:var(--muted)}
.candidate-table-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:12px}.candidate-plan{width:100%;border-collapse:collapse;font-size:12px}.candidate-plan th{text-align:left;font-weight:500;color:var(--muted);font-size:10px;line-height:1.5;padding:11px;background:var(--paper);border-bottom:1px solid var(--line)}.candidate-plan td{padding:12px 11px;border-bottom:1px solid var(--line);line-height:1.5}.candidate-plan tr:last-child td{border:0}.candidate-plan .numeric{font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}.sequence{font-family:var(--mono,ui-monospace,monospace);font-size:11px;letter-spacing:.02em;overflow-wrap:anywhere}.candidate-plan td.sequence{min-width:100px;max-width:190px}
.badge{display:inline-block;font-size:10px;padding:3px 7px;border-radius:5px;border:1px solid var(--line);line-height:1.4}.badge.undetermined{color:var(--warn)}.badge.active{color:var(--ok)}.recommendation p,.next p{margin:0 0 7px;font-size:12px;line-height:1.65}.recommendation .sequence{margin-right:6px}.next ol{margin:14px 0 0;padding-left:20px;display:flex;flex-direction:column;gap:18px}.next .against{font-size:11px;color:var(--muted)}.bears{margin:7px 0;padding:0;list-style:none;display:flex;flex-wrap:wrap;gap:6px 12px}.bears li{display:flex;flex-wrap:wrap;gap:5px;font-size:11px;color:var(--muted)}.why{font-size:11.5px;line-height:1.6;color:var(--muted)}.limits summary{font-size:12px;cursor:pointer}.limits ul{margin:12px 0;padding-left:18px;display:flex;flex-direction:column;gap:8px}.limits li{font-size:11.5px;line-height:1.6;color:var(--muted)}
@media(max-width:1050px){.planner-body{grid-template-columns:1fr}.planner-empty{position:static;padding:24px}.planner-empty h2{max-width:none}.planner-empty ul{gap:10px}.planner-result{scroll-margin-top:20px}}
@media(max-width:600px){.planner{padding:24px 16px 36px}.planner-heading{margin-bottom:20px}.planner-card{padding:17px;gap:15px}.planner-kicker{font-size:10px}.planner-body{gap:20px}.reading,.reading-labels{grid-template-columns:minmax(0,1fr) 48px 65px 24px;gap:5px}.reading input:first-child{font-size:10px}.field-row{gap:10px}.result-heading h2{font-size:19px}.planner-empty{padding:24px}.planner-empty h2{font-size:22px}}
</style>
