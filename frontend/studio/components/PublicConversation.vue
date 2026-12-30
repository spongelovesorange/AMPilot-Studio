<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import BrandLogo from './BrandLogo.vue';
import BrandMark from './BrandMark.vue';
import PublicMarkdown from './PublicMarkdown.vue';
import { ArrowDown, ArrowUpRight, Check, ChevronRight, FileText, FlaskConical, List, X } from './icons';
import { activityLabel, type PublicLink } from '../lib/public-conversation';
import '../styles/public-conversation.css';
import { publicExamples } from '../lib/public-examples';
type Row = Record<string, any>;
const props = defineProps<{ caseId: string; embedded?: boolean }>();
const emit = defineEmits<{'new-research':[opening: string]}>();
const data = ref<Row | null>(null), error = ref(''), activeTurn = ref('turn-1'), navigation = ref(false);
const selected = ref<Row | null>(null), dialog = ref<HTMLDialogElement>(), reader = ref<HTMLElement>();
const noticeOpen = ref(false), copyStatus = ref('');
const example = publicExamples.find(item => item.id === props.caseId);
const base = `/public/examples/${example?.id || 'cheese-film'}/`;
// The question that started THIS conversation, offered as the opening of the visitor's own.
const opening = example?.opening || '';
const shownCandidates = computed(() => selected.value?.rows || data.value?.candidates || []);
const shownEvaluation = computed(() => selected.value?.rows || data.value?.evaluation || []);
const documentFigures = computed(() => Array.from(String(selected.value?.content || '').matchAll(/!\[[^\]]*\]\(figure:(research_[a-f0-9]{20})\)/g)).map(m => data.value?.figures?.[m[1]]).filter(Boolean));
const isSelected = (q: Row, option: Row) => q.response.trim() === option.label.trim() || q.response.trim().startsWith(option.label.trim() + '\n');
const materials = computed(() => data.value?.materials || [{ title: 'Plasmid map', href: base + 'plasmid.html' }, { title: 'Chemical synthesis', href: base + 'synthesis.html' }, { title: 'Final report', href: base + 'report.html' }]);
function figure(o: Row) { return o.figure || (['synthesis', 'plasmid'].includes(o.kind) ? { src: base + o.kind + '.svg', alt: o.title, caption: o.kind === 'synthesis' ? 'Chemical synthesis design · proposed material specifications' : 'Recombinant design · coordinates from the saved GenBank' } : null); }
let scrollFrame = 0, previousFocus: HTMLElement | null = null;
const controller = new AbortController();
const turns = computed<Row[]>(() => data.value?.turns || []);
const messageCount = computed(() => data.value?.turns.reduce((sum: number, turn: Row) => sum + turn.messages.length, 0) || 0);
const activityCount = (turn: Row) => turn.activity.filter((e: Row) => e.kind === 'tool.completed').length;
const answerId = (q: Row) => data.value?.turns.flatMap((t: Row) => t.messages).find((m: Row) =>
  m.role === 'user' && m.created >= q.created && m.text.trim() === q.response.trim())?.id;
const originalModel = (value: string) => value.replaceAll('claude-sonnet-5-5', 'Claude Sonnet 5.5').replaceAll('gpt-5.4-mini-2026-03-17', 'GPT-5.4 mini').replaceAll('gpt-6.1-sol', 'GPT-6.1 Sol');
function time(value: string) { return new Date(value).toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', timeZone: 'America/New_York' }); }
function trackTurn() {
  cancelAnimationFrame(scrollFrame);
  scrollFrame = requestAnimationFrame(() => {
    const container = reader.value;
    if (!container) return;
    const sections = Array.from(container.querySelectorAll<HTMLElement>('.shared-turn'));
    const top = container.getBoundingClientRect().top + 48;
    let current: HTMLElement | undefined = sections[0];
    for (const section of sections) {
      if (section.getBoundingClientRect().top > top) break;
      current = section;
    }
    if (container.scrollHeight - container.scrollTop - container.clientHeight < 2) current = sections.at(-1);
    if (current) activeTurn.value = current.id;
  });
}
function jump(id: string) {
  navigation.value = false; activeTurn.value = id;
  history.replaceState(null, '', `/#${props.embedded ? 'shared' : 'example'}/${props.caseId}?turn=${encodeURIComponent(id)}`);
  nextTick(() => { const node = document.getElementById(id); node?.scrollIntoView({ block: 'start', behavior: 'instant' }); node?.focus({ preventScroll: true }); });
}
function toAnswer(q: Row) {
  const id = answerId(q); if (!id) return;
  const node = document.getElementById(id); node?.scrollIntoView({ block: 'center', behavior: 'instant' }); node?.focus({ preventScroll: true });
}
async function show(value: Row) {
  previousFocus = document.activeElement as HTMLElement;
  selected.value = value;
  await nextTick(); dialog.value?.showModal();
}
function close() { dialog.value?.close(); }
function closed() { selected.value = null; previousFocus?.focus({ preventScroll: true }); }
function open(link: PublicLink) {
  if (!data.value) return;
  if (link.kind === 'source') {
    const source = data.value.sources[link.id];
    if (source) show({ kind: 'source', ...source });
  } else if (link.kind === 'document') {
    const doc = data.value.documents[link.id];
    if (doc) show(doc.html_url ? { kind: 'page', title: doc.title, url: doc.html_url } : { kind: 'document', ...doc });
  } else if (link.kind === 'candidates') show({ kind: 'candidates', title: 'Original candidate batch', rows:data.value.candidate_sets?.[link.id], download:data.value.files?.[link.id] });
  else if (link.kind === 'file') {
    const url = data.value.files[link.id];
    if (url) window.open(url, '_blank', 'noopener,noreferrer');
  }
  else if (link.kind === 'sequence') {
    if (data.value.sequences?.[link.id]) show({ kind: 'page', title: 'Reference plasmid map', url: data.value.sequences[link.id] });
    else if (link.id === 'file_f68ce032de5b4dd5becb') window.open(data.value.files[link.id], '_blank', 'noopener,noreferrer');
    else show({ kind: 'page', title: 'Interactive plasmid map', url: base + 'plasmid.html' });
  } else if (link.kind === 'research') {
    const turn = data.value.turns.find((t: Row) => t.outputs.some((o: Row) => o.id === link.id));
    if (turn) { close(); jump(turn.id); }
    else show({ kind: 'page', title: 'Candidate comparison and final report', url: base + 'report.html' });
  }
}
function output(o: Row) {
  if (o.document_id) open({ kind: 'document', id: o.document_id });
  else if (o.kind === 'evaluation') show({ kind: 'evaluation', title: o.title, rows:data.value?.evaluations?.[o.id] });
  else if (o.kind === 'generation') show({ kind: 'candidates', title: o.title, rows:data.value?.candidate_sets?.[o.file_id], download:data.value?.files?.[o.file_id] });
  else show({ kind: 'page', title: o.title, url: o.href || base + 'report.html#film' });
}
async function copyLink() {
  try { await navigator.clipboard.writeText(location.href); copyStatus.value = 'Link copied'; }
  catch { copyStatus.value = 'Copy the address from your browser'; }
}
onMounted(async () => {
  if (!example) { error.value = 'This shared conversation is not available.'; return; }
  try {
    const response = await fetch(base + 'conversation.json', { credentials: 'omit', signal: controller.signal });
    if (!response.ok) throw Error('The shared conversation could not be loaded. Please reload this page.');
    const record = await response.json();
    if (record.schema !== 'ampilot.public-conversation.v1' || !record.turns?.length) throw Error('The shared conversation is incomplete.');
    data.value = record; document.title = record.title + ' · Shared conversation · AMPilot';
    await nextTick();
    const requested = new URLSearchParams(location.hash.split('?')[1] || '').get('turn');
    if (requested && record.turns.some((t: Row) => t.id === requested)) {
      await Promise.all(Array.from(reader.value!.querySelectorAll('img')).map(img => img.decode().catch(() => {})));
      if (!controller.signal.aborted) jump(requested);
    }
  } catch (e: any) { if (e.name !== 'AbortError') error.value = e.message; }
});
onBeforeUnmount(() => { controller.abort(); cancelAnimationFrame(scrollFrame); if (props.embedded) document.title = 'AMPilot · Your research partner'; });
</script>

<template>
  <div class="public-chat" :class="{'is-embedded':embedded}">
    <div v-if="error || !data" class="shared-loading" role="status"><BrandMark :size="58" /><h1>{{ error || 'Opening the shared conversation…' }}</h1><a href="/">Go to AMPilot</a></div>
    <template v-else>
      <button v-if="!embedded && navigation" class="shared-scrim" aria-label="Close conversation navigation" @click="navigation = false"></button>
      <aside v-if="!embedded" class="shared-sidebar" :class="{ 'is-open': navigation }" aria-label="Conversation steps">
        <a class="shared-logo" href="/" aria-label="AMPilot home"><BrandLogo /></a>
        <div class="shared-sidebar-heading"><span>SHARED CONVERSATION</span><h1>{{ data.title }}</h1><p>{{ data.subtitle || 'Chemical synthesis + recombinant production' }}</p></div>
        <nav><button v-for="(turn, i) in turns" :key="turn.id" :aria-current="activeTurn === turn.id ? 'step' : undefined" @click="jump(turn.id)"><span>{{ String(i + 1).padStart(2, '0') }}</span><strong>{{ turn.title }}</strong></button></nav>
        <div class="shared-sidebar-bottom"><a :href="data.materials_url || base" :download="data.materials_url ? '' : undefined" :target="data.materials_url ? undefined : '_blank'" rel="noopener"><FileText :size="16" />All design materials<ArrowUpRight :size="14" /></a><a :href="opening ? '/#new?from=' + caseId : '/'">Start your own research<ArrowUpRight :size="14" /></a></div>
      </aside>
      <main class="shared-main">
        <header class="shared-header"><button v-if="!embedded" class="shared-menu" aria-label="Open conversation navigation" @click="navigation = !navigation"><List :size="20" /></button><div><strong>{{ data.title }}</strong><span>{{ embedded ? 'Completed team conversation · Read only' : 'Public example · Read only' }}</span></div><label v-if="embedded" class="shared-step-select"><span>Conversation step</span><select aria-label="Conversation step" :value="activeTurn" @change="jump(($event.target as HTMLSelectElement).value)"><option v-for="(turn,i) in turns" :key="turn.id" :value="turn.id">{{ String(i+1).padStart(2,'0') }} · {{ turn.title }}</option></select></label><button @click="show({kind:'materials',title:'Saved research materials'})">Materials</button><button @click="copyLink">{{ copyStatus || 'Copy link' }}</button></header>
        <div ref="reader" class="shared-reader" tabindex="-1" @scroll.passive="trackTurn">
          <div class="shared-intro"><div class="shared-eyebrow"><Check :size="14" />{{ data.completion_label || 'Completed computational design' }}</div><h2>Follow the conversation,<br>from question to handoff.</h2><p>{{ messageCount }} messages · {{ data.turns.length }} steps · {{ data.date }}</p><div class="shared-intro-actions"><button @click="jump(data.turns.at(-1).id)">Jump to the conclusion <ArrowDown :size="15" /></button><button :aria-expanded="noticeOpen" @click="noticeOpen = !noticeOpen">About this record</button></div><p v-if="noticeOpen" class="shared-notice">{{ data.notice }}</p></div>
          <section v-for="(turn, i) in turns" :id="turn.id" :key="turn.id" class="shared-turn" tabindex="-1" :aria-label="`Step ${i + 1}: ${turn.title}`">
            <div class="shared-step-label"><span>{{ String(i + 1).padStart(2, '0') }}</span><h2>{{ turn.title }}</h2><time>{{ time(turn.created) }} ET</time></div>
            <template v-for="message in turn.messages" :key="message.id">
              <article v-if="message.role === 'user'" :id="message.id" class="shared-user" tabindex="-1"><div class="shared-speaker">User</div><div class="shared-user-bubble"><PublicMarkdown :text="message.text" @open="open" /></div></article>
              <article v-else :id="message.id" class="shared-assistant" tabindex="-1"><div class="shared-agent-heading"><BrandMark :size="30" /><strong>AMPilot</strong><span>{{ originalModel(turn.model) }}</span></div>
                <details v-if="turn.activity.length" class="shared-activity"><summary><ChevronRight :size="14" />View activity <span>{{ activityCount(turn) }} completed tool calls</span></summary><ol><li v-for="event in turn.activity" :key="event.id" :class="{ 'is-commentary': event.kind === 'agent.commentary' }"><time>{{ time(event.created) }}</time><div v-if="event.kind === 'agent.commentary'"><span class="shared-activity-kind">Agent update</span><PublicMarkdown :text="event.text" @open="open" /></div><div v-else><strong>{{ activityLabel(event.name) }}</strong><span class="shared-tool-state">{{ event.kind === 'tool.completed' ? 'Completed' : event.kind === 'tool.failed' ? 'Needed correction' : 'Started' }}</span><p v-if="event.summary">{{ event.summary }}</p></div></li></ol></details>
                <PublicMarkdown :text="message.text" @open="open" />
              </article>
            </template>
            <div v-if="turn.outputs.length" class="shared-outputs" aria-label="Saved outputs from this step"><span class="shared-eyebrow">Saved in this step</span><div class="shared-output-grid"><div v-for="(o, index) in turn.outputs" :key="index" class="shared-output-group" :class="{ 'has-figure': !!figure(o) }"><button class="shared-output" @click="output(o)"><FileText v-if="o.kind === 'document'" :size="19" /><FlaskConical v-else :size="19" /><span><strong>{{ o.title }}</strong><small>{{ o.document_id ? `Saved v${o.saved_version} · opens latest v${o.current_version}` : o.kind === 'plasmid' ? 'Interactive map · GenBank download' : o.kind === 'synthesis' ? 'Route diagram · material specifications' : o.kind === 'evaluation' ? `Open the saved calculated descriptors for ${(data.evaluations?.[o.id] || data.evaluation).length} candidates` : o.kind === 'generation' ? `Open the original ${(data.candidate_sets?.[o.file_id] || data.candidates).length}-candidate table` : o.kind === 'figure' ? 'Saved figure · open the report' : 'Open the formulation comparison' }}</small></span><ArrowUpRight :size="16" /></button><figure v-if="figure(o)" class="shared-inline-figure" :data-diagram="o.kind"><img :src="figure(o).src" :alt="figure(o).alt" decoding="async" /><figcaption><span>{{ figure(o).caption }}</span><a :href="figure(o).src" download>Download SVG</a></figcaption></figure></div></div></div>
            <section v-for="q in turn.questions" :key="q.id" class="shared-question" :data-question="q.id"><div class="shared-eyebrow">{{ q.status === 'answered' ? 'Answered in the next user message' : 'Clarified later in the conversation' }}</div><h3>{{ q.title }}</h3><PublicMarkdown v-if="q.why" :text="q.why" @open="open" /><details v-if="Object.keys(q.brief).length" class="shared-brief"><summary>Design brief at this step</summary><dl><template v-for="(value, key) in q.brief" :key="key"><dt>{{ String(key).replaceAll('_', ' ') }}</dt><dd>{{ Array.isArray(value) ? value.join(' · ') : value }}</dd></template></dl></details><div v-if="q.recommendation" class="shared-recommendation"><strong>Agent suggestion</strong><PublicMarkdown :text="q.recommendation" @open="open" /></div><ul class="shared-options"><li v-for="option in q.options" :key="option.label" :class="{ 'was-selected': isSelected(q, option) }"><Check v-if="isSelected(q, option)" :size="16" /><span v-else class="shared-option-dot"></span><span><strong>{{ option.label }}</strong><small>{{ option.description }}</small></span></li></ul><button v-if="q.response && answerId(q)" class="shared-answer-link" @click="toAnswer(q)">See the user’s answer <ArrowDown :size="14" /></button></section>
          </section>
          <section class="shared-end"><Check :size="22" /><h2>End of the shared conversation</h2><p>The full exchange is preserved above. Explore the resulting materials below.</p><div><button v-for="material in materials" :key="material.href" @click="show({ kind: 'page', title: material.title, url: material.href })">{{ material.title }} <ArrowUpRight :size="15" /></button></div></section>
        </div>
        <footer class="shared-composer"><span>This is a shared, read-only conversation.</span><button v-if="embedded" @click="emit('new-research', opening)">Start your own research <ArrowUpRight :size="15" /></button><a v-else :href="opening ? '/#new?from=' + caseId : '/'">Start your own research <ArrowUpRight :size="15" /></a></footer>
      </main>
      <dialog ref="dialog" class="shared-dialog" @close="closed" @click="e => { if (e.target === dialog) close(); }"><template v-if="selected"><header><div><small>{{ selected.kind === 'document' ? `Saved document · latest version ${selected.version}` : 'From this conversation' }}</small><h2>{{ selected.title }}</h2></div><button aria-label="Close material" @click="close"><X :size="22" /></button></header><iframe v-if="selected.kind === 'page'" :src="selected.url" :title="selected.title" sandbox="allow-scripts allow-downloads allow-popups allow-popups-to-escape-sandbox"></iframe><div v-else class="shared-dialog-body"><template v-if="selected.kind === 'document'"><PublicMarkdown :text="selected.content" @open="open" /><figure v-for="f in documentFigures" :key="f.src" class="shared-inline-figure"><img :src="f.src" :alt="f.alt"><figcaption>{{ f.caption }}</figcaption></figure><a v-if="selected.html_url" :href="selected.html_url" download>Download illustrated report</a></template><div v-else-if="selected.kind === 'materials'" class="shared-material-list"><p>The original saved documents, candidate files and figures from this conversation.</p><button v-for="doc in data.documents" :key="doc.id" @click="open({kind:'document',id:doc.id})"><FileText :size="18" /><span>{{ doc.title }}<small>Saved document · v{{ doc.version }}</small></span></button><a v-for="(url,id) in data.files" :key="id" :href="url" download>{{ String(url).split('/').at(-1) }} <ArrowUpRight :size="14" /></a><a v-if="data.materials_url" :href="data.materials_url" download>Download all materials <ArrowUpRight :size="14" /></a></div><template v-else-if="selected.kind === 'source'"><p>{{ selected.year || 'Publication date not recorded' }}</p><p v-if="selected.doi">DOI: {{ selected.doi }}</p><a v-if="selected.url && /^https?:\/\//.test(selected.url)" :href="selected.url" target="_blank" rel="noopener noreferrer">Read the original source <ArrowUpRight :size="15" /></a></template><template v-else-if="selected.kind === 'evaluation'"><p>Saved evaluation at pH 7.4. These are calculated sequence descriptors, not measured activity, toxicity or food-contact safety.</p><div class="shared-table"><table><thead><tr><th>Candidate</th><th>Length</th><th>Formal charge</th><th>Charge at pH 7.4</th><th>Hydrophobic fraction</th><th>Average mass / Da</th><th>Helical moment proxy</th></tr></thead><tbody><tr v-for="c in shownEvaluation" :key="c.candidate_id"><td>{{ c.candidate_id }}</td><td>{{ c.length }}</td><td>{{ c.formal_charge }}</td><td>{{ c.charge }}</td><td>{{ c.hydrophobic_fraction }}</td><td>{{ c.mass_da }}</td><td>{{ c.hydrophobic_moment_alpha_proxy }}</td></tr></tbody></table></div></template><template v-else-if="selected.kind === 'candidates'"><p>Original saved generation output. These sequences are unvalidated computational proposals.</p><a :href="selected.download || base + 'candidates.csv'" download>Download the original CSV</a><div class="shared-table"><table><thead><tr><th>Candidate</th><th>Sequence</th><th>Length</th></tr></thead><tbody><tr v-for="c in shownCandidates" :key="c.candidate_id"><td>{{ c.candidate_id }}</td><td><code>{{ c.sequence }}</code></td><td>{{ c.sequence?.length }}</td></tr></tbody></table></div></template></div></template></dialog>
    </template>
  </div>
</template>
