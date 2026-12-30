<script setup lang="ts">
import { questionIsReady, withQuestionTurns } from '../lib/question-timeline';
import { activityForTask, activityParts } from '../lib/activity-summary';
import { newestPerThing } from '../lib/milestone-cards';
import { watchInterfaceUpdate } from '../lib/interface-update.ts';
import { saveGuestWorkspace } from '../lib/guest-workspace';
import { accountStorage } from '../lib/account-storage';
import { messageAttribution } from '../lib/model-attribution';
import { approveTransfer } from '../lib/model-transport';
const localStorage = accountStorage();
import UiIcon from './UiIcon.vue';
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { PanelLeftClose, PanelLeftOpen, PanelRight, ArrowUpRight, ArrowDown, Square, Paperclip, ChevronDown, ChevronRight, Check, Copy, RotateCcw, FileText, BookOpen, FlaskConical, Settings2, MoreHorizontal, Download, Pencil, Archive, Moon, Sun, LoaderCircle, FolderOpen, ExternalLink, History, Save, FileSpreadsheet, CircleHelp, Waves, Search, Trash, MessageSquare } from './icons';
import Markdown from './Markdown.vue';
import StreamingResponse from './StreamingResponse.vue';
import ResearchOverview from './ResearchOverview.vue';
import ConversationGuide from './ConversationGuide.vue';
import { displayedReply, needsClarification, turnGuidance } from '../lib/turn-guidance.ts';
import SequenceLibrary from './SequenceLibrary.vue';
import { hasResearchWork, perspectiveSeed, sequenceEntries } from '../lib/research-orientation';
import BrandMark from './BrandMark.vue';
import BrandLogo from './BrandLogo.vue';
import AccountMark from './AccountMark.vue';
import ComposerAdd from './ComposerAdd.vue';
import MaterialsOverview from './MaterialsOverview.vue';
import MeasurementPlanner from './MeasurementPlanner.vue';
import '../styles/conversation.css';
import ModelPicker from './ModelPicker.vue';
import ReasoningPicker from './ReasoningPicker.vue';
import { useMotion } from '../lib/motion';
import { anotherPilotPose, derivePilotState, isFreshCompletion, type PilotPose } from '../lib/pilot-state';
import { currentDocument } from '../lib/document-links';
import { publicSourceUrl } from '../lib/source-links';
import ResearchQuestion from './ResearchQuestion.vue';
import FormulationCard from './FormulationCard.vue';
import ResearchMilestones from './ResearchMilestones.vue';
import { conversationLanguage } from '../lib/work-plan';
import { theCardAShortlistAnswers } from '../lib/candidate-choice';

// The states a turn can be picked up from. 'interrupted' is what the server writes when it
// restarts, and it was missing from both the guard and the card: the researcher saw
// "Stopped. Your work is saved." with no button, while the server's own message told them
// they could retry. Four tasks sat like that on the production server.
const RESUMABLE = ['failed', 'cancelled', 'interrupted'];
import ResearchSearch from './ResearchSearch.vue';
import PublicExamples from './PublicExamples.vue';
import FeedbackPanel from './FeedbackPanel.vue';
import { openingFromRoute, publicExamples, sharedResearchId } from '../lib/public-examples';
const PublicConversation = defineAsyncComponent(() => import('./PublicConversation.vue'));
const sharedId = ref('');
import { appendDirection, canSubmit, createOperationScope, uploadValidation } from '../lib/workspace-interaction';
import { applyResearchEvent, mergeResearchSnapshot, mergeResearchActivity, createStreamRecovery, createCoalescedRefresh, groupUnattachedMilestones, resolvedRetryParents } from '../lib/research-events';
import { sourceTitle, progressText, programQuestionText, taskFailureText } from '../lib/display-text';
import '../styles/evidence-search.css';
import '../styles/research-feedback.css';
import '../styles/researcher-input.css';
import '../styles/research-decisions.css';
const ResearchPanel = defineAsyncComponent(() => import('./ResearchPanel.vue'));
const DocumentEditor = defineAsyncComponent(() => import('./DocumentEditor.vue'));
const DocumentReview = defineAsyncComponent(() => import('./DocumentReview.vue'));
const documentReviewOpen = ref(false);
useMotion();
const DecisionEditor = defineAsyncComponent(() => import('./DecisionEditor.vue'));
const decisionEditor = ref<{ decision?: Row; message?: Row; seed?: Row } | null>(null);
const locatedMessage = ref('');
const SequenceExplorer = defineAsyncComponent(() => import('./SequenceExplorer.vue'));
const sequenceTarget = ref(''), sequenceVersion = ref(0);

type Row = Record<string, any>;
const props = withDefaults(defineProps<{ account?: { id: string; username: string; role: string }; accountsEnabled?: boolean; justSignedIn?: boolean }>(), { accountsEnabled: false, justSignedIn: false });
const emit = defineEmits<{ 'sign-out': [] }>();
const trashRows = ref<Row[]>([]), deleteTarget = ref<Row | null>(null), managing = ref(false), accountError = ref(''), accountUsage = ref<Row>({});
const prefix = '/api/studio';
const blank = () => ({ messages: [], tasks: [], sources: [], artifacts: [], attachments: [], proposals: [], decisions: [], measurements: [], questions: [], research_items: [], researcher_notes: [], milestones: [], plan: null, cursor: 0 }) as Row;
const researchId = ref('');
const noteSeed = ref<Row | null>(null);
const noteTarget = ref<{ id: string; token: number } | null>(null);
const researchVisited = ref(false);
const sourceReturn = ref<{ title: string; itemId: string; top: number; trigger: HTMLElement | null } | null>(null);
let noteTargetToken = 0, researchScroll = 0;

const sequenceLibrary = computed(() => sequenceEntries(state.value.research_items, state.value.attachments));
const state = ref<Row>(blank()), status = ref<Row>({}), projects = ref<Row[]>([]), threads = ref<Row[]>([]), legacy = ref<Row[]>([]);
const currentId = ref(''), projectId = ref('local'), draft = ref(''), attached = ref<string[]>([]), sending = ref(false), uploading = ref(false), loading = ref(true);
const selectedModel = ref(localStorage.getItem('ampilot.model') || '');
const selectedEffort = ref(localStorage.getItem('ampilot.reasoning') || 'high');
const effortOptions = computed<string[]>(() => status.value.reasoning_options?.[selectedModel.value] || []);
const requestEffort = computed(() => effortOptions.value.includes(selectedEffort.value) ? selectedEffort.value : undefined);
watch(selectedEffort, value => localStorage.setItem('ampilot.reasoning', value));
const availableModels = computed<string[]>(() => status.value.models || (status.value.model ? [status.value.model] : []));
// Labels also identify historical turns; only the server allowlist enables selection.
// Describe intended use without presenting a one-off latency measurement as a ranking.
const MODELS: Record<string, { name: string; zh: string; en: string }> = {
  'gpt-5.2': { name: 'GPT-5.2', zh: '整理与写作', en: 'Summaries and writing' },
  'gpt-4o': { name: 'GPT-4o', zh: '日常问答与写作', en: 'Everyday questions and writing' },
  'gpt-4.1': { name: 'GPT-4.1', zh: '资料整理与写作', en: 'Summaries and writing' },
  'gpt-4.1-mini': { name: 'GPT-4.1 mini', zh: '日常问答与简短任务', en: 'Everyday questions and short tasks' },
  'o3-mini': { name: 'o3-mini', zh: '推理与比较', en: 'Reasoning and comparisons' },
  'claude-sonnet-4-6': { name: 'Claude Sonnet 4.6', zh: '方案比较与报告写作', en: 'Comparisons and reports' },
  'gpt-5.4-mini': { name: 'GPT-5.4 mini', zh: '通用研究与写作', en: 'General research and writing' },
  'gpt-5.4-mini-2026-03-17': { name: 'GPT-5.4 mini', zh: '通用研究与写作', en: 'General research and writing' },
  'gpt-5-mini': { name: 'GPT-5 mini', zh: '日常问答与简短任务', en: 'Everyday questions and short tasks' },
  'claude-sonnet-5-5': { name: 'Claude Sonnet 5.5', zh: '推荐 · 研究、方案比较与报告写作', en: 'Recommended · Research, design comparisons and reports' },
  'claude-sonnet-5-6': { name: 'Claude Sonnet 5.6', zh: '方案比较与报告写作', en: 'Design comparisons and reports' },
  'gpt-6.1-sol': { name: 'GPT-6.1 Sol', zh: '多步研究、证据比较与报告修改', en: 'Multi-step research, evidence comparison and report revision' },
  'gpt-6.2-sol': { name: 'GPT-6.2 Sol', zh: '资料分析与简短研究问答', en: 'Evidence summaries and short research questions' },
  'claude-haiku-4-5-20251001': { name: 'Claude Haiku 4.5', zh: '快速问答与摘要', en: 'Quick questions and summaries' },
  'claude-haiku-5-5': { name: 'Claude Haiku 5.5', zh: '经济型 · 日常问答与简短研究步骤', en: 'Economy · Everyday questions and short research steps' },
  'glm-5.3-flash': { name: 'GLM-5.3 Flash', zh: '经济型 · 中英文问答与研究步骤', en: 'Economy · Bilingual questions and research steps' },
  'deepseek-v4.1-flash': { name: 'DeepSeek V4.1 Flash', zh: '经济型 · 方案讨论与资料整理', en: 'Economy · Design discussion and evidence summaries' },
  'qwen3.8-flash': { name: 'Qwen3.8 Flash', zh: '经济型 · 中英文问答与写作', en: 'Economy · Bilingual questions and writing' },
  'gemini-3.8-flash': { name: 'Gemini 3.8 Flash', zh: '经济型 · 研究讨论与报告草稿', en: 'Economy · Research discussion and report drafts' },
  'glm-5.3': { name: 'GLM-5.3', zh: '通用研究与写作', en: 'General research and writing' },
  'deepseek-v4-pro': { name: 'DeepSeek V4 Pro', zh: '方案讨论与资料整理', en: 'Design discussion and evidence summaries' },
  'grok-4.7': { name: 'Grok 4.7', zh: '通用研究与写作', en: 'General research and writing' },
  'claude-opus-4-7': { name: 'Claude Opus 4.7', zh: '复杂研究与报告写作', en: 'Complex research and report writing' },
  'kimi-k2.7-code': { name: 'Kimi K2.7 Code', zh: '资料整理与代码任务', en: 'Document review and coding tasks' },
};
// The full model@source remains the selection and is submitted unchanged.
function modelSource(id: string) {
  const match = /^(.+)@(source_([ab]))$/.exec(id);
  if (!match) return null;
  const unencrypted = status.value.unencrypted_sources?.includes(match[2]);
  return {
    id: match[2], unencrypted: !!unencrypted,
    model: match[1],
    label: (uiZh.value ? '来源 ' : 'Source ') + match[3].toUpperCase(),
    detail: unencrypted ? (uiZh.value ? 'HTTP · 研究内容未经加密传输' : 'HTTP · Research sent unencrypted') : '',
  };
}
const activeSource = computed(() => modelSource(selectedModel.value || status.value.model || ''));
function maySend(model: string) {
  if (!model || !availableModels.value.includes(model)) {
    tell(uiZh.value ? '请选择当前可用的模型。' : 'Choose an available model before sending.');
    return false;
  }
  return approveTransfer(modelSource(model), uiZh.value, localStorage, message => window.confirm(message));
}
function modelName(id: string) {
  const source = modelSource(id);
  const model = source?.model || id;
  const name = MODELS[model]?.name || model;
  return source ? `${source.label} · ${name}` : name;
}
const selectedProvider = computed(() => {
  const source = modelSource(selectedModel.value || status.value.model || '');
  return source ? [source.label, source.detail].filter(Boolean).join(' · ') : status.value.provider_host;
});
function attribution(taskId: string) {
  return messageAttribution(state.value.tasks.find((task: Row) => task.id === taskId), modelName, uiZh.value);
}
const modelOptions = computed(() => availableModels.value.map(id => {
  const source = modelSource(id);
  const info = MODELS[source?.model || id];
  const use = uiZh.value ? info?.zh : info?.en;
  const notice = source?.unencrypted ? (uiZh.value ? 'HTTP 明文' : 'Unencrypted HTTP') : '';
  return { id, name: modelName(id), detail: [use, notice].filter(Boolean).join(' · ')
    || (uiZh.value ? '本工作区已启用' : 'Enabled for this workspace') };
}));
const engine = ref(localStorage.getItem('ampilot.engine') || ''), sidebar = ref(window.innerWidth > 850), inspector = ref(false), pane = ref('sources');
watch(pane, async (value, previous) => {
  if (previous === 'research') researchScroll = document.querySelector<HTMLElement>('.research-panel')?.scrollTop || 0;
  if (value === 'research') { researchVisited.value = true; await nextTick(); const panel = document.querySelector<HTMLElement>('.research-panel'); if (pane.value === value && panel) panel.scrollTop = researchScroll; }
  if (value !== 'sources') sourceReturn.value = null;
});
const sourceId = ref(''), fileId = ref(''), docId = ref(''), docText = ref(''), docTitle = ref(''), docVersion = ref(0), docSavedText = ref(''), docSavedTitle = ref(''), docMode = ref('preview'), versions = ref<Row[]>([]), showVersions = ref(false), saving = ref(false);
watch(docId, () => { documentReviewOpen.value = false; });
watch([inspector, pane, docId, sourceId], () => {
  if (!currentId.value || view.value !== 'chat') return;
  const hash = location.hash;
  if (inspector.value && pane.value === 'documents' && docId.value) {
    history.replaceState(null, '', '#document/' + currentId.value + '/' + docId.value);
  } else if (inspector.value && pane.value === 'sources' && sourceId.value) {
    history.replaceState(null, '', '#source/' + currentId.value + '/' + sourceId.value);
  } else if (hash.startsWith('#document/') || hash.startsWith('#source/')) {
    history.replaceState(null, '', '#thread/' + currentId.value);
  }
});
// A lazily loaded panel whose chunk no longer exists on the server. Deploying while a
// researcher has the page open makes every defineAsyncComponent here 404, and the button
// they press then does nothing at all: "记为决策" was pressed ten times against a missing
// DecisionEditor chunk with no message anywhere. Vite raises this event for exactly that.
const staleBuild = ref(false);
const mapping = ref<Row>({}), preview = ref<Row | null>(null), previewing = ref(false), importing = ref(false), trace = ref<Row[]>([]), traceOpen = ref(false), followScroll = ref(true), reconnecting = ref(false);
const modal = ref(''), modalTitle = ref(''), projectNotes = ref(''), projectTitle = ref(''), menu = ref(false), toast = ref(''), error = ref(''), searchText = ref(''), searchCollection = ref('knowledge'), corpusType = ref(''), searching = ref(false), searchResult = ref<Row | null>(null);
const searchScope = ref('local'), searchProvider = ref('europe_pmc'), paperSearchScope = ref('title_abstract'), searchError = ref('');
const dark = ref(window.localStorage.getItem('ampilot.theme') === 'dark');
const view = ref('chat');
const composer = ref<HTMLTextAreaElement>(), fileInput = ref<HTMLInputElement>(), conversation = ref<HTMLElement>();
// The file dialog is narrowed to whichever kind of material was chosen, so a reader
// is not offered a PDF when they said they had a plasmid.
const ALL_FILE_TYPES = '.csv,.tsv,.xlsx,.pdf,.md,.txt,.json,.fasta,.fa,.gb,.gbk,.genbank';
const fileAccept = ref(ALL_FILE_TYPES);
function chooseFiles(accept: string) { fileAccept.value = accept || ALL_FILE_TYPES; nextTick(() => fileInput.value?.click()); }
/** Pasted sequences become a FASTA attachment, with headers supplied when missing. */
function pasteSequences(text: string) {
  const lines = text.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
  const fasta = lines.some(line => line.startsWith('>'))
    ? lines.join('\n')
    : lines.map((line, index) => '>pasted_' + String(index + 1).padStart(2, '0') + '\n' + line).join('\n');
  uploadFiles([new File([fasta + '\n'], 'pasted-sequences.fasta', { type: 'text/plain' })]);
}
let events: EventSource | undefined, refreshTimer: ReturnType<typeof setTimeout> | undefined, toastTimer: ReturnType<typeof setTimeout> | undefined, fetchSerial = 0;
let streamRecovery: ReturnType<typeof createStreamRecovery> | undefined;
let refreshListQueued = false;
const navigationScope = createOperationScope(), listScope = createOperationScope();
const scrollPositions = new Map<string, { top: number; follow: boolean }>();
const answeringId = ref(''), uploadStatus = ref(''), dragDepth = ref(0);
const narrowScreen = ref(window.innerWidth <= 950), mobileSidebar = ref(window.innerWidth <= 850);
const mobileOverlay = computed(() => (mobileSidebar.value && sidebar.value) || (narrowScreen.value && inspector.value && view.value === 'chat'));
function resized() {
  const following = followScroll.value;
  const mobile = window.innerWidth <= 850;
  // A desktop sidebar must not become an inert drawer over an open report when
  // the window narrows or a tablet rotates.
  if (mobile && !mobileSidebar.value) sidebar.value = false;
  narrowScreen.value = window.innerWidth <= 950; mobileSidebar.value = mobile;
  if (following) nextTick(() => { scrollBottom(); });
}
function saveScrollPosition() { if (currentId.value && conversation.value && view.value === 'chat') scrollPositions.set(currentId.value, { top: conversation.value.scrollTop, follow: followScroll.value }); }
async function restoreScrollPosition(id: string) {
  await nextTick(); if (id !== currentId.value || !conversation.value) return;
  const saved = scrollPositions.get(id); followScroll.value = saved?.follow ?? true;
  if (saved && !saved.follow) conversation.value.scrollTop = saved.top; else await scrollBottom();
}
function outsideMenu(event: PointerEvent) { if (!(event.target as HTMLElement).closest('.menu-anchor')) menu.value = false; }

const busy = computed(() => state.value.tasks.some((t: Row) => ['queued', 'running'].includes(t.status)));
// A running turn can be mid-way through one bounded blocking call (an
// external literature API request, worst case ~12s) that isn't polled for
// cancellation until it returns, so `busy` can lag several seconds behind
// the stop click that already reached the server. Left unaddressed, the
// button visibly does nothing for that whole window and reads as broken.
// This flips immediately on click and only clears once the task is
// actually confirmed stopped (or on its own timeout, as a safety net), so
// the researcher always gets instant confirmation the click registered.
const stopping = ref(false);
watch(busy, (value) => { if (!value) stopping.value = false; });
const latestTask = computed(() => state.value.tasks.at(-1));
// Keep a failed task's original route unless explicitly overridden or retired.
// Retry displays the actual replacement and checks permission before submitting.
const retryOverride = ref('');
function chooseForRetry() {
  if (RESUMABLE.includes(latestTask.value?.status)) retryOverride.value = latestTask.value.id;
}
watch([currentId, () => latestTask.value?.id], () => { retryOverride.value = ''; });
const retryWithSelection = computed(() => retryOverride.value === latestTask.value?.id
  || !availableModels.value.includes(latestTask.value?.model));
const retryModel = computed(() => retryWithSelection.value ? selectedModel.value : latestTask.value?.model);
const welcomePoses: PilotPose[] = ['float', 'sit', 'carry', 'peek'];
const welcomePose = ref(anotherPilotPose(welcomePoses, localStorage.getItem('ampilot.lastWelcomePose') as PilotPose));
const arrival = ref(props.justSignedIn);
let arrivalTimer: ReturnType<typeof setTimeout> | undefined;
watch(welcomePose, value => localStorage.setItem('ampilot.lastWelcomePose', value), { immediate: true });
const completionPulse = ref(false);
let completionTimer: ReturnType<typeof setTimeout> | undefined;
const pilotState = computed(() => derivePilotState(latestTask.value, trace.value, state.value.questions, completionPulse.value));
watch([currentId, () => latestTask.value?.id, () => latestTask.value?.status], ([thread, id, status], [previousThread, previousId, previousStatus]) => {
  clearTimeout(completionTimer); completionPulse.value = false;
  if (!loading.value && thread === previousThread && isFreshCompletion({ id: previousId, status: previousStatus }, { id, status })) {
    completionPulse.value = true;
    completionTimer = setTimeout(() => completionPulse.value = false, 2200);
  }
});
const activityClock = ref(Date.now());
let activityTimer: ReturnType<typeof setInterval> | undefined;
const activeElapsed = computed(() => {
  const started = Date.parse(latestTask.value?.created || '');
  if (!busy.value || !Number.isFinite(started)) return '';
  const seconds = Math.max(0, Math.floor((activityClock.value - started) / 1000));
  return seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
});
const quietModelWait = computed(() => {
  if (!busy.value) return false;
  const last = [...trace.value].reverse().find(e => e.task_id === latestTask.value?.id);
  return last && ['engine.started', 'tool.completed'].includes(last.kind) && activityClock.value - Date.parse(last.created) > 30000;
});
watch(busy, value => {
  clearInterval(activityTimer); activityClock.value = Date.now();
  if (value) activityTimer = setInterval(() => activityClock.value = Date.now(), 1000);
}, { immediate: true });
const activeProject = computed(() => projects.value.find(p => p.id === projectId.value) || { title: uiZh.value ? '我的研究' : 'My research', notes: '', version: 1 });
const selectedSource = computed(() => state.value.sources.find((s: Row) => s.id === sourceId.value));
const relatedSavedPassages = computed(() => {
  const source = selectedSource.value, p = source?.provenance;
  if (!p || p.kind !== 'user_supplied_embedding_corpus' || !p.doc_id || !p.snapshot_sha256) return [];
  return state.value.sources.filter((s: Row) => s.id !== source.id && s.provenance?.kind === p.kind && s.provenance?.doc_id === p.doc_id && s.provenance?.snapshot_sha256 === p.snapshot_sha256)
    .sort((a: Row, b: Row) => a.provenance.chunk_index - b.provenance.chunk_index);
});
const visibleSources = computed(() => searchResult.value ? searchResult.value.sources : state.value.sources);
const searchScopeLabel = computed(() => searchResult.value?.scope === 'official_metadata_api' ? paperProvider(searchResult.value.provider) : (uiZh.value ? '本地文献库' : 'Local library'));
const paperSearchScopeLabel = computed(() => ((uiZh.value ? { title_abstract: '标题与摘要', all_text: '所有已索引文本', custom_query: '自定义查询' } : { title_abstract: 'Title & abstract', all_text: 'All indexed text', custom_query: 'Custom query' }) as Row)[searchResult.value?.search_scope] || '');
watch(currentId, () => { searchResult.value = null; searchError.value = ''; });
function paperProvider(provider: string) { return provider === 'pubmed' ? 'PubMed' : provider === 'europe_pmc' ? 'Europe PMC' : provider; }
function sourceProvider(source: Row) {
  const provenance = typeof source.provenance === 'object' ? String(source.provenance?.source || '') : String(source.provenance || '');
  if (/Europe PMC/i.test(provenance)) return 'Europe PMC';
  if (/NCBI|PubMed/i.test(provenance)) return 'PubMed';
  return ((uiZh.value ? { amp: 'AMP 数据库', formulation: '制剂文献库', knowledge: '研究语料库', literature: '文献库' } : { amp: 'AMP Database', formulation: 'Formulation library', knowledge: 'Research corpus', literature: 'Literature library' }) as Row)[source.collection] || provenance || (uiZh.value ? '来源' : 'Source');
}
function sourceProvenance(source: Row) {
  const p = source.provenance;
  return p && typeof p === 'object' && p.kind === 'user_supplied_embedding_corpus'
    ? (uiZh.value ? `${p.source} · ${p.doc_id} · 第 ${Number(p.chunk_index) + 1}/${p.n_chunks} 段` : `${p.source} · ${p.doc_id} · Passage ${Number(p.chunk_index) + 1} of ${p.n_chunks}`)
    : typeof p === 'string' ? p : (uiZh.value ? '来源信息不可用' : 'Source provenance unavailable');
}
function sourceCoverage(source: Row) { return ((uiZh.value ? { full_text_excerpts: '全文节选', abstract: '有摘要', excerpt: '有节选', metadata: '仅有元数据' } : { full_text_excerpts: 'Full-text excerpts', abstract: 'Abstract available', excerpt: 'Excerpt available', metadata: 'Metadata only' }) as Row)[source.coverage] || (uiZh.value ? '仅有元数据' : 'Metadata only'); }
const selectedFile = computed(() => state.value.attachments.find((s: Row) => s.id === fileId.value));
// A batch card and a candidates: link in the answer are the same table. The model
// writes the link to put the sequences exactly where its recommendation is, and the
// card had already drawn them above -- so a live turn printed all sixteen candidates
// with every column twice in a row. When the published answer embeds that
// attachment, the prose owns the table and the card steps aside; the card still
// carries it whenever the answer does not.
// Cards that name the same thing collapse to the newest; see lib/milestone-cards.ts
// for why this is not only about repetition.
const allMilestones = computed(() => newestPerThing((state.value.milestones || []) as Row[]));

const milestonesFor = (taskId: string) => {
  const cards = allMilestones.value.filter((card: Row) => card.task_id === taskId);
  const answer = (state.value.messages || []).find((m: Row) => m.role === 'assistant' && m.task_id === taskId);
  const text = String(answer?.text || '');
  if (!text) return cards;
  return cards.filter((card: Row) => !(card.attachment_id && text.includes('candidates:' + card.attachment_id)));
};
const taskById = computed(() => new Map<string, Row>(state.value.tasks.map((task: Row) => [task.id as string, task])));
const resolvedAttempts = computed(() => resolvedRetryParents(state.value.tasks));
const answeredTasks = computed(() => new Set(state.value.messages.filter((m: Row) => m.role === 'assistant').map((m: Row) => m.task_id)));
// Sending while a turn is running stops that turn and starts a new one. Nothing
// marked it, so a researcher who typed a follow-up saw their own messages stack
// with no reply and no activity, assumed the send had failed, and sent again --
// cancelling the restart in turn. A stopped turn now says so where it happened,
// and keeps whatever it had already produced.
const supersededTurn = (message: Row) => {
  if (message.role !== 'user' || resolvedAttempts.value.has(message.task_id)) return null;
  const task = taskById.value.get(message.task_id);
  if (!task || task.status !== 'cancelled' || answeredTasks.value.has(message.task_id)) return null;
  return { cards: milestonesFor(message.task_id) };
};
// Results whose turn never published an answer and is not simply superseded:
// still running, or failed at the final step. A failed turn is exactly when these
// matter most -- the batch was generated, screened and saved, and without this the
// researcher sees only "this response did not finish" and none of the work.
const unattachedGroups = computed(() => {
  const superseded = new Set(state.value.tasks.filter((task: Row) => task.status === 'cancelled').map((task: Row) => task.id));
  const cards = allMilestones.value.filter((card: Row) => !answeredTasks.value.has(card.task_id)
    && !superseded.has(card.task_id) && !inlinedTurns.value.has(card.task_id));
  return groupUnattachedMilestones(cards, latestTask.value);
});
// A recommended candidate outside the first rows used to be unreachable here.
// The preview read from the conversation snapshot, which truncates attachment
// rows to 30 on purpose so a large table never rides into model context -- so a
// saved file of fifty sequences genuinely could not show most of them. Full rows
// now come from the file's own endpoint, paged and searchable.
const previewLimit = ref(50), previewQuery = ref(''), previewFull = ref<Row[] | null>(null), previewLoading = ref(false);
const previewSource = computed(() => previewFull.value || selectedFile.value?.payload?.rows || []);
const previewMatches = computed(() => {
  const needle = previewQuery.value.trim().toLocaleLowerCase();
  if (!needle) return previewSource.value;
  return previewSource.value.filter((row: Row) => Object.values(row).some(cell => String(cell ?? '').toLocaleLowerCase().includes(needle)));
});
const previewRows = computed(() => previewMatches.value.slice(0, previewLimit.value));
const previewTotal = computed(() => selectedFile.value?.payload?.row_count ?? previewSource.value.length);
async function loadFullRows() {
  const file = selectedFile.value;
  if (!file || previewLoading.value || previewFull.value) return;
  previewLoading.value = true;
  try {
    const data = await api(`/threads/${currentId.value}/files/${file.id}/rows?limit=500`);
    previewFull.value = data.rows || [];
  } catch { /* The truncated snapshot rows remain visible. */ }
  finally { previewLoading.value = false; }
}
watch([() => fileId.value], () => { previewLimit.value = 50; previewQuery.value = ''; previewFull.value = null; });
// Reach for the complete table as soon as the snapshot is known to be short.
watch([selectedFile, previewQuery], () => {
  if (selectedFile.value?.payload?.columns && previewTotal.value > previewSource.value.length) loadFullRows();
});
const pending = computed(() => state.value.proposals.filter((p: Row) => p.status === 'pending'));
const decisions = computed(() => state.value.decisions.filter((d: Row) => !d.revoked && (!d.payload?.question_id || d.payload?.record_kind === 'scientific_choice')));
const dirty = computed(() => !!docId.value && (docText.value !== docSavedText.value || docTitle.value !== docSavedTitle.value));
const materialsCount = computed(() => state.value.sources.length + state.value.artifacts.length + state.value.attachments.length + state.value.research_items.length);
const pickedFiles = computed(() => state.value.attachments.filter((f: Row) => attached.value.includes(f.id)));
// 'auto' guesses from the conversation's own text (see conversationLanguage);
// an explicit choice here always wins, so a technical reply (a vector name,
// a candidate id) can never flip the interface language out from under a
// researcher who has actually set one.
// window.localStorage, not the account-scoped `localStorage` shadowed at the top of this file.
// That one is sessionStorage, so the language a researcher chose was forgotten when they closed
// the tab -- and worse, the sign-in screen writes this same key to the REAL localStorage, so the
// language they picked before signing in was written somewhere the workspace never read. The
// theme two hundred lines up is already qualified this way for the same reason.
const languagePreference = ref(window.localStorage.getItem('ampilot.language') || 'en');
watch(languagePreference, value => window.localStorage.setItem('ampilot.language', value));
const languageOverride = computed(() => (languagePreference.value === 'zh' || languagePreference.value === 'en') ? languagePreference.value : undefined);
const uiZh = computed(() => conversationLanguage(state.value, languageOverride.value) === 'zh');
const activityStatus = computed(() => {
  const zh = uiZh.value;
  if (latestTask.value?.status === 'queued') return {
    label: zh ? '排队等待研究任务开始' : 'Waiting for a research slot',
    description: zh ? '请求已保存，空位可用后自动开始；也可以停止或修改方向。' : 'Your request is saved and will start when a slot is available. You can stop it or change direction.',
  };
  const item = [...trace.value].reverse().find(e => e.task_id === latestTask.value?.id && ['tool.started', 'tool.completed', 'engine.started', 'research.progress', 'report.draft', 'agent.commentary'].includes(e.kind));
  if (!item) return { label: zh ? '正在理解你的问题' : 'Understanding your question', description: '' };
  if (item.kind === 'engine.started') return { label: zh ? '思考中' : 'Thinking', description: '' };
  // The agent narrating mid-turn: its own sentence is a better "what is happening now" than
  // the name of whatever tool started last.
  if (item.kind === 'agent.commentary') return { label: String(item.data?.text || '').trim(), description: '' };
  // Assembling a report redrafts and re-reviews, which took five minutes in one run while
  // this line sat on the last tool that happened to start -- "Updating the shared research
  // plan" -- so it read as hung. Each redraft is a real event; say which one and that it is
  // being checked, so a long wait looks like work rather than a stall.
  if (item.kind === 'report.draft') {
    const drafts = trace.value.filter(e => e.task_id === latestTask.value?.id && e.kind === 'report.draft').length;
    const checking = !!item.data?.review_pending;
    return { label: checking ? (zh ? '正在核对文档里的每一处说法' : 'Checking every claim in the document')
                             : (zh ? '正在撰写研究文档' : 'Writing the research document'),
             description: drafts > 1 ? (zh ? `第 ${drafts} 稿` : `draft ${drafts}`) : '' };
  }
  return progressText(item.kind === 'research.progress' ? item.data.text : item.kind === 'tool.started' ? toolName(item.data.name, zh) : item.data.summary, zh);
});
const activity = computed(() => activityStatus.value.label);
const activityDescription = computed(() => activityStatus.value.description);
// The live activity line above the trace already shows the current
// in-flight step (from tool.started); repeating every started/completed
// pair as two separate history lines just doubles the log. The trace is a
// history of finished steps, so it only needs the completed/failed side.
// Consecutive completions of the same tool (a run of source reads, say)
// collapse into one entry so a real research turn reads as a short list of
// distinct steps instead of a wall of near-duplicate lines.
// What the software did. The agent's own sentences used to sit in this list between the
// tool steps, so a run read as "Updating the shared research plan · step did not succeed /
// 等待你的选择，研究内容已保存。/ Reviewing evidence 2×" -- narration and machinery in one
// column, in two languages, at one size. The products this is modelled on keep them apart:
// the prose is prose and the tool calls are a collapsed line beside it. So commentary moves
// to the live line, which is where "what is happening now" belongs, and the history holds
// steps only.
const traceHistoryKinds = ['tool.completed', 'tool.failed', 'engine.started'];
// Most "failed" steps are the agent being told to do something first, and it then
// does it -- a self-correction, not a breakage. A live turn made three different
// corrections in a row (missing argument, plan not updated yet, predictions not
// read yet) and all three rendered as the same "step did not succeed", which reads
// as one thing stuck in a loop. Name what is being corrected, and only call it a
// failure when something actually failed. The raw text stays on hover.
const CORRECTIONS: [RegExp, string, string][] = [
  [/Invalid tool arguments|is a required property/i, '参数不完整，正在重填', 'filling in a missing argument'],
  [/update the visible plan/i, '先把结果补进研究计划', 'updating the plan with saved results first'],
  [/read actual predictions and risk dossiers/i, '先读候选的预测与风险档案', 'reading the candidate predictions first'],
  [/already has an answer or a pending question|was already asked/i, '这个问题已经问过了', 'that question is already on record'],
  [/apply only to|applies only to/i, '检索参数用错了集合，正在改', 'correcting a search filter'],
  [/Refresh update_research_plan/i, '先刷新研究计划', 'refreshing the plan first'],
  [/Finish recovery of the already-requested document/i, '先完成上一个文档的保存', 'finishing the pending document first'],
];
// A failed step whose tool goes on to succeed in the same turn is the agent correcting
// itself, not something breaking -- and no list of error strings was ever going to decide
// that. Counted over this deployment's own events: 533 failures, 150 matching a named
// pattern, 235 followed by the same tool completing, 148 that never completed. So 44 % of
// what a researcher read as "step did not succeed" was a step that then succeeded, spread
// across 130 distinct messages. Whether it recovered is saved state; the message is prose.
function recoveredLater(event: Row) {
  return trace.value.some((later: Row) => later.seq > event.seq
    && later.task_id === event.task_id
    && later.kind === 'tool.completed'
    && later.data?.name === event.data?.name);
}
// The same refusal string goes to the model in full and onto this line as a hover hint.
// Native tooltips have no scroll, so the hint is clamped here rather than at the source.
function tip(text: unknown) {
  const value = String(text || '');
  if (!value) return undefined;
  return value.length > 300 ? value.slice(0, 300).trimEnd() + '…' : value;
}
function isCorrection(event: Row) {
  if (event.kind !== 'tool.failed') return false;
  // The backend now says which kind it was, because it is the only place that knows: our own
  // guards raise instructions the agent can act on, anything else is the step breaking.
  // Events recorded before that flag existed fall back to what the trace itself shows.
  if (typeof event.data.guidance === 'boolean') return event.data.guidance;
  return CORRECTIONS.some(([pattern]) => pattern.test(String(event.data.error || ''))) || recoveredLater(event);
}
function traceLabel(event: Row) {
  if (event.kind === 'engine.started') return `AMPilot · ${event.data.model}`;
  if (event.kind === 'agent.commentary') return event.data.text;
  if (event.kind === 'tool.failed') {
    const name = toolName(event.data.name, uiZh.value);
    const error = String(event.data.error || '');
    const hit = CORRECTIONS.find(([pattern]) => pattern.test(error));
    if (hit) return `${name} · ${uiZh.value ? hit[1] : hit[2]}`;
    if (recoveredLater(event)) return `${name} · ${uiZh.value ? '重试后完成' : 'retried, then done'}`;
    // A guard that redirected the turn: the tool was not meant to succeed after it.
    if (event.data.guidance) return `${name} · ${uiZh.value ? '已按提示改做别的' : 'redirected'}`;
    return `${name} · ${uiZh.value ? '该步未成功' : 'step did not succeed'}`;
  }
  return event.data.summary || 'Working with research materials';
}
// What the finished turn did, in one skimmable sentence: a run of tool calls collapses
// of calls into "Ran 4 commands". The list stays behind the chevron.
const turnSummary = computed(() => activityParts(activityForTask(groupedTrace.value as any, latestTask.value?.id), uiZh.value));
const groupedTrace = computed(() => {
  // "AMPilot · gpt-5.4-mini" is not a step. The model is already named under the assistant's
  // own heading, so the first engine start repeats it; only a switch mid-turn is news.
  let engineModel = '';
  const events = trace.value.filter((e: Row) => {
    if (!traceHistoryKinds.includes(e.kind)) return false;
    if (e.kind !== 'engine.started') return true;
    const model = String(e.data?.model || ''), changed = !!engineModel && model !== engineModel;
    engineModel = model;
    return changed;
  });
  const groups: { key: string; kind: string; name: string; events: Row[] }[] = [];
  for (const event of events) {
    const groupable = event.kind === 'tool.completed' ? event.data.name : null;
    const last = groups[groups.length - 1];
    if (groupable && last?.name === groupable) last.events.push(event);
    else groups.push({ key: `g${event.seq}`, kind: event.kind, name: groupable, events: [event] });
  }
  return groups;
});
// The one flow where a researcher hands over their own measured results, and its field
// labels and its confirmation were English inside a Chinese interface.
const endpointLabels = computed<Row>(() => uiZh.value
  ? { candidate_id: '样品编号', endpoint: '测的是什么', value: '数值', unit: '单位', condition: '实验条件', organism: '菌种（可选）' }
  : { candidate_id: 'Sample ID', endpoint: 'Endpoint', value: 'Value', unit: 'Unit', condition: 'Conditions', organism: 'Organism (optional)' });

async function api(path: string, body?: any, method?: string) {
  const response = await fetch(prefix + path, { method: method || (body === undefined ? 'GET' : 'POST'), headers: { 'Content-Type': 'application/json', 'X-AMPilot-Client': 'studio' }, body: body === undefined ? undefined : JSON.stringify(body) });
  if (!response.ok) { if (response.status === 401) window.dispatchEvent(new Event('ampilot-session-ended')); let info; try { info = await response.json(); } catch { /* non-JSON upstream */ } throw new Error(typeof info?.detail === 'string' ? info.detail : `Could not complete the request (${response.status}). Please try again.`); }
  return response.json();
}
function tell(text: string) { toast.value = text; clearTimeout(toastTimer); toastTimer = setTimeout(() => toast.value = '', 3600); }
function fail(e: any) { error.value = e?.message || 'Connection interrupted. Please try again.'; }
function toolName(name: string, zh = false) {
  const table: Row = zh ? { search_sequence_references: "正在查找公开序列参考", import_sequence_reference: "正在载入原始参考序列", open_sequence_map: "正在准备交互式序列视图", update_research_plan: "正在更新研究计划", ask_researcher: "正在准备向你提问", evaluate_candidates: "正在评估候选的性质与证据", read_research_item: "正在查看已保存的分析", review_formulation: "正在审阅制剂证据与兼容性", preview_construct: "正在绘制构建概念图", inspect_production_options: "正在比较生产方案", read_paper_full_text: "正在阅读论文原文内容", assemble_research_report: "正在准备图文研究文档", search_papers_online: '正在检索已发表研究', read_history: '正在查看更早的讨论', profile_attachment_sequences: '正在计算本地序列性质', prepare_candidates: '正在准备本地候选提案', read_document: '正在阅读最新文档', search_evidence: '正在检索证据', read_source: '正在核对来源', read_amp_record: '正在读取 AMP 记录', read_attachment: '正在读取你的文件', inspect_measurements: '正在检查数据完整性', inspect_models: '正在检查模型验证情况', create_document: '正在保存新的研究文档', update_document: '正在更新研究文档', save_document: '正在更新研究文档', propose_decision: '正在准备建议' } : { search_sequence_references: "Finding public sequence references", import_sequence_reference: "Loading the original reference sequence", open_sequence_map: "Preparing the interactive sequence view", update_research_plan: "Updating the shared research plan", ask_researcher: "Preparing a question for you", evaluate_candidates: "Evaluating candidate properties and evidence", read_research_item: "Reviewing saved analysis", review_formulation: "Reviewing formulation evidence and compatibility", preview_construct: "Drawing a construct concept", inspect_production_options: "Comparing production options", read_paper_full_text: "Reading available paper context", assemble_research_report: "Preparing your illustrated research document", search_papers_online: 'Searching published research', read_history: 'Reviewing earlier discussion', profile_attachment_sequences: 'Calculating local sequence properties', prepare_candidates: 'Preparing local candidate proposals', read_document: 'Reading the latest document', search_evidence: 'Reviewing evidence', read_source: 'Checking a source', read_amp_record: 'Reading an AMP record', read_attachment: 'Reading your file', inspect_measurements: 'Checking data completeness', inspect_models: 'Checking model validation', create_document: 'Saving a new research document', update_document: 'Updating a research document', save_document: 'Updating a research document', propose_decision: 'Preparing a suggestion' };
  return table[name] || (zh ? '正在处理研究材料' : 'Working with research materials');
}
function setTheme(value: boolean) { dark.value = value; document.documentElement.dataset.theme = value ? 'dark' : 'light'; window.localStorage.setItem('ampilot.theme', value ? 'dark' : 'light'); }
async function refreshList() {
  const current = listScope.begin(), project = projectId.value;
  try { const result = await api('/threads?project_id=' + encodeURIComponent(project)); if (current() && project === projectId.value) threads.value = result; }
  catch (e) { if (current() && project === projectId.value) throw e; }
}
const snapshotRefresh = createCoalescedRefresh(async id => {
  const serial = ++fetchSerial; const result = await api('/threads/' + id);
  if (id !== currentId.value || serial !== fetchSerial) return;
  state.value = mergeResearchSnapshot(result, state.value);
  trace.value = mergeResearchActivity(result.activity || [], trace.value, result.cursor || 0);
  if (followScroll.value) await scrollBottom();
});
async function refresh() {
  const id = currentId.value; if (!id) return;
  await snapshotRefresh.refresh(id);
}
function clearRefreshQueue() { streamRecovery?.cancel(); snapshotRefresh.invalidate(); clearTimeout(refreshTimer); refreshTimer = undefined; refreshListQueued = false; }
function queueRefresh(includeList = false) {
  refreshListQueued ||= includeList;
  if (refreshTimer) return;
  refreshTimer = setTimeout(() => { const updateList = refreshListQueued; refreshTimer = undefined; refreshListQueued = false; refresh().catch(fail); if (updateList) refreshList().catch(fail); }, 220);
}
function connect(id: string) {
  streamRecovery?.cancel();
  events?.close(); reconnecting.value = false;
  const subscription = new EventSource(`${prefix}/threads/${id}/events?after=${state.value.cursor || 0}`);
  events = subscription;
  const recovery = createStreamRecovery(
    async () => { if (events === subscription && currentId.value === id) await refresh(); },
    () => { if (events === subscription && currentId.value === id) connect(id); },
  );
  streamRecovery = recovery;
  subscription.addEventListener('session.ended', () => { subscription.close(); window.dispatchEvent(new Event('ampilot-session-ended')); });
  subscription.addEventListener('thread.deleted', () => { subscription.close(); if (currentId.value === id) { fresh(); tell('This research was moved to Trash.'); refreshList().catch(fail); } });
  subscription.addEventListener('update', (event: MessageEvent) => {
    if (currentId.value !== id || events !== subscription) return;
    let row: Row; try { row = JSON.parse(event.data); } catch { return; }
    const update = applyResearchEvent(state.value, row, id);
    if (!update.accepted) return;
    state.value = update.state;
    if (update.trace) trace.value = [...trace.value, row].slice(-100);
    if (update.refresh) { queueRefresh(update.refreshList); void saveGuestWorkspace(); }

  });
  subscription.onopen = () => { if (events !== subscription) return; recovery.cancel(); const recovered = reconnecting.value; reconnecting.value = false; if (recovered) queueRefresh(true); };
  subscription.onerror = () => { if (events === subscription) { reconnecting.value = true; recovery.start(); } };
}
async function switchThread(id: string) {
  if (mobileSidebar.value) sidebar.value = false;
  if (id === currentId.value && !loading.value) { returnToChat(); return; }
  saveScrollPosition(); const current = navigationScope.begin();
  view.value = 'chat'; researchId.value = '';
  preserveComposerDraft(); preserveDocDraft(); events?.close(); clearRefreshQueue(); currentId.value = id; draft.value = loadComposerDraft(); attached.value = []; trace.value = []; sourceId.value = ''; fileId.value = ''; docId.value = ''; preview.value = null; followScroll.value = scrollPositions.get(id)?.follow ?? true; error.value = ''; menu.value = false; inspector.value = false; dragDepth.value = 0;
  location.hash = 'thread/' + id; loading.value = true;
  try { await refresh(); if (!current()) return; projectId.value = state.value.thread.project_id; connect(id); refreshList().catch(fail); }
  catch (e) { if (current()) fail(e); }
  finally { if (current()) { loading.value = false; resizeComposer(); restoreScrollPosition(id); } }
}
// `opening` is the question that started a published example. A visitor who has just read
// a finished run used to land on a blank page having lost the subject. It goes into the
// composer, never into a request: they edit it and send it themselves. A draft of their own
// always wins -- this is a suggestion, not a replacement for what they were writing.
function fresh(opening = '') {
  welcomePose.value = anotherPilotPose(welcomePoses, welcomePose.value);
  saveScrollPosition(); navigationScope.invalidate(); fetchSerial++; loading.value = false;
  preserveComposerDraft(); preserveDocDraft(); view.value = 'chat'; researchId.value = '';
  events?.close(); clearRefreshQueue(); currentId.value = ''; state.value = blank(); draft.value = loadComposerDraft(); attached.value = []; trace.value = []; error.value = ''; docId.value = ''; sourceId.value = ''; fileId.value = ''; inspector.value = false; menu.value = false; preview.value = null; dragDepth.value = 0; location.hash = ''; if (opening && !draft.value.trim()) { draft.value = opening; tell(uiZh.value ? '示例的开场问题已填入，改好后再发送。' : 'The example’s opening question is in the composer; edit it, then send.'); } resizeComposer(); nextTick(() => composer.value?.focus()); if (mobileSidebar.value) sidebar.value = false;
}
function closeSharedNavigation() { modal.value = ''; if (mobileSidebar.value) sidebar.value = false; }
function openHistory() {
  if (mobileSidebar.value) sidebar.value = false;
  modal.value = 'search';
}
async function ensureThread() {
  if (!currentId.value) {
    const current = navigationScope.capture(), key = composerKey();
    const row = await api('/threads', { project_id: projectId.value });
    if (!current()) throw new Error('The research view changed. Your draft is saved.');
    localStorage.removeItem(key); currentId.value = row.id; state.value = { ...blank(), thread: row }; preserveComposerDraft(); location.hash = 'thread/' + row.id; connect(row.id);
  }
  return currentId.value;
}
function changeProject(event: Event) {
  preserveComposerDraft(); preserveDocDraft();
  const id = (event.target as HTMLSelectElement).value;
  fresh(); projectId.value = id; draft.value = loadComposerDraft(); resizeComposer(); refreshList().catch(fail);
}
// The knowledge base is four standalone pages, not a view inside the agent. Each one is a
// self-contained explorer with its own data, and opening it in its own tab is the point:
// the researcher keeps the conversation where it is and reads the library beside it.
function openLibrary() { window.open('/public/explorer/index.html', '_blank', 'noopener'); }
// The measurement planner is a view and not a tab inside a thread: its input is the
// researcher's own readings, which belong to their bench rather than to one conversation,
// and it calls the published /api/v1 endpoint like any other caller would.
function openPlanner() { preserveComposerDraft(); view.value = 'planner'; researchId.value = ''; location.hash = 'planner'; }
function chooseCandidates(ids: string[]) {
  // Their pick, in their own reply. A card that is asking which candidates is the channel that
  // records it against the question; otherwise it goes into the composer so they can add a
  // reason before sending. Which card that is, and why it may not be just any open one, is in
  // lib/candidate-choice.ts -- taking any card sent a shortlist sentence in as the answer to
  // the production-route question and defaulted a researcher into 化学合成.
  if (!ids.length) return;
  const sentence = uiZh.value
    ? `就用这几条继续：${ids.join('、')}。其余的先不做。`
    : `Take these forward: ${ids.join(', ')}. Leave the rest for now.`;
  const question = theCardAShortlistAnswers(state.value.questions as Row[], latestTask.value?.id);
  if (question) { answerQuestion(question, sentence); return; }
  draft.value = draft.value.trim() ? draft.value.trim() + '\n\n' + sentence : sentence;
  nextTick(() => { composer.value?.focus(); resizeComposer(); });
  tell(uiZh.value ? '已填好你的选择，确认后发送。' : 'Your choice is in the composer; send when ready.');
}
function discussFromLibrary(text: string) { returnToChat(); discussAnalysis(text); }
function composerKey() { return 'ampilot.draft.' + (currentId.value || 'new.' + projectId.value); }
function loadComposerDraft() { return localStorage.getItem(composerKey()) || ''; }
function preserveComposerDraft() { localStorage.setItem(composerKey(), draft.value); }
function openSequence(id: string, version = 0) { sequenceTarget.value = id; sequenceVersion.value = version; history.replaceState(null, '', '#sequence/' + currentId.value + '/' + id + (version ? '?version=' + version : '')); }
function closeSequence() { sequenceTarget.value = ''; sequenceVersion.value = 0; history.replaceState(null, '', '#thread/' + currentId.value); }
async function routeChanged() {
  const opening = openingFromRoute(location.hash);
  if (opening) { fresh(opening); return; }
  const shared = sharedResearchId(location.hash);
  if (shared) {
    saveScrollPosition(); preserveComposerDraft(); preserveDocDraft();
    navigationScope.invalidate(); fetchSerial++;
    sharedId.value = shared; view.value = 'shared'; loading.value = false;
    modal.value = ''; inspector.value = false; menu.value = false; sequenceTarget.value = '';
    if (mobileSidebar.value) sidebar.value = false;
    return;
  }
  const sequence = location.hash.match(/^#sequence\/(thread_[a-z0-9]+)\/((?:research|file)_[a-z0-9]+)(?:\?version=([1-9][0-9]*))?$/);
  if (sequence) { if (currentId.value !== sequence[1]) await switchThread(sequence[1]); openSequence(sequence[2], Number(sequence[3]) || 0); return; }
  sequenceTarget.value = '';
  // A document link inside a message renders as href="#document:artifact_…" and is
  // opened by a click handler. Clicking it worked; opening it in a new tab, reloading
  // on it, or pasting it to a colleague landed on the chat instead, because the router
  // never handled that hash. The sequence link above already survives a reload, and
  // these two are the same kind of link.
  const document_ = location.hash.match(/^#document\/(thread_[a-z0-9]+)\/(artifact_[a-f0-9]+)$/);
  if (document_) {
    if (currentId.value !== document_[1]) await switchThread(document_[1]);
    view.value = 'chat'; openDocumentLink(document_[2]); return;
  }
  const source = location.hash.match(/^#source\/(thread_[a-z0-9]+)\/(s_[a-f0-9]+)$/);
  if (source) {
    if (currentId.value !== source[1]) await switchThread(source[1]);
    view.value = 'chat'; openSource(source[2]); return;
  }
  if (location.hash === '#planner') { view.value = 'planner'; return; }
  const match = location.hash.match(/^#thread\/(thread_[a-z0-9]+)$/); if (match && currentId.value !== match[1]) switchThread(match[1]); else if (!location.hash && (currentId.value || view.value !== 'chat')) fresh(); else if (match) view.value = 'chat';
}
function returnToChat() { view.value = 'chat'; location.hash = currentId.value ? 'thread/' + currentId.value : ''; resizeComposer(); restoreScrollPosition(currentId.value); }
async function discussRecords(ids: string[]) {
  const current = navigationScope.capture();
  try {
    const chinese = conversationLanguage(state.value, languageOverride.value) === 'zh';
    tell('Adding selected records to your research…');
    const id = await ensureThread(); if (!current()) return;
    const records = [];
    for (const record of ids) records.push(await api(`/threads/${id}/tools/read_amp_record`, { record_id: record }));
    if (!current()) return;
    await refresh(); if (!current()) return;
    view.value = 'chat'; location.hash = 'thread/' + id; inspector.value = window.innerWidth > 1000; pane.value = 'overview';
    const context = chinese ? '我选择了这些 AMP 数据库记录：' + records.map(r => r.title).join('、') + '。请帮我比较它们的已报道证据和局限，先不要生成新候选或选定最终序列。' : 'I selected these AMP database records: ' + records.map(r => r.title).join(', ') + '. Help me compare their reported evidence and limitations. Do not generate candidates or select a winner.';
    addDirection(context); tell('Records added. Edit the question before sending.');
  } catch (e) { if (current()) { fail(e); view.value = 'chat'; } }
}
const sendingReply = computed(() => answeringId.value.startsWith('discussion-'));
const guide = computed(() => turnGuidance(state.value, loading.value || (sending.value && !sendingReply.value)));
const repliedTo = computed(() => new Map<string, Row>((state.value.discussion_replies || [])
  .map((row: Row) => [row.response_message_id, row])));
// When the guide mounts after sending finishes, keep a reader who was
// following the latest reply at the bottom. Never pull a scrolled-up reader away.
watch([() => guide.value?.kind, () => state.value.reply_prompt?.message_id], ([kind]) => {
  if (kind === 'review' && followScroll.value) scrollBottom();
});
const clarifyContinue = ref(false);
watch([draft, currentId, () => latestTask.value?.id, () => guide.value?.kind, () => guide.value?.id],
  () => { clarifyContinue.value = false; });

async function showGuide(questionId?: string) {
  if (narrowScreen.value) inspector.value = false;
  await nextTick();
  const id = questionId || (guide.value?.kind === 'question' ? guide.value.id : 'conversation-guide');
  const target = document.getElementById(id);
  if (!target || !conversation.value?.contains(target)) {
    tell(uiZh.value ? '暂时找不到这条问题，请查看最新消息。' : 'This question is unavailable. Check the latest message.');
    return;
  }
  target.tabIndex = -1;
  target.scrollIntoView({ block: 'center', behavior: 'instant' });
  target.focus({ preventScroll: true });
  scrolled();
}
function composeReply(suggestion?: string) {
  if (suggestion && clarifyContinue.value && needsClarification(draft.value, guide.value)) {
    draft.value = suggestion;
    resizeComposer();
  } else if (suggestion && !draft.value.trimEnd().endsWith(suggestion)) {
    addDirection(suggestion);
  }
  composer.value?.focus();
  if (!suggestion && clarifyContinue.value) composer.value?.select();
}
async function send(text?: string, confirmed = false) {
  const value = (text ?? draft.value).trim(); if (!canSubmit(value, sending.value, uploading.value, loading.value)) return;
  if (text === undefined && !confirmed && needsClarification(value, guide.value)) {
    clarifyContinue.value = true;
    await showGuide();
    return;
  }
  const submittedFiles = [...attached.value], submittedModel = selectedModel.value, submittedEffort = requestEffort.value, current = navigationScope.capture();
  if (!maySend(submittedModel)) return;
  sending.value = true; error.value = ''; followScroll.value = true;
  try {
    const id = await ensureThread(); if (!current()) return;
    await api(`/threads/${id}/messages`, { text: value, client_id: crypto.randomUUID(), attachment_ids: submittedFiles, engine: engine.value || 'compatible', model: submittedModel || undefined, reasoning_effort: submittedEffort });
    if (!current()) { refreshList().catch(fail); return; }
    if (draft.value.trim() === value) draft.value = '';
    attached.value = attached.value.filter(id => !submittedFiles.includes(id)); trace.value = []; await refresh(); await refreshList(); resizeComposer();
    return true;
  } catch (e) { if (current()) fail(e); }
  finally { sending.value = false; if (current() && view.value === 'chat') nextTick(() => composer.value?.focus()); }
}
async function answerDiscussion(messageId: string, answer: string, choice: string) {
  const currentGuide = guide.value;
  if (currentGuide?.kind !== 'review' || currentGuide.reply?.messageId !== messageId
    || !canSubmit(answer, sending.value, uploading.value, loading.value)) return;
  const current = navigationScope.capture(), id = currentId.value, cardId = 'discussion-' + messageId;
  if (!maySend(selectedModel.value)) return;
  sending.value = true; answeringId.value = cardId; error.value = '';
  try {
    await api(`/threads/${id}/messages`, {
      text: answer, reply_to: messageId, reply_choice: choice, client_id: crypto.randomUUID(),
      engine: engine.value || 'compatible', model: selectedModel.value || undefined, reasoning_effort: requestEffort.value,
    });
    if (!current()) return;
    followScroll.value = true;
    await refresh();
    await nextTick();
    localStorage.removeItem('ampilot.question-draft.' + cardId);
    await refreshList();
  } catch (e) { if (current()) fail(e); }
  finally { sending.value = false; answeringId.value = ''; }
}
async function answerQuestion(question: Row, answer: string, approvedDeliverables?: string[]) {
  if (!canSubmit(answer, sending.value, uploading.value, loading.value) || !questionIsReady(question, state.value.tasks || [])) return;
  if (!maySend(selectedModel.value)) return;
  const current = navigationScope.capture(), id = currentId.value;
  sending.value = true; answeringId.value = question.id; error.value = '';
  // approved_deliverables travels only when they edited the brief. Omitted means "as
  // proposed", which is what every answer before this existed meant.
  try { await api(`/threads/${id}/messages`, { text: answer, question_id: question.id, client_id: crypto.randomUUID(), engine: engine.value || 'compatible', model: selectedModel.value || undefined, reasoning_effort: requestEffort.value, approved_deliverables: approvedDeliverables }); if (!current()) return; followScroll.value = true; await refresh(); await refreshList(); }
  catch (e) { if (current()) fail(e); } finally { sending.value = false; answeringId.value = ''; }
}
function openDecision(decision?: Row, message?: Row, seed?: Row) { decisionEditor.value = { decision, message, seed }; }
// Editing resubmits as a fresh message (the same mechanic already used for
// steering mid-task or asking again) rather than mutating the original in
// place: this research thread keeps a full audit trail on purpose (saved
// results, decisions and citations reference message text and IDs), so the
// edited message appears as a new turn instead of silently rewriting or
// deleting history. The visible effect still matches "edit and resend."
const editingMessageId = ref('');
const editingText = ref('');
function startEditMessage(message: Row) { editingMessageId.value = message.id; editingText.value = message.text; nextTick(() => (document.getElementById('edit-message-' + message.id) as HTMLTextAreaElement | null)?.focus()); }
function cancelEditMessage() { editingMessageId.value = ''; editingText.value = ''; }
async function saveEditMessage(message: Row) {
  const value = editingText.value.trim();
  if (!value || sending.value) return;
  const restoreAttached = [...attached.value];
  attached.value = [...new Set([...attached.value, ...(message.attachment_ids || [])])];
  try { if (await send(value)) cancelEditMessage(); } finally { attached.value = restoreAttached; }
}
// Regenerate resubmits the SAME originating user message unchanged (unlike
// Edit, which lets you change the wording first) -- the common "just try
// again" action, sharing the identical resend mechanic.
async function regenerate(message: Row) {
  const original = state.value.messages.find((m: Row) => m.task_id === message.task_id && m.role === 'user');
  if (!original || sending.value) return;
  const restoreAttached = [...attached.value];
  attached.value = [...new Set([...attached.value, ...(original.attachment_ids || [])])];
  try { await send(original.text); } finally { attached.value = restoreAttached; }
}
// Older answered questions did not retain a message ID. Exact answer text can
// still lead to the existing choice, without inventing an original-message link.
function decisionsByMessage(revoked: boolean) {
  const result = new Map<string, Row>();
  const words = (value: string) => value.trim().replace(/\s+/g, ' ');
  const matches = state.value.decisions.filter((d: Row) => !!d.revoked === revoked && (!d.payload?.question_id || d.payload?.record_kind === 'scientific_choice'));
  for (const message of state.value.messages.filter((m: Row) => m.role === 'user')) {
    const decision = matches.find((d: Row) => d.payload.source_message_id === message.id ||
      (!d.payload.source_message_id && d.payload.question_id && words(d.payload.answer || '') === words(message.text)));
    if (decision) result.set(message.id, decision);
  }
  return result;
}
const messageDecisions = computed(() => decisionsByMessage(false));
const historicalMessageDecisions = computed(() => decisionsByMessage(true));
async function locateMessage(id: string) {
  if (window.innerWidth <= 950) inspector.value = false;
  await nextTick();
  const element = document.getElementById('message-' + id);
  if (!element) { tell('The original message is not available in this conversation.'); return; }
  followScroll.value = false; locatedMessage.value = id;
  element.scrollIntoView({ behavior: 'instant', block: 'center' }); element.focus({ preventScroll: true });
}
watch(currentId, () => { decisionEditor.value = null; locatedMessage.value = ''; noteSeed.value = null; noteTarget.value = null; sourceReturn.value = null; researchVisited.value = false; researchScroll = 0; });
function openResearch(id: string) { researchVisited.value = true; researchId.value = id; pane.value = 'research'; inspector.value = true; }
function openInput(id = '') { openResearch(''); noteTarget.value = { id, token: ++noteTargetToken }; }
function openMaps() { pane.value = 'sequences'; inspector.value = true; }
// A tab with no count is a click spent finding out there is nothing there. Five of
// them is five clicks before a researcher learns this research has produced nothing
// yet -- so every tab carries what it holds, and the panel opens on a tab that has
// something rather than always on the first one.
const paneCounts = computed<Record<string, number>>(() => {
  const items = (state.value.research_items || []) as Row[];
  const files = (state.value.attachments || []) as Row[];
  return {
    research: items.filter(item => !['plan', 'figure'].includes(item.kind)).length,
    sources: (state.value.sources || []).length,
    sequences: items.filter(item => item.kind === 'construct').length
      + files.filter(file => file.payload?.format === 'genbank').length,
    documents: (state.value.artifacts || []).length,
    files: files.length,
  };
});
const materialsEmpty = computed(() => Object.values(paneCounts.value).every(count => !count));
const materialTabs = computed(() => (uiZh.value
  ? [{ id: 'overview', label: '概览', icon: Waves }, { id: 'research', label: '研究', icon: Waves }, { id: 'sources', label: '证据', icon: BookOpen },
     { id: 'sequences', label: '序列', icon: FlaskConical }, { id: 'documents', label: '报告', icon: FileText },
     { id: 'files', label: '上传', icon: Paperclip }]
  : [{ id: 'overview', label: 'Overview', icon: Waves }, { id: 'research', label: 'Research', icon: Waves }, { id: 'sources', label: 'Evidence', icon: BookOpen },
     { id: 'sequences', label: 'Sequences', icon: FlaskConical }, { id: 'documents', label: 'Reports', icon: FileText },
     { id: 'files', label: 'Uploads', icon: Paperclip }]
  ).map(tab => ({ ...tab, count: tab.id === 'overview' ? 0 : paneCounts.value[tab.id] || 0 })));
function toggleMaterials() {
  if (inspector.value) { preserveDocDraft(); inspector.value = false; return; }
  // The index answers "what is in here" for every drawer at once, so it is where the
  // panel opens unless the reader already chose a tab that holds something.
  if (!paneCounts.value[pane.value]) pane.value = 'overview';
  inspector.value = true;
}
// A question card renders inside its turn's assistant message. When the turn publishes
// nothing -- because its only sentence was the card's own explanation -- the card had
// no container and vanished from the conversation while still blocking the research.
// A question belongs to the conversation whether or not its turn also wrote prose.
// A finished turn that published no prose -- it asked a question and the card
// already said it, or it failed at the final bookkeeping step -- still produced
// work. All of it was rendered at the BOTTOM of the conversation, so three of the
// researcher's own messages stacked with nothing between them while everything
// the assistant had actually made sat after the last one, out of order. A live
// researcher read that as "it only replied once and kept no history". Results
// belong where the turn happened; chronology is what makes a thread readable.
// A queued or running turn is left alone: the live block below owns it.
const replylessTurn = (message: Row) => {
  if (message.role !== 'user' || !message.task_id) return null;
  const task = taskById.value.get(message.task_id);
  if (!task || answeredTasks.value.has(message.task_id)) return null;
  if (['queued', 'running'].includes(task.status)) return null;
  const resolved = resolvedAttempts.value.has(message.task_id);
  if (task.status === 'cancelled' && !resolved) return null;
  const cards = milestonesFor(message.task_id);
  const failed = task.status === 'failed' && !resolved;
  return cards.length || failed ? { failed, cards } : null;
};
const inlinedTurns = computed(() => new Set((state.value.messages || [])
  .filter((m: Row) => m.role === 'user' && replylessTurn(m)).map((m: Row) => m.task_id)));
const readyQuestions = computed(() => (state.value.questions || []).filter((question: Row) => questionIsReady(question, state.value.tasks || [])));
const conversationMessages = computed(() => withQuestionTurns(state.value.messages || [], readyQuestions.value));
function openFromOverview(kind: string, id: string) {
  if (kind === 'document') { openOverviewDocument(id); return; }
  if (kind === 'file') { openFile(id); return; }
  if (kind === 'evidence') { pane.value = 'sources'; return; }
  openResearch(id);
}
function addPerspective(message: Row, quote = '') {
  noteSeed.value = { ...perspectiveSeed(message.id, quote || message.text), seedKey: crypto.randomUUID() };
  openResearch('');
}
function editGoal(note: Row | null, text: string) {
  noteSeed.value = { ...(note || { title: 'Research goal', kind: 'preference', text: text.slice(0, 3000), basis: '' }), seedKey: crypto.randomUUID() };
  openResearch('');
}
function documentPerspective(quote: string) {
  noteSeed.value = { title: '', kind: 'experience', text: '', basis: 'Selected passage from document ' + docTitle.value.slice(0, 120) + ', version ' + docVersion.value + ':\n' + quote.slice(0, 780), seedKey: crypto.randomUUID() };
  openResearch('');
}
function openOverviewDocument(id: string) { const doc = state.value.artifacts.find((d: Row) => d.id === id); if (doc) openDoc(doc); }
function tabKey(event: KeyboardEvent) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  const tabs = Array.from((event.currentTarget as HTMLElement).querySelectorAll<HTMLButtonElement>('[role=tab]'));
  const current = tabs.indexOf(document.activeElement as HTMLButtonElement); if (current < 0) return;
  event.preventDefault();
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (current + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
  tabs[next]?.click(); tabs[next]?.focus();
}
function addDirection(text: string) { draft.value = appendDirection(draft.value, text); resizeComposer(); nextTick(() => composer.value?.focus()); }
function discussAnalysis(text: string) { addDirection(text); if (window.innerWidth <= 950) inspector.value = false; resizeComposer(); nextTick(() => composer.value?.focus()); }
function openReport() {
  if (dirty.value) { tell(uiZh.value ? '请先保存你的编辑，再打开图示报告。' : 'Save your edits before opening the illustrated report.'); return; }
  const opened = window.open(`${prefix}/threads/${currentId.value}/documents/${docId.value}/export?format=html&download=false`, '_blank', 'noopener,noreferrer');
  // A blocked popup returns null; without this the click simply appeared to do nothing.
  if (!opened) tell(uiZh.value ? '浏览器拦截了新标签页。请允许本站弹出窗口，或用"下载HTML"。' : 'Your browser blocked the new tab. Allow pop-ups for this site, or use Download HTML.');
}
function exportReport() { if (dirty.value) { tell('Save your edits before exporting the illustrated report.'); return; } const link = document.createElement('a'); link.href = `${prefix}/threads/${currentId.value}/documents/${docId.value}/export?format=html`; link.download = (docTitle.value || 'Research design') + '.html'; link.click(); }
function exportBundle() { if (dirty.value) { tell('Save your edits before downloading the editable bundle.'); return; } const link = document.createElement('a'); link.href = `${prefix}/threads/${currentId.value}/documents/${docId.value}/export?format=bundle`; link.download = (docTitle.value || 'Research design') + '.zip'; link.click(); }
async function stop() {
  stopping.value = true;
  // A safety net, not the real stop path: the actual stop is the API call
  // below. If the backend task is stuck inside one bounded blocking call
  // (see `stopping`'s definition) longer than this, clear the visible
  // "stopping" state anyway rather than leave it stuck looking broken;
  // the next refresh cycle still reflects the true status either way.
  const clear = setTimeout(() => { stopping.value = false; }, 15000);
  try { await api(`/threads/${currentId.value}/stop`, {}); await refresh(); } catch (e) { fail(e); stopping.value = false; }
  finally { clearTimeout(clear); }
}
function composeKey(event: KeyboardEvent) { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); send(); } }
let stopUpdateWatch: (() => void) | undefined;
const canReload = computed(() => !busy.value && !loading.value && !sending.value && !uploading.value
  && !attached.value.length && !dirty.value && !editingMessageId.value);
async function reloadInterface() {
  if (!canReload.value) return;
  preserveComposerDraft();
  if (draft.value && loadComposerDraft() !== draft.value) {
    tell(uiZh.value ? '请先复制或保存草稿，再刷新。' : 'Save or copy your draft before reloading.');
    return;
  }
  await saveGuestWorkspace();
  if (canReload.value) window.location.reload();
}
function resizeComposer() { nextTick(() => { if (composer.value) { composer.value.style.height = 'auto'; composer.value.style.height = Math.min(composer.value.scrollHeight, 220) + 'px'; } }); }
async function scrollBottom() { await nextTick(); if (conversation.value) conversation.value.scrollTop = conversation.value.scrollHeight; }
async function streamRendered() { await nextTick(); if (followScroll.value && !loading.value && conversation.value) conversation.value.scrollTop = conversation.value.scrollHeight; }
function scrolled() { const el = conversation.value; if (el) followScroll.value = el.scrollHeight - el.scrollTop - el.clientHeight < 110; }
async function uploadFiles(files: FileList | File[]) {
  const selected = Array.from(files || []); if (uploading.value || loading.value || !selected.length) return;
  const validation = uploadValidation(selected); if (validation) { fail(new Error(validation)); if (fileInput.value) fileInput.value.value = ''; return; }
  const current = navigationScope.capture(); let uploaded = 0;
  uploading.value = true; error.value = '';
  try {
    const id = await ensureThread(); if (!current()) return;
    for (const [index, file] of selected.entries()) {
      uploadStatus.value = `Adding ${index + 1} of ${selected.length} · ${file.name}`;
      const response = await fetch(`${prefix}/threads/${id}/files`, { method: 'POST', headers: { 'X-AMPilot-Client': 'studio', 'X-File-Name': encodeURIComponent(file.name), 'Content-Type': 'application/octet-stream' }, body: file });
      const result = await response.json(); if (!response.ok) throw new Error(result.detail || 'File upload failed.');
      uploaded++; if (current()) attached.value.push(result.id);
    }
    if (current()) { await refresh(); tell('Files added. Ask a question or open them in Materials.'); }
    await refreshList();
  } catch (e) { if (current()) { if (uploaded) await refresh().catch(() => {}); fail(e); } }
  finally { uploading.value = false; uploadStatus.value = ''; if (fileInput.value) fileInput.value.value = ''; }
}
function fileDrag(event: DragEvent) { return Array.from(event.dataTransfer?.types || []).includes('Files'); }
function dragEnter(event: DragEvent) { if (fileDrag(event)) { event.preventDefault(); if (view.value === 'chat' && !modal.value && !sequenceTarget.value && !uploading.value && !loading.value) dragDepth.value++; } }
function dragOver(event: DragEvent) { if (fileDrag(event)) event.preventDefault(); }
function dragLeave(event: DragEvent) { if (fileDrag(event)) dragDepth.value = Math.max(0, dragDepth.value - 1); }
function drop(event: DragEvent) {
  dragDepth.value = 0; if (!fileDrag(event)) return; event.preventDefault();
  if (view.value !== 'chat' || modal.value || sequenceTarget.value) { tell('Open your research conversation to add files.'); return; }
  if (event.dataTransfer?.files.length) uploadFiles(event.dataTransfer.files);
}
function openSource(id: string, fromAnalysis = false) {
  if (!state.value.sources.some((s: Row) => s.id === id)) { tell('This citation is not available in the research. Ask AMPilot to retrieve the source.'); return; }
  sourceReturn.value = fromAnalysis && pane.value === 'research' ? {
    title: state.value.research_items.find((item: Row) => item.id === researchId.value)?.title || 'Your lab context',
    itemId: researchId.value, top: document.querySelector<HTMLElement>('.research-panel')?.scrollTop || 0,
    trigger: document.activeElement as HTMLElement,
  } : null;
  sourceId.value = id; inspector.value = true; pane.value = 'sources';
  history.replaceState(null, '', '#source/' + currentId.value + '/' + id);
  if (fromAnalysis) nextTick(() => document.querySelector<HTMLElement>('.source-detail h2')?.focus({ preventScroll: true }));
}
async function returnToAnalysis() {
  const saved = sourceReturn.value; if (!saved) return;
  openResearch(saved.itemId); await nextTick();
  const panel = document.querySelector<HTMLElement>('.research-panel');
  if (panel) panel.scrollTop = saved.top;
  if (saved.trigger?.isConnected) saved.trigger.focus({ preventScroll: true });
}

function openFile(id: string) { fileId.value = id; preview.value = null; inspector.value = true; pane.value = 'files'; }
function preserveDocDraft() { if (dirty.value) localStorage.setItem('ampilot.document.' + docId.value, JSON.stringify({ text: docText.value, title: docTitle.value, version: docVersion.value })); }
function openDoc(doc: Row) {
  preserveDocDraft(); docMode.value = doc.content ? 'preview' : 'edit'; docId.value = doc.id; docTitle.value = doc.title; docText.value = doc.content; docSavedText.value = doc.content; docSavedTitle.value = doc.title; docVersion.value = doc.version; showVersions.value = false; inspector.value = true; pane.value = 'documents';
  const saved = localStorage.getItem('ampilot.document.' + doc.id); if (saved) { try { const draft = JSON.parse(saved); docText.value = draft.text; docTitle.value = draft.title; docVersion.value = draft.version; tell('Your unsaved edits have been restored.'); } catch { /* invalid local draft */ } }
  history.replaceState(null, '', '#document/' + currentId.value + '/' + doc.id);
}
function openDocumentLink(id: string) {
  const doc = currentDocument(id, state.value.artifacts as (Row & { id: string })[]);
  if (!doc) { tell('This document is not available in this research.'); return; }
  // openDoc already picks preview for a document that has content. Overriding it
  // here meant the one path a researcher actually takes -- clicking the report link
  // in the answer they were just given -- opened the raw Markdown: literal ##
  // headings and [title](source:s_...) where the plan should be. Opening it from the
  // document list rendered it properly, which is why this went unnoticed. The Edit
  // button is right there for anyone who wants the source.
  openDoc(doc);
}
function documentsForMessage(message: Row) {
  if (!message.task_id || state.value.messages.some((m: Row) => m.role === 'assistant' && m.task_id === message.task_id && m.seq > message.seq)) return [];
  return state.value.artifacts.filter((doc: Row) => doc.kind === 'document' && doc.agent_task_id === message.task_id);
}
async function newDoc() {
  const current = navigationScope.capture();
  try { const id = await ensureThread(); if (!current()) return; const doc = await api(`/threads/${id}/documents`, { title: 'Research notes', content: '' }); if (current()) { await refresh(); if (current()) openDoc(doc); } }
  catch (e) { if (current()) fail(e); }
}
async function saveDoc() {
  if (!docId.value || saving.value) return;
  const thread = currentId.value, id = docId.value, current = navigationScope.capture();
  const submitted = { title: docTitle.value, content: docText.value, version: docVersion.value };
  saving.value = true;
  try {
    const doc = await api(`/threads/${thread}/documents/${id}`, submitted, 'PUT');
    // A save acknowledges the submitted revision, never text typed while it was in flight.
    if (current() && docId.value === id) {
      docVersion.value = doc.version; docSavedText.value = doc.content; docSavedTitle.value = doc.title;
      if (dirty.value) preserveDocDraft(); else localStorage.removeItem('ampilot.document.' + id);
      await refresh(); if (current() && docId.value === id) tell(dirty.value ? 'Version ' + doc.version + ' saved. Your newer edits are still here.' : 'Saved · Version ' + doc.version);
    } else {
      try { const key = 'ampilot.document.' + id, local = JSON.parse(localStorage.getItem(key) || 'null'); if (local) { if (local.text === doc.content && local.title === doc.title) localStorage.removeItem(key); else localStorage.setItem(key, JSON.stringify({ ...local, version: doc.version })); } } catch { /* Keep the local draft if it cannot be reconciled. */ }
    }
  } catch (e) { if (current() && docId.value === id) { preserveDocDraft(); fail(e); } }
  finally { saving.value = false; }
}
async function historyDoc() { documentReviewOpen.value = false; const id = docId.value, current = navigationScope.capture(); try { const result = await api(`/threads/${currentId.value}/documents/${id}/versions`); if (current() && docId.value === id) { versions.value = result; showVersions.value = !showVersions.value; } } catch (e) { if (current() && docId.value === id) fail(e); } }
function restoreDoc(version: Row) { docText.value = version.content; showVersions.value = false; tell('Loaded version ' + version.version + '. Save to create a new version.'); }
function loadLatestDoc() { const doc = state.value.artifacts.find((a: Row) => a.id === docId.value); if (!doc) return; localStorage.removeItem('ampilot.document.' + docId.value); docSavedText.value = docText.value; docSavedTitle.value = docTitle.value; openDoc(doc); }
async function previewResults() { if (!selectedFile.value) return; previewing.value = true; try { preview.value = await api(`/threads/${currentId.value}/files/${fileId.value}/preview`, { mapping: Object.keys(mapping.value).length ? mapping.value : undefined }); mapping.value = { ...preview.value!.mapping }; } catch (e) { fail(e); } finally { previewing.value = false; } }
async function startPreview() { mapping.value = {}; await previewResults(); }
async function importResults() {
  importing.value = true;
  try {
    const result = await api(`/threads/${currentId.value}/files/${fileId.value}/import`, { mapping: mapping.value });
    await refresh();
    // Returning to the file list is the confirmation: the saved-observations table only
    // renders there, so saving while the file was still open left the researcher with a
    // toast and no visible record of the numbers they had just handed over.
    if (result.imported) { fileId.value = ''; preview.value = null; }
    tell(result.imported
      ? (uiZh.value ? `已保存 ${result.imported} 条观测数据。` : `${result.imported} ${result.imported === 1 ? 'observation' : 'observations'} saved.`)
      : (uiZh.value ? '这些观测数据已经保存过了，没有重复添加。' : 'These observations are already saved. No duplicates were added.'));
  } catch (e) { fail(e); } finally { importing.value = false; }
}
async function resolve(proposal: Row, action: string) { try { await api(`/threads/${currentId.value}/proposals/${proposal.id}`, { action }); await refresh(); tell(action === 'accept' ? 'Decision adopted. You can undo it at any time.' : 'Suggestion dismissed.'); } catch (e) { fail(e); } }
async function undoDecision(id: string) { try { await api(`/threads/${currentId.value}/decisions/${id}/undo`, {}); await refresh(); tell('Decision undone. Future responses will use the updated context.'); } catch (e) { fail(e); } }
async function searchEvidence() {
  if (!searchText.value.trim() || searching.value) return;
  const online = searchScope.value === 'online';
  const body = online ? { query: searchText.value.trim(), provider: searchProvider.value, search_scope: paperSearchScope.value, limit: 10 } : { query: searchText.value.trim(), collection: searchCollection.value, ...(searchCollection.value === 'knowledge' && corpusType.value ? { document_type: corpusType.value } : {}), limit: 12 };
  searching.value = true; searchError.value = ''; searchResult.value = null;
  let threadId = currentId.value;
  try {
    threadId = await ensureThread();
    const result = await api(`/threads/${threadId}/tools/${online ? 'search_papers_online' : 'search_evidence'}`, body);
    if (threadId !== currentId.value) return;
    if (['disabled', 'unavailable', 'error'].includes(result.status)) throw new Error(result.note || 'Literature search is unavailable. Please try again.');
    searchResult.value = { ...result, sources: result.sources || [] };
    await refresh();
    if (threadId === currentId.value) sourceId.value = '';
  } catch (e: any) { if (threadId === currentId.value) searchError.value = e?.message || 'Search could not finish. Please try again.'; }
  finally { searching.value = false; }
}
function openRename() { modal.value = 'rename'; modalTitle.value = state.value.thread?.title || ''; menu.value = false; }
async function rename() { try { await api(`/threads/${currentId.value}`, { title: modalTitle.value }, 'PATCH'); await refresh(); await refreshList(); modal.value = ''; } catch (e) { fail(e); } }

function askDelete(thread: Row) { deleteTarget.value = { ...thread }; accountError.value = ''; menu.value = false; modal.value = 'delete'; }
async function deleteResearch() {
  if (!deleteTarget.value || managing.value) return;
  const id = deleteTarget.value.id; managing.value = true; accountError.value = '';
  try { await api(`/threads/${id}`, undefined, 'DELETE'); if (currentId.value === id) fresh(); modal.value = ''; await refreshList(); tell('Research moved to Trash. You can restore it from the sidebar.'); }
  catch (e: any) { accountError.value = e.message; }
  finally { managing.value = false; }
}
async function openTrash() {
  modal.value = 'trash'; accountError.value = ''; managing.value = true;
  try { trashRows.value = await api('/trash'); } catch (e: any) { accountError.value = e.message; } finally { managing.value = false; }
}
async function restoreResearch(row: Row) {
  if (managing.value) return; managing.value = true; accountError.value = '';
  try { await api(`/trash/${row.id}/restore`, {}); trashRows.value = trashRows.value.filter(r => r.id !== row.id); await refreshList(); tell('Research restored. Stopped tasks remain stopped.'); }
  catch (e: any) { accountError.value = e.message; } finally { managing.value = false; }
}
function askPurge(row: Row) { deleteTarget.value = { ...row }; modalTitle.value = ''; accountError.value = ''; modal.value = 'purge'; }
async function purgeResearch() {
  if (!deleteTarget.value || managing.value || modalTitle.value !== 'DELETE') return;
  managing.value = true; accountError.value = '';
  try {
    const result = await api(`/trash/${deleteTarget.value.id}/purge`, { confirm_thread_id: deleteTarget.value.id });
    tell(result.files_pending ? (uiZh.value ? '记录已移除；文件清理待管理员重试。' : 'Records removed; file cleanup needs an administrator retry.') : (uiZh.value ? '已从当前工作区永久移除。' : 'Permanently removed from the live workspace.'));
    managing.value = false; await openTrash();
  } catch (e: any) { accountError.value = e.message; } finally { managing.value = false; }
}
async function openAccount() {
  modal.value = 'account'; accountError.value = '';
  try { accountUsage.value = await api('/usage'); } catch (e: any) { accountError.value = e.message; }
}
function openFeedback() { modal.value = 'feedback'; }
function openProject(mode = 'project') { modal.value = mode; projectTitle.value = mode === 'newProject' ? '' : activeProject.value.title; projectNotes.value = mode === 'newProject' ? '' : activeProject.value.notes; }
async function saveProject() { try { const creating = modal.value === 'newProject'; const row = await api(creating ? '/projects' : '/projects/' + projectId.value, { title: projectTitle.value, notes: projectNotes.value, version: activeProject.value.version }, creating ? 'POST' : 'PUT'); projects.value = await api('/projects'); projectId.value = row.id; modal.value = ''; if (creating) fresh(); await refreshList(); tell('Project context saved for future conversations.'); } catch (e) { fail(e); } }
async function importLegacy(row: Row) { try { const result = await api('/legacy/' + row.run_id + '/import', {}); modal.value = ''; await switchThread(result.id); await refreshList(); inspector.value = true; pane.value = 'documents'; tell('Research context imported. Original records are still available.'); } catch (e) { fail(e); } }
async function copy(text: string) { try { await navigator.clipboard.writeText(text); tell('Copied'); } catch { tell('Clipboard access was not available. Select the text to copy it.'); } }
function exportDoc() { const blob = new Blob([docText.value], { type: 'text/markdown;charset=utf-8' }); const url = URL.createObjectURL(blob); const link = document.createElement('a'); link.href = url; link.download = (docTitle.value || 'Research notes') + '.md'; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
async function retry() {
  if (sending.value || !RESUMABLE.includes(latestTask.value?.status)) return;
  if (!maySend(retryModel.value)) return;
  sending.value = true; error.value = ''; followScroll.value = true;
  try {
    await api(`/threads/${currentId.value}/tasks/${latestTask.value.id}/retry`, {
      client_id: crypto.randomUUID(), engine: engine.value || 'compatible',
      ...(retryWithSelection.value
        ? { model: retryModel.value, reasoning_effort: requestEffort.value } : {}),
    });
    trace.value = []; await refresh(); await refreshList();
  } catch (e) { fail(e); } finally { sending.value = false; }
}
function beforeUnload(event: BeforeUnloadEvent) { preserveComposerDraft(); preserveDocDraft(); if (dirty.value) { event.preventDefault(); event.returnValue = ''; } }
function globalKey(event: KeyboardEvent) {
  if (event.defaultPrevented || document.querySelector('dialog[open]')) return;
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); modal.value = modal.value === 'search' ? '' : 'search'; }
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's' && docId.value && inspector.value && !modal.value) { event.preventDefault(); saveDoc(); }
  if (event.key === 'Escape') {
    if (modal.value) modal.value = ''; else if (menu.value) menu.value = false; else if (inspector.value) { inspector.value = false; document.querySelector<HTMLButtonElement>('.materials-button')?.focus(); } else if (narrowScreen.value && sidebar.value) sidebar.value = false;
    dragDepth.value = 0;
  }
}
let inspectorReturn: HTMLElement | null = null;
watch(inspector, async value => {
  if (value) { if (pane.value === 'research') researchVisited.value = true; inspectorReturn = document.activeElement as HTMLElement; if (narrowScreen.value) { await nextTick(); document.querySelector<HTMLButtonElement>('.inspector button[aria-label="Close materials"]')?.focus(); } }
  else { sourceReturn.value = null; await nextTick(); if (!document.querySelector('dialog[open]') && inspectorReturn?.isConnected && document.activeElement !== composer.value && !document.activeElement?.closest('.message--located')) inspectorReturn.focus({ preventScroll: true }); }
});
watch(sidebar, async value => { if (value && mobileSidebar.value) { await nextTick(); document.querySelector<HTMLButtonElement>('.sidebar button[aria-label="Collapse sidebar"]')?.focus(); } });
let previousFocus: HTMLElement | null = null;
watch(modal, async value => {
  if (value) { previousFocus = document.activeElement as HTMLElement; await nextTick(); (document.querySelector('.modal input:not([disabled]), .modal select:not([disabled])') as HTMLElement || document.querySelector('.modal button') as HTMLElement)?.focus(); }
  else { await nextTick(); if (previousFocus?.isConnected) previousFocus.focus({ preventScroll: true }); }
});
function dialogKey(event: KeyboardEvent) {
  if (event.key !== 'Tab') return;
  const elements = Array.from((event.currentTarget as HTMLElement).querySelectorAll<HTMLElement>('button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea, a[href], summary')).filter(el => el.getClientRects().length);
  if (!elements.length) return;
  const first = elements[0], last = elements.at(-1)!;
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
}
watch(draft, preserveComposerDraft);
watch(engine, value => localStorage.setItem('ampilot.engine', value));
watch(selectedModel, value => localStorage.setItem('ampilot.model', value));
watch([docText, docTitle], preserveDocDraft);
onMounted(async () => {
  stopUpdateWatch = watchInterfaceUpdate(() => { staleBuild.value = true; });
  window.addEventListener('vite:preloadError', () => {
    staleBuild.value = true;
    tell(uiZh.value ? '这个面板属于界面的新版本，刷新后才能打开。你的草稿会保留。'
                    : 'That panel belongs to a newer build of the interface. Reload to open it; your draft is kept.');
  });
  if (arrival.value) arrivalTimer = setTimeout(() => { arrival.value = false; }, 2600);
  const initialNavigation = navigationScope.capture();
  setTheme(dark.value); draft.value = loadComposerDraft(); window.addEventListener('hashchange', routeChanged); window.addEventListener('beforeunload', beforeUnload); window.addEventListener('keydown', globalKey); window.addEventListener('pointerdown', outsideMenu); window.addEventListener('resize', resized); resizeComposer();
  try { const initialHash = location.hash; const results = await Promise.all([api('/status'), api('/projects'), api('/legacy')]); status.value = results[0]; if (!availableModels.value.includes(selectedModel.value)) selectedModel.value = status.value.model; projects.value = results[1]; legacy.value = results[2]; if (!engine.value || status.value.engine_locked) engine.value = status.value.default_engine; await refreshList(); const match = initialHash.match(/^#thread\/(thread_[a-z0-9]+)$/); const sequence = initialHash.match(/^#sequence\/(thread_[a-z0-9]+)\/((?:research|file)_[a-z0-9]+)(?:\?version=([1-9][0-9]*))?$/); if (!initialNavigation() || initialHash !== location.hash) return; if (match) await switchThread(match[1]); else if (sequence) { await switchThread(sequence[1]); openSequence(sequence[2], Number(sequence[3]) || 0); }
    // Every other route goes through the one router rather than being reimplemented
    // here. A cold load on a document link used to land on the chat, because this
    // block knew only about threads and sequences.
    else if (initialHash) await routeChanged(); }
  catch (e) { fail(e); } finally { loading.value = false; }
});
onBeforeUnmount(() => { stopUpdateWatch?.(); clearTimeout(arrivalTimer); clearTimeout(completionTimer); preserveComposerDraft(); window.removeEventListener('hashchange', routeChanged); preserveDocDraft(); events?.close(); clearRefreshQueue(); clearTimeout(toastTimer);  clearInterval(activityTimer); window.removeEventListener('beforeunload', beforeUnload); window.removeEventListener('keydown', globalKey); window.removeEventListener('pointerdown', outsideMenu); window.removeEventListener('resize', resized); navigationScope.invalidate(); listScope.invalidate(); });
</script>

<template>
  <div class="workspace" :class="{ 'sidebar-open': sidebar, 'inspector-open': inspector, 'reading-history': !followScroll }" @dragenter="dragEnter" @dragover="dragOver" @dragleave="dragLeave" @drop="drop">
    <button v-if="sidebar" class="mobile-scrim" :aria-label="uiZh ? '关闭侧边栏' : 'Close sidebar'" @click="sidebar = false"></button>
    <aside v-if="sidebar" class="sidebar" @keydown="mobileSidebar && dialogKey($event)" :inert="!!modal || (narrowScreen && inspector && view === 'chat')">
      <div class="brand-row"><button class="brand" @click="fresh()" :aria-label="uiZh ? 'AMPilot 主页' : 'AMPilot home'"><BrandLogo /></button><button class="icon-button muted" @click="sidebar = false" :aria-label="uiZh ? '收起侧边栏' : 'Collapse sidebar'"><PanelLeftClose :size="17" /></button></div>
      <button class="new-research" @click="fresh()"><Pencil :size="16" /><span>{{ uiZh ? '新建研究' : 'New research' }}</span><span class="shortcut" aria-hidden="true"></span></button>
      <button class="nav-search" @click="openHistory"><Search :size="16" /><span>{{ uiZh ? '搜索研究' : 'Search research' }}</span><kbd>⌘ K</kbd></button>
      <div class="workspace-nav"><button :class="{ active: view === 'chat' }" @click="view = 'chat'; returnToChat()"><FlaskConical :size="16" />{{ uiZh ? '研究' : 'Research' }}</button><button :class="{ active: view === 'planner' }" @click="openPlanner()"><UiIcon name="shuffle" :size="16" />{{ uiZh ? '测量规划' : 'Measurement planning' }}</button><button @click="openLibrary"><BookOpen :size="16" />{{ uiZh ? '知识库' : 'Knowledge base' }}<UiIcon class="nav-arrow" name="arrow-up-right" :size="12" /></button></div><div class="project-label"><span>{{ uiZh ? '项目' : 'Projects' }}</span><button class="icon-button small" :aria-label="uiZh ? '新建项目' : 'New project'" @click="openProject('newProject')"><UiIcon name="plus" :size="14" /></button></div>
      <div class="project-picker"><FolderOpen :size="16" /><select :value="projectId" :aria-label="uiZh ? '选择项目' : 'Select project'" @change="changeProject"><option v-for="project in projects" :key="project.id" :value="project.id">{{ project.title }}</option></select><button class="icon-button small" :aria-label="uiZh ? '编辑项目背景' : 'Edit project context'" @click="openProject()"><MoreHorizontal :size="16" /></button></div>
      <button class="history-heading" @click="openHistory" :aria-label="uiZh ? '查看所有最近研究' : 'View all recent research'"><span>{{ uiZh ? '最近的研究' : 'Recent research' }}</span><span class="history-count">{{ threads.length + publicExamples.length }}<ChevronRight :size="13" /></span></button>
      <nav class="thread-list" :aria-label="uiZh ? '研究历史' : 'Research history'"><PublicExamples @navigate="closeSharedNavigation" :zh="uiZh" compact :active-id="view === 'shared' ? sharedId : ''" /><div v-if="threads.length" class="private-history-label">{{ uiZh ? '你的研究 · 本地保存' : 'Your research · this browser' }}</div><div v-for="thread in threads" :key="thread.id" class="thread-entry"><button class="thread-open" :class="{ active: view === 'chat' && currentId === thread.id }" @click="switchThread(thread.id)"><span v-if="['queued', 'running'].includes(thread.status)" class="running-dot"></span><span class="truncate">{{ thread.title }}</span></button><button class="thread-delete icon-button" :aria-label="(uiZh ? '删除研究：' : 'Delete research: ') + thread.title" @click="askDelete(thread)"><Archive :size="15" /></button></div><p v-if="!threads.length" class="empty-history">{{ uiZh ? '你的问题、思考与研究材料' : 'Your questions, thinking, and materials' }}<br>{{ uiZh ? '将会保存在这里。' : 'will have a home here.' }}</p></nav>
      <div class="sidebar-bottom"><button class="nav-link" @click="openTrash"><Trash :size="16" />{{ uiZh ? '回收站' : 'Trash' }}</button><button class="nav-link" @click="openFeedback"><MessageSquare :size="16" />{{ uiZh ? '分享反馈' : 'Share feedback' }}</button><button v-if="account" class="nav-link" @click="openAccount"><AccountMark :name="account.username" :size="22" /><span class="truncate">{{ account.role === 'guest' ? (uiZh ? '本地访客' : 'Guest · this browser') : account.username }}</span></button><button v-if="legacy.length" class="nav-link" @click="modal = 'legacy'"><History :size="16" />{{ uiZh ? '以往的研究' : 'Previous research' }}<span class="count">{{ legacy.length }}</span></button><button class="nav-link" @click="openProject()"><FileText :size="16" />{{ uiZh ? '项目背景' : 'Project context' }}<span v-if="activeProject.notes" class="context-active" :title="activeProject.notes">{{ uiZh ? '生效中' : 'active' }}</span></button><button class="connection" @click="modal = 'settings'"><span class="connection-dot" :class="{ off: !status.connected }"></span><span><strong>{{ status.connected ? (uiZh ? '已连接' : 'Connected') : (uiZh ? '连接AMPilot' : 'Connect AMPilot') }}</strong><small>{{ modelName(selectedModel || status.model) || (uiZh ? '连接中…' : 'Connecting…') }}</small></span><Settings2 :size="16" /></button></div>
    </aside>

    <main v-if="view === 'shared'" class="main-space main-space--shared" :inert="!!modal || mobileOverlay">
      <header class="topbar"><div class="breadcrumb"><button v-if="!sidebar" class="icon-button" @click="sidebar = true" :aria-label="uiZh ? '打开侧边栏' : 'Open sidebar'"><PanelLeftOpen :size="19" /></button><span>{{ uiZh ? '团队研究' : 'Team research' }}</span><ChevronRight :size="12" /><span class="thread-title truncate">{{ publicExamples.find(item => item.id === sharedId)?.title }}</span></div><button class="recent-research-button" @click="openHistory" :aria-label="uiZh ? '最近的研究' : 'Recent research'"><History :size="17" /><span>{{ uiZh ? '最近' : 'Recent' }}</span></button></header>
      <PublicConversation :key="sharedId" :case-id="sharedId" embedded @new-research="fresh" />
    </main>
    <main v-show="view === 'planner'" class="main-space main-space--planner" :inert="!!modal || mobileOverlay">
      <header class="topbar"><div class="breadcrumb"><button v-if="!sidebar" class="icon-button" @click="sidebar = true" :aria-label="uiZh ? '打开侧边栏' : 'Open sidebar'"><PanelLeftOpen :size="19" /></button><button class="thread-title" @click="returnToChat()">{{ uiZh ? '研究' : 'Research' }}</button><ChevronRight :size="12" /><span>{{ uiZh ? '测量规划' : 'Measurement planning' }}</span></div><button class="recent-research-button" @click="openHistory"><History :size="17" /><span>{{ uiZh ? '最近' : 'Recent' }}</span></button></header>
      <div class="planner-scroll"><MeasurementPlanner :zh="uiZh" /></div>
    </main>
    <main v-show="view === 'chat'" class="main-space" :class="{ 'main-space--welcome': !state.messages.length && !loading }" :inert="!!modal || mobileOverlay">
      <header class="topbar"><div class="breadcrumb"><button v-if="!sidebar" class="icon-button" @click="sidebar = true" :aria-label="uiZh ? '打开侧边栏' : 'Open sidebar'"><PanelLeftOpen :size="19" /></button><span class="project-crumb">{{ activeProject.title }}</span><ChevronRight :size="12" class="project-crumb" /><button v-if="currentId" class="thread-title truncate" @click="openRename">{{ state.thread?.title || (uiZh ? '正在打开研究' : 'Opening research') }}</button><span v-else class="thread-title">{{ uiZh ? '新建研究' : 'New research' }}</span></div><div class="top-actions"><button class="recent-research-button" @click="openHistory" :aria-label="uiZh ? '最近的研究' : 'Recent research'" :title="uiZh ? '打开最近的研究对话' : 'Open recent research conversations'"><History :size="17" /><span>{{ uiZh ? '最近' : 'Recent' }}</span></button><span v-if="reconnecting" class="reconnecting">{{ uiZh ? '重新连接中' : 'Reconnecting' }}</span><button class="materials-button" :aria-label="uiZh ? '资料' : 'Materials'" :title="uiZh ? '来源、已上传文件与研究文档' : 'Sources, uploaded files and research documents'" :aria-expanded="inspector" :class="{ selected: inspector }" @click="toggleMaterials()"><span class="action-label">{{ uiZh ? '资料' : 'Materials' }}</span><span v-if="materialsCount" class="count">{{ materialsCount }}</span></button><div v-if="currentId" class="menu-anchor"><button class="icon-button" @click="menu = !menu" :aria-label="uiZh ? '研究操作' : 'Research actions'"><MoreHorizontal :size="20" /></button><div v-if="menu" class="popover"><button @click="openRename"><Pencil :size="15" />{{ uiZh ? '重命名' : 'Rename' }}</button><a :href="`${prefix}/threads/${currentId}/export`" download @click="menu = false"><Download :size="15" />{{ uiZh ? '导出研究' : 'Export research' }}</a><button class="danger-text" @click="askDelete(state.thread)"><Archive :size="15" />{{ uiZh ? '删除研究' : 'Delete research' }}</button></div></div></div></header>

      <div v-if="staleBuild" class="update-bar" role="status">
        <span>{{ canReload ? (uiZh ? '网页版有更新。' : 'A new version is available.')
          : (uiZh ? '网页版有更新。请先等当前操作结束并处理未保存的内容。' : 'Update available. Finish the current task and save your work first.') }}</span>
        <button v-if="canReload" class="stale-build" @click="reloadInterface">{{ uiZh ? '刷新页面' : 'Reload page' }}</button>
      </div>
      <ResearchOverview :guide="guide" @guide="showGuide" v-if="currentId && !loading && hasResearchWork(state)" :key="currentId" :state="state" :zh="uiZh" @input="openInput" @goal="editGoal" @message="locateMessage" @document="openOverviewDocument" @research="openResearch" @decision="openDecision" @discuss="discussAnalysis" />
      <div ref="conversation" class="conversation" @scroll="scrolled">
        <div v-if="!state.messages.length && !loading" class="welcome">
          <div class="welcome-introduction"><BrandMark class="welcome-mark" :size="64" /><div class="welcome-copy"><div v-if="arrival && account" class="welcome-eyebrow">{{ uiZh ? `欢迎登船，${account.username}。` : `Welcome aboard, ${account.username}.` }}</div>
          <h1 v-if="uiZh">让我们一起设计AMP<span>吧。</span></h1><h1 v-else>Let’s design AMPs <span>together.</span></h1>
</div></div>
          <button class="welcome-example" type="button" @click="modal = 'examples'" aria-haspopup="dialog">
            <span><small>{{ uiZh ? `${publicExamples.length} 个公开案例 · 只读` : `${publicExamples.length} public examples · Read only` }}</small><strong>{{ uiZh ? '看看一段研究对话如何展开' : 'Explore example conversations' }}</strong><span>{{ uiZh ? '查看每一步提问、选择、证据和已保存的设计成果' : 'Follow the questions, choices, evidence and saved designs, step by step.' }}</span></span><ChevronRight :size="20" />
          </button>
          <div v-if="state.artifacts.length" class="welcome-documents"><button v-for="doc in state.artifacts" :key="doc.id" @click="openDoc(doc)"><FileText :size="16" />{{ doc.title }}<ArrowUpRight :size="14" /></button></div>
        </div>
        <div v-if="loading" class="loading-space"><span>{{ uiZh ? '正在打开研究…' : 'Opening research…' }}</span></div>
        <div v-else-if="state.messages.length" class="message-list">

          <article v-for="message in conversationMessages" :key="message.role === 'assistant' && message.task_id ? 'answer-' + message.task_id : message.id" class="message" :id="'message-' + message.id" tabindex="-1" :class="[message.role, { assistant: message.role === 'question', 'message--located': locatedMessage === message.id }]" @focusout="locatedMessage = ''">
            <div v-if="message.role === 'assistant' || message.role === 'question'" class="assistant-label"><div class="assistant-identity"><strong>AMPilot</strong><small v-if="message.status === 'streaming'">Responding<span class="assistant-writing-dots" aria-hidden="true">···</span></small><small v-else-if="attribution(message.task_id)" :title="attribution(message.task_id)!.title || undefined">{{ attribution(message.task_id)!.label }}</small></div></div>
            <template v-if="message.role === 'question'"><ResearchQuestion v-for="question in message.questions" :key="question.id" :question="question" :language="uiZh ? 'zh' : 'en'" :busy="sending || uploading || loading" :submitting="answeringId === question.id" @answer="(...answered: unknown[]) => answerQuestion(question, answered[0] as string, answered[1] as string[] | undefined)" @decide="openDecision(undefined, undefined, $event)" /></template>
            <template v-else-if="message.role === 'user'">
              <button v-if="repliedTo.has(message.id)" class="text-button reply-reference"
                @click="locateMessage(repliedTo.get(message.id)!.message_id)">
                {{ uiZh ? '已回答' : 'Answered' }} · {{ repliedTo.get(message.id)!.topic || repliedTo.get(message.id)!.question || (uiZh ? '查看原问题' : 'View original question') }}
              </button>
              <div class="user-message-label"><span>You</span></div><div v-if="editingMessageId === message.id" class="user-edit"><textarea :id="'edit-message-' + message.id" v-model="editingText" rows="2" @input="($event.target as HTMLTextAreaElement).style.height = 'auto'; ($event.target as HTMLTextAreaElement).style.height = ($event.target as HTMLTextAreaElement).scrollHeight + 'px'" @keydown.esc="cancelEditMessage" @keydown.enter.exact.prevent="saveEditMessage(message)"></textarea><div class="user-edit-actions"><button class="text-button" @click="cancelEditMessage">{{ uiZh ? '取消' : 'Cancel' }}</button><button class="primary" :disabled="!editingText.trim() || sending" @click="saveEditMessage(message)">{{ uiZh ? '保存并重新发送' : 'Save & resend' }}</button></div></div><div v-else class="user-text">{{ message.is_option_response ? programQuestionText(message.text, uiZh) : message.text }}</div><div v-if="supersededTurn(message)" class="superseded-turn"><span>{{ uiZh ? '这一轮已停止，已完成的结果保留在下面。' : 'This response was stopped. Any completed results are kept below.' }}</span><ResearchMilestones v-if="supersededTurn(message)!.cards.length" :milestones="supersededTurn(message)!.cards" :thread-id="currentId" :zh="uiZh" @research="openResearch" @document="openDocumentLink" @sequence="openSequence" @discuss="discussAnalysis" @decide="openDecision(undefined, undefined, $event)" @choose="chooseCandidates" /></div><div class="user-decision-action"><button v-if="editingMessageId !== message.id" class="text-button" :disabled="sending" @click="startEditMessage(message)"><Pencil :size="12" />{{ uiZh ? '编辑' : 'Edit' }}</button><button v-if="messageDecisions.has(message.id)" class="text-button decision-recorded-status" @click="openDecision(messageDecisions.get(message.id))"><Check :size="12" />{{ uiZh ? '已记录决策' : 'Recorded decision' }}</button><button v-else-if="historicalMessageDecisions.has(message.id)" class="text-button decision-recorded-status" @click="openResearch('')"><History :size="12" />{{ uiZh ? '更早的决策 · 查看历史' : 'Earlier decision · View history' }}</button><button v-else class="text-button" @click="openDecision(undefined, message)"><Pencil :size="12" />{{ uiZh ? '记为决策' : 'Record as decision' }}</button></div><div v-if="replylessTurn(message)" class="replyless-turn" :class="{ 'replyless-turn--quiet': !replylessTurn(message)!.cards.length && !replylessTurn(message)!.failed }"><div v-if="replylessTurn(message)!.cards.length || replylessTurn(message)!.failed" class="assistant-label"><div class="assistant-identity"><strong>AMPilot</strong><small v-if="replylessTurn(message)!.failed">{{ uiZh ? '这一步没能收尾 · 结果已保存' : 'This step did not finish · results are saved' }}</small><small v-else>{{ uiZh ? '已保存的结果' : 'Saved results' }}</small></div></div><ResearchMilestones v-if="replylessTurn(message)!.cards.length" :milestones="replylessTurn(message)!.cards" :thread-id="currentId" :zh="uiZh" @research="openResearch" @document="openDocumentLink" @sequence="openSequence" @discuss="discussAnalysis" @decide="openDecision(undefined, undefined, $event)" @choose="chooseCandidates" /></div></template>
            <StreamingResponse v-else :text="displayedReply(message, state.reply_prompt)" :thread-id="currentId" :status="message.status" :live="!!message._event_seq" @rendered="streamRendered" @source="openSource" @document="openDocumentLink" @discuss="discussAnalysis" @perspective="addPerspective(message, $event)" /><ResearchMilestones v-if="message.role === 'assistant' && milestonesFor(message.task_id).length" :milestones="milestonesFor(message.task_id)" :thread-id="currentId" :zh="uiZh" @research="openResearch" @document="openDocumentLink" @sequence="openSequence" @discuss="discussAnalysis" @decide="openDecision(undefined, undefined, $event)" @choose="chooseCandidates" /><div v-if="message.role === 'assistant'" class="key-result-cards"><FormulationCard v-for="item in state.research_items.filter((i: Row) => i.task_id === message.task_id && i.kind === 'formulation')" :key="item.id" :item="item" :zh="uiZh" @open="openResearch" @discuss="discussAnalysis" /><div v-for="item in state.research_items.filter((i: Row) => i.task_id === message.task_id && i.kind === 'construct')" :key="item.id" class="construct-card" @click="openSequence(item.id)"><Waves :size="20" /><span class="construct-card-body">{{ item.has_sequence ? (uiZh ? '打开可交互质粒图' : 'Open interactive plasmid map') : (uiZh ? '打开构建概念图' : 'Open construct concept') }}<small>{{ item.title }}<template v-if="item.sequence_role === 'backbone_reference'"> · {{ uiZh ? '参考骨架' : 'Reference DNA' }}</template></small></span><ArrowUpRight :size="15" /></div><div class="research-links"><button v-for="item in state.research_items.filter((i: Row) => i.task_id === message.task_id && !['plan', 'figure', 'construct', 'formulation'].includes(i.kind))" :key="item.id" @click="openResearch(item.id)"><FlaskConical :size="14" />{{ item.title }}<ArrowUpRight :size="13" /></button><button v-for="doc in documentsForMessage(message)" :key="doc.id" @click="openDocumentLink(doc.id)"><FileText :size="14" />{{ doc.title }}<ArrowUpRight :size="13" /></button></div></div><template v-if="message.role === 'assistant'"><ResearchQuestion v-for="question in readyQuestions.filter((q: Row) => q.task_id === message.task_id)" :key="question.id" :question="question" :language="uiZh ? 'zh' : 'en'" :busy="sending || uploading || loading" :submitting="answeringId === question.id" @answer="(...answered: unknown[]) => answerQuestion(question, answered[0] as string, answered[1] as string[] | undefined)" @decide="openDecision(undefined, undefined, $event)" /></template>
            <div v-if="message.attachment_ids?.length" class="message-files"><button v-for="id in message.attachment_ids" :key="id" @click="openFile(id)"><Paperclip :size="13" />{{ state.attachments.find((f: Row) => f.id === id)?.name || 'Attachment' }}</button></div>
            <div v-if="message.role === 'assistant'" class="message-actions"><button class="icon-button small" :aria-label="uiZh ? '复制回复' : 'Copy response'" @click="copy(message.text)"><Copy :size="14" /></button><button v-if="message.status !== 'streaming' && !sending && message === state.messages.at(-1)" class="icon-button small" :aria-label="uiZh ? '重新生成回复' : 'Regenerate response'" :title="uiZh ? '用相同的问题再试一次' : 'Try again with the same question'" @click="regenerate(message)"><RotateCcw :size="14" /></button><button v-if="message.status !== 'streaming'" class="text-button perspective-action" @click="addPerspective(message)"><Pencil :size="13" />{{ uiZh ? '补充你的看法' : 'Add your perspective' }}</button><span v-if="['cancelled', 'interrupted'].includes(message.status)" class="subtle message-status-note">{{ uiZh ? '已停止。你的工作已保存。' : 'Stopped. Your work is saved.' }}</span></div>
          </article>
          <div v-if="busy || trace.length" class="activity-section"><div class="pilot-activity"><button class="activity-line" :title="busy ? activityDescription || activity : undefined" @click="traceOpen = !traceOpen"><span v-if="busy" class="activity-now">{{ activity }}</span><span v-else-if="turnSummary.lead" class="activity-done"><i>{{ turnSummary.lead }}</i>{{ turnSummary.rest }}</span><span v-else>{{ pilotState === 'waiting' ? (uiZh ? '你的方向' : 'Your direction') : (uiZh ? '查看进展' : 'View activity') }}</span><small v-if="busy && activeElapsed" class="activity-elapsed">{{ activeElapsed }}</small><ChevronDown :size="13" :class="{ rotated: traceOpen }" /></button></div><p v-if="quietModelWait" class="activity-wait-note" role="status">{{ uiZh ? '正在准备下一步回复，已保存的结果仍可在 Materials 中查看。' : 'Preparing the next response. Your saved results remain available in Materials.' }}</p><div v-if="traceOpen" class="trace"><template v-for="group in groupedTrace" :key="group.key"><div v-if="group.events.length === 1" :class="{ 'trace-failed': group.kind === 'tool.failed' && !isCorrection(group.events[0]) }" :title="tip(group.events[0].data.error)"><span class="trace-point"></span><span>{{ traceLabel(group.events[0]) }}</span></div><details v-else class="trace-group"><summary><span class="trace-point"></span><span>{{ toolName(group.name, uiZh) }}<i class="trace-count">{{ group.events.length }}×</i></span></summary><div v-for="event in group.events" :key="event.seq" class="trace-subitem" :title="tip(event.data.error)">{{ traceLabel(event) }}</div></details></template></div></div>
          <ResearchMilestones v-for="group in unattachedGroups" :key="group.taskId" :milestones="group.milestones"
            :thread-id="currentId" :zh="uiZh" :live="group.live" :step="group.live ? activity : ''" @research="openResearch" @document="openDocumentLink" @sequence="openSequence" @discuss="discussAnalysis" @decide="openDecision(undefined, undefined, $event)" @choose="chooseCandidates" />
          <div v-if="RESUMABLE.includes(latestTask?.status)" class="failure-message" role="alert"><div><strong>{{ latestTask.status === 'cancelled' ? (uiZh ? '回复已停止。你的工作已保存。' : 'Response stopped. Your work is saved.') : latestTask.status === 'interrupted' ? (uiZh ? '服务重启打断了这一轮。你的工作已保存。' : 'A service restart interrupted this turn. Your work is saved.') : (uiZh ? '这次回复没能完成。你的工作已保存。' : 'This response did not finish. Your work is saved.') }}</strong><p>{{ taskFailureText(latestTask.error, uiZh) }}</p><button class="text-button" @click="retry" :disabled="sending" :title="(uiZh ? '使用以下模型重试 · ' : 'Retry with ') + modelName(retryModel)"><RotateCcw :size="14" />{{ latestTask.status === 'cancelled' ? (uiZh ? '继续回复' : 'Resume response') : latestTask.status === 'interrupted' ? (uiZh ? '接着跑完这一轮' : 'Pick this turn back up') : (uiZh ? '重试这个问题' : 'Retry this question') }} · {{ modelName(retryModel) }}</button></div></div>
          <div v-for="proposal in pending" :key="proposal.id" class="proposal"><span class="eyebrow">A suggestion for your review</span><h3>{{ proposal.title }}</h3><p>{{ proposal.payload.rationale }}</p><p class="subtle">What would change this judgment: {{ proposal.payload.would_change_mind }}</p><div><button class="primary small-button" @click="resolve(proposal, 'accept')"><Check :size="14" />Adopt</button><button class="quiet small-button" @click="resolve(proposal, 'dismiss')">Not now</button></div></div>
          <ConversationGuide v-if="guide?.kind === 'review'" :key="currentId + latestTask?.id"
            :guide="guide" :zh="uiZh" :has-draft="!!draft.trim()" :clarify="clarifyContinue"
            :busy="sending || uploading || loading" :submitting="sendingReply"
            @compose="composeReply" @reply="answerDiscussion" @copy="copy" />
        </div>
      </div>

      <div class="composer-area">
        <p v-if="activeSource?.unencrypted" class="transport-warning" role="status">
          {{ activeSource.label }} · {{ uiZh ? 'HTTP 明文传输，请勿发送敏感信息。' : 'Unencrypted HTTP. Avoid sensitive information.' }}
        </p>
        <div v-if="clarifyContinue && guide" class="continue-clarification" role="status">
          <span>{{ guide.kind === 'question'
            ? (uiZh ? '有一个问题待回答。这条消息还没发送。' : 'A question is waiting for you. Your message is unsent.')
            : guide.reply?.issues.length ? (uiZh ? '消息还没发送。选择卡未能显示，重复发送不会修复卡片。' : 'Message not sent. Sending the same message again won’t repair the missing cards.')
            : guide.reply ? (uiZh ? '“继续”还没有发出。你可以先回答，也可以按原文发送。' : 'Your message is unsent. Answer the question or send your message as written.')
            : (uiZh ? '还有事项未确认。请说明想先讨论什么，或按原文发送。' : 'Some items are still open. Name one to discuss or send your message as written.') }}</span>
          <button v-if="guide.kind === 'question'" class="text-button" @click="showGuide()">{{ uiZh ? '回到问题' : 'Return to question' }}</button>
          <button v-else class="text-button" :disabled="uploading" @click="send(undefined, true)">{{ uiZh ? '按原文发送' : 'Send as written' }}</button>
        </div>
        <button v-if="!followScroll && state.messages.length && !state.questions.some((q: Row) => q.status === 'pending')" class="scroll-bottom icon-button" @click="followScroll = true; scrollBottom()" :aria-label="uiZh ? '跳到最新消息' : 'Jump to latest'"><ArrowDown :size="17" /></button><div v-if="error" class="error-banner" role="alert"><span>{{ error }}</span><button class="icon-button small" :aria-label="uiZh ? '关闭错误提示' : 'Dismiss error'" @click="error = ''"><UiIcon name="close" :size="15" /></button></div><div v-if="uploading" class="pilot-upload-status" role="status"><span><strong>{{ uploadStatus || (uiZh ? '正在准备你的文件…' : 'Preparing your files…') }}</strong><small>{{ uiZh ? '文件添加完成后即可发送消息。' : 'Your message will be ready to send when the files are added.' }}</small></span></div><div class="composer" :class="{ focused: !!draft }"><div v-if="pickedFiles.length" class="picked-files"><span v-for="file in pickedFiles" :key="file.id"><button @click="openFile(file.id)"><Paperclip :size="13" />{{ file.name }}</button><button @click="attached = attached.filter(id => id !== file.id)" :aria-label="(uiZh ? '移除附件 ' : 'Remove attachment ') + file.name"><UiIcon name="close" :size="12" /></button></span></div><div class="composer-field"><textarea ref="composer" v-model="draft" :placeholder="busy ? (uiZh ? '补充想法，或改变方向…' : 'Add a thought, or take this in a different direction…') : guide?.kind === 'review' && guide.reply ? (uiZh ? '另发一条消息…' : 'Send a separate message…') : guide?.kind === 'review' ? (uiZh ? '说说你想先讨论哪一项…' : 'Which item should we discuss first?') : (uiZh ? '提出问题、分享想法，或补充你的研究…' : 'Ask a question, share an idea, or add your research…')" :aria-label="uiZh ? '研究问题或方向' : 'Research question or direction'" rows="1" @keydown="composeKey" @input="resizeComposer"></textarea><button v-if="busy" class="stop-button" :class="{ stopping }" :disabled="stopping" @click="stop" :aria-label="stopping ? (uiZh ? '正在停止…' : 'Stopping…') : (uiZh ? '停止回复' : 'Stop response')"><UiIcon name="loading" v-if="stopping" :size="14" class="spin" /><Square v-else :size="12" fill="currentColor" /></button><button class="send-button" :disabled="!canSubmit(draft, sending, uploading, loading)" @click="send()" :aria-label="busy ? (uiZh ? '发送更新并改变方向' : 'Send update and change direction') : (uiZh ? '发送消息' : 'Send message')"><UiIcon name="loading" v-if="sending" :size="15" class="spin" /><UiIcon name="arrow-up" v-else :size="16" /></button></div><div class="composer-toolbar"><div><UiIcon name="loading" v-if="uploading" :size="18" class="spin composer-uploading" /><ComposerAdd v-else :disabled="uploading || loading" :zh="uiZh" @pick="chooseFiles" @paste="pasteSequences" /><ModelPicker v-model="selectedModel" @update:model-value="chooseForRetry" @update:effort="chooseForRetry" v-model:effort="selectedEffort" :options="modelOptions" :effort-options="effortOptions" :default-model="status.model" :disabled="loading || sending" :zh="uiZh" /></div><div><span v-if="busy" class="steer-hint">{{ stopping ? (uiZh ? '正在停止…' : 'Stopping…') : (uiZh ? '你可以改变方向' : 'You can change direction') }}</span><span class="keyboard-hint">{{ uiZh ? 'Shift ↵ 换行' : 'Shift ↵ new line' }}</span></div></div></div><input ref="fileInput" type="file" multiple :accept="fileAccept" class="visually-hidden" :aria-label="uiZh ? '选择研究文件' : 'Choose research files'" @change="uploadFiles(($event.target as HTMLInputElement).files!)"></div>
    </main>

    <button v-if="inspector && view === 'chat' && narrowScreen" class="materials-scrim" :aria-label="uiZh ? '关闭资料' : 'Close materials'" @click="inspector = false"></button>
    <aside v-if="inspector && view === 'chat'" class="inspector" :inert="!!modal" @keydown="narrowScreen && dialogKey($event)" :class="{ 'research-inspector': pane === 'research' || (pane === 'documents' && docMode === 'preview') }">
      <div class="inspector-header"><span class="action-label">{{ uiZh ? '资料' : 'Materials' }}</span><button class="icon-button" @click="preserveDocDraft(); inspector = false" :aria-label="uiZh ? '关闭资料' : 'Close materials'"><UiIcon name="close" :size="17" /></button></div><div class="inspector-tabs" role="tablist" :aria-label="uiZh ? '资料分类' : 'Material categories'" @keydown="tabKey"><button v-for="tab in materialTabs" :key="tab.id" role="tab" :tabindex="pane === tab.id ? 0 : -1" :aria-selected="pane === tab.id" :class="{ active: pane === tab.id }" @click="pane = tab.id"><component :is="tab.icon" :size="15" />{{ tab.label }}<span v-if="tab.count" class="tab-count">{{ tab.count }}</span></button></div>
      <!-- Five panes each explaining themselves is five explanations of an empty
           research. One statement of what this panel is for, and the one action that
           puts something in it, is more use than any of them. -->
      <div v-if="materialsEmpty" class="materials-empty">
        <h2>{{ uiZh ? '这项研究还没有产出' : 'Nothing saved yet' }}</h2>
        <p>{{ uiZh ? '评估、证据、序列图和报告会在你和 AMPilot 工作的过程中出现在这里。也可以先把你手上的材料放进来。' : 'Evaluations, evidence, sequence maps and reports appear here as you and AMPilot work. You can also start by putting your own material in.' }}</p>
        <button class="primary small-button" @click="preserveDocDraft(); inspector = false; chooseFiles('')">{{ uiZh ? '添加材料' : 'Add material' }}<UiIcon name="arrow-up-right" :size="14" /></button>
      </div>
      <div v-if="pane === 'overview' && !materialsEmpty" class="inspector-scroll overview-scroll"><MaterialsOverview :items="state.research_items" :artifacts="state.artifacts" :attachments="state.attachments" :decisions="state.decisions" :sources="state.sources" :zh="uiZh" @open="openFromOverview" /></div>
      <SequenceLibrary :thread-id="currentId" v-if="pane === 'sequences'" :items="state.research_items" :files="state.attachments" :uploading="uploading || loading" :zh="uiZh" @open="openSequence" @imported="async id => { await refresh(); openSequence(id); }" @upload="chooseFiles('')" @discuss="discussAnalysis" />
      <ResearchPanel v-if="researchVisited" v-show="pane === 'research'" :key="currentId" :note-target="noteTarget" @located="noteTarget = null" @input="openInput()" @evidence="openSource($event, true)" :note-seed="noteSeed" @seeded="noteSeed = null" :thread-id="currentId" :item-id="researchId" :items="state.research_items" :notes="state.researcher_notes || []" :decisions="state.decisions" :busy="busy" :zh="uiZh" @open="openResearch" @discuss="discussAnalysis" @explore="openSequence" @updated="refresh" @undo="undoDecision" @decision="openDecision" @source="locateMessage" />
      <div v-if="pane === 'sources'" class="inspector-scroll"><template v-if="selectedSource"><button v-if="sourceReturn" class="material-return" :title="sourceReturn.title" @click="returnToAnalysis"><UiIcon name="arrow-left" :size="15" /><span>{{ uiZh ? '返回分析' : 'Back to analysis' }}<strong>{{ sourceReturn.title }}</strong></span></button><button class="text-button back" @click="sourceId = ''"><UiIcon name="arrow-left" :size="14" />{{ uiZh ? '所有来源' : 'All sources' }}</button><div class="source-detail"><span class="eyebrow">{{ sourceProvider(selectedSource) }} · {{ sourceCoverage(selectedSource) }} · {{ selectedSource.year || (uiZh ? '年份未知' : 'Year unavailable') }}</span><h2 tabindex="-1">{{ sourceTitle(selectedSource.title) }}</h2><a v-if="publicSourceUrl(selectedSource.url)" :href="publicSourceUrl(selectedSource.url)!" target="_blank" rel="noopener noreferrer" class="text-button">{{ uiZh ? '打开原始来源' : 'Open original source' }}<ExternalLink :size="13" /></a><div class="source-excerpt">{{ selectedSource.excerpt || (uiZh ? '此记录没有摘要或全文，无法确立实验结果。' : 'This record has no abstract or full text. It cannot establish an experimental result.') }}</div><details v-if="relatedSavedPassages.length" class="source-caveat"><summary>{{ uiZh ? `来自这份文档的其他已保存段落（${relatedSavedPassages.length}）` : `Other saved passages from this document (${relatedSavedPassages.length})` }}</summary><p>{{ uiZh ? '这些段落来自同一文档与语料库版本，提供额外背景信息。' : 'These passages provide additional context from the same document and corpus version.' }}</p><button v-for="passage in relatedSavedPassages" :key="passage.id" class="text-button" @click="sourceId = passage.id">{{ uiZh ? '段落' : 'Passage' }} {{ passage.provenance.chunk_index + 1 }}<ArrowUpRight :size="13" /></button></details><div class="source-caveat"><strong>{{ uiZh ? '这项证据的局限' : 'Limits of this evidence' }}</strong><p>{{ selectedSource.limitation }}</p></div><dl class="source-metadata"><template v-if="selectedSource.url && !publicSourceUrl(selectedSource.url)"><dt>{{ uiZh ? '来源引用' : 'Source reference' }}</dt><dd>{{ selectedSource.url }}</dd></template><dt>{{ uiZh ? '证据类型' : 'Evidence type' }}</dt><dd>{{ selectedSource.evidence_level }}</dd><dt>{{ uiZh ? '来源信息' : 'Provenance' }}</dt><dd>{{ sourceProvenance(selectedSource) }}</dd><dt>{{ uiZh ? '许可协议' : 'License' }}</dt><dd>{{ selectedSource.license }}</dd><dt v-if="selectedSource.doi">DOI</dt><dd v-if="selectedSource.doi">{{ selectedSource.doi }}</dd></dl><button class="quiet full-width" @click="discussAnalysis(uiZh ? `请审查这个来源（${selectedSource.id}）：${sourceTitle(selectedSource.title)}。它能支持什么？又不能确立什么？` : 'Review this source (' + selectedSource.id + '): ' + sourceTitle(selectedSource.title) + '. What does it support, and what does it not establish?')">{{ uiZh ? '讨论这项证据' : 'Discuss this evidence' }}</button></div></template><template v-else><div class="panel-intro"><h2>{{ uiZh ? '让证据始终可见。' : 'Keep the evidence in view.' }}</h2><p>{{ uiZh ? '你对话中引用的来源会保存在这里。你也可以直接搜索。' : 'Sources cited in your conversation stay here. You can also search directly.' }}</p></div><form class="evidence-search evidence-search--scoped" @submit.prevent="searchEvidence" :aria-busy="searching">
          <div class="evidence-scope" role="group" :aria-label="uiZh ? '搜索范围' : 'Search scope'">
            <button type="button" :aria-pressed="searchScope === 'local'" :disabled="searching" @click="searchScope = 'local'">{{ uiZh ? '本地文献库' : 'Local library' }}</button>
            <button type="button" :aria-pressed="searchScope === 'online'" :disabled="searching" @click="searchScope = 'online'">{{ uiZh ? '在线论文' : 'Online papers' }}</button>
          </div>
          <label class="evidence-provider">
            <span>{{ searchScope === 'online' ? (uiZh ? '搜索位置' : 'Search in') : (uiZh ? '合集' : 'Collection') }}</span>
            <select v-if="searchScope === 'online'" v-model="searchProvider" :aria-label="uiZh ? '在线论文来源' : 'Online paper provider'" :disabled="searching"><option value="europe_pmc">Europe PMC</option><option value="pubmed">PubMed</option></select>
            <select v-else v-model="searchCollection" :aria-label="uiZh ? '搜索合集' : 'Search collection'" :disabled="searching"><option value="literature">{{ uiZh ? '文献' : 'Literature' }}</option><option value="formulation">{{ uiZh ? '制剂证据' : 'Formulation evidence' }}</option><option value="amp">{{ uiZh ? 'AMP 数据库' : 'AMP Database' }}</option><option value="knowledge">{{ uiZh ? '研究语料库' : 'Research corpus' }}</option></select>
          </label>
          <label v-if="searchScope === 'local' && searchCollection === 'knowledge'" class="evidence-provider"><span>{{ uiZh ? '文档类型' : 'Document type' }}</span><select v-model="corpusType" :aria-label="uiZh ? '语料库文档类型' : 'Corpus document type'" :disabled="searching"><option value="">{{ uiZh ? '所有文档类型' : 'All document types' }}</option><option value="paper">{{ uiZh ? '论文' : 'Papers' }}</option><option value="trial">{{ uiZh ? '临床试验' : 'Trials' }}</option><option value="patent">{{ uiZh ? '专利' : 'Patents' }}</option><option value="drug">{{ uiZh ? '药物' : 'Drugs' }}</option><option value="gene">{{ uiZh ? '基因' : 'Genes' }}</option><option value="protein">{{ uiZh ? '蛋白质' : 'Proteins' }}</option><option value="protein_sequence">{{ uiZh ? '蛋白质序列' : 'Protein sequences' }}</option></select></label>
          <label v-if="searchScope === 'online'" class="evidence-provider"><span>{{ uiZh ? '匹配范围' : 'Match in' }}</span><select v-model="paperSearchScope" :aria-label="uiZh ? '论文搜索字段' : 'Paper search fields'" :disabled="searching"><option value="title_abstract">{{ uiZh ? '标题与摘要' : 'Title & abstract' }}</option><option value="all_text">{{ uiZh ? '所有已索引文本' : 'All indexed text' }}</option></select></label>
          <div class="evidence-query"><input v-model="searchText" :maxlength="searchScope === 'online' ? 350 : 400" :placeholder="searchScope === 'online' ? (uiZh ? '例如：抗菌肽 水凝胶' : 'e.g. antimicrobial peptide hydrogel') : (uiZh ? '关键词，例如：hydrogel' : 'Keywords, e.g. hydrogel')" :aria-label="uiZh ? '搜索研究来源' : 'Search research sources'" :disabled="searching"><button class="icon-button" :disabled="searching || !searchText.trim()" :aria-label="searchScope === 'online' ? (uiZh ? '搜索在线论文' : 'Search online papers') : (uiZh ? '搜索本地文献库' : 'Search local library')"><LoaderCircle v-if="searching" :size="17" class="spin" /><UiIcon name="search" v-else :size="17" /></button></div>
        </form>
        <p v-if="searchScope === 'local' && searchCollection === 'knowledge' && status.research_corpus?.chunk_count" class="evidence-search-hint">{{ Number(status.research_corpus.chunk_count).toLocaleString(uiZh ? 'zh-CN' : 'en-US') }} {{ uiZh ? '个段落' : 'passages' }} · {{ Number(status.research_corpus.document_count).toLocaleString(uiZh ? 'zh-CN' : 'en-US') }} {{ uiZh ? '份文档。比较结论前请先阅读原始上下文。' : 'documents. Read the original context before comparing findings.' }}</p>
        <p v-if="searchResult?.retrieval" class="evidence-search-hint" role="status">{{ searchResult.retrieval.retrieval_policy === 'hybrid' ? (uiZh ? '语义 + 关键词搜索' : 'Semantic + keyword search') : searchResult.retrieval.retrieval_policy === 'semantic' ? (uiZh ? '语义搜索' : 'Semantic search') : (uiZh ? '关键词搜索' : 'Keyword search') }}<template v-if="searchResult.retrieval.status === 'degraded'"> · {{ uiZh ? '语义搜索目前不可用；以下为关键词匹配结果。' : 'Semantic search is currently unavailable; these are keyword matches.' }}</template></p>
        <p v-if="searchScope === 'online'" class="evidence-search-hint">{{ uiZh ? '使用公开的科学关键词搜索。你找到的论文会保留在你的研究文献库中。' : 'Search with public scientific keywords. Papers you find stay in your research library.' }}</p>
        <div v-if="searching" class="evidence-search-progress" role="status"><span>{{ uiZh ? `正在搜索${searchScope === 'online' ? paperProvider(searchProvider) : '你的本地文献库'}…` : `Searching ${searchScope === 'online' ? paperProvider(searchProvider) : 'your local library'}…` }}</span></div>
        <div v-if="searchError" class="evidence-search-error" role="alert"><p>{{ searchError }}</p><button type="button" class="text-button" @click="searchEvidence">{{ uiZh ? '重试' : 'Try again' }}</button></div>
        <div v-if="searchResult || searchError" class="search-summary evidence-search-summary" aria-live="polite">
          <template v-if="searchResult"><p class="subtle">{{ searchResult.sources.length }} {{ uiZh ? '个来源' : (searchResult.sources.length === 1 ? 'source' : 'sources') }} · {{ searchScopeLabel }}<template v-if="paperSearchScopeLabel"> · {{ paperSearchScopeLabel }}</template></p><p class="evidence-result-query">“{{ searchResult.query }}”</p><p v-if="searchResult.scope === 'official_metadata_api'" class="evidence-search-hint">{{ uiZh ? '每篇论文都标注了覆盖范围。摘要并不等于全文审查。' : 'Coverage is shown for each paper. Abstracts are not a full-text review.' }}</p><details v-if="searchResult.effective_query || searchResult.scope_note" class="evidence-query-details"><summary>{{ uiZh ? '搜索详情' : 'Search details' }}</summary><p v-if="searchResult.scope_note">{{ searchResult.scope_note }}</p><code v-if="searchResult.effective_query">{{ searchResult.effective_query }}</code></details></template>
          <button class="text-button" @click="searchResult = null; searchError = ''">{{ uiZh ? `显示所有已保存的来源（${state.sources.length}）` : `Show all saved sources (${state.sources.length})` }}</button>
        </div>
        <div v-if="!searching && !searchError" class="source-list evidence-results"><button v-for="source in visibleSources" :key="source.id" @click="openSource(source.id)"><span class="source-index"><BookOpen :size="16" /></span><span><strong>{{ sourceTitle(source.title) }}</strong><small>{{ source.year || (uiZh ? '年份未知' : 'Year unavailable') }} · {{ sourceProvider(source) }}<span class="evidence-source-coverage">{{ sourceCoverage(source) }}</span></small></span><ChevronRight :size="14" /></button></div>
        <div v-if="searchResult && !searchResult.sources.length && !searching && !searchError" class="panel-empty evidence-empty pilot-panel-empty"><p>{{ uiZh ? '没有匹配的来源' : 'No matching sources' }}</p><small>{{ uiZh ? '试试更宽泛的关键词或另一个来源。' : 'Try broader keywords or another source.' }}</small></div>
        <div v-else-if="!state.sources.length && !searchResult && !searching && !searchError" class="panel-empty pilot-panel-empty"><p>{{ uiZh ? '还没有来源' : 'No sources yet' }}</p><small>{{ uiZh ? '搜索你的文献库或已发表的论文。' : 'Search your library or published papers.' }}<br>{{ uiZh ? 'AMPilot 也会在你们讨论时自动搜索。' : 'AMPilot can also search as you discuss.' }}</small></div></template></div>

      <div v-if="pane === 'documents'" class="documents-panel"><template v-if="docId"><div class="document-heading"><button class="text-button back" @click="preserveDocDraft(); docId = ''"><UiIcon name="arrow-left" :size="14" />{{ uiZh ? '所有文档' : 'All documents' }}</button><input v-model="docTitle" :aria-label="uiZh ? '文档标题' : 'Document title'"><div class="document-tools"><div><button :class="{ active: docMode === 'edit' }" @click="docMode = 'edit'; documentReviewOpen = false">{{ uiZh ? '编辑' : 'Edit' }}</button><button :class="{ active: docMode === 'preview' }" @click="docMode = 'preview'; documentReviewOpen = false">{{ uiZh ? '预览' : 'Preview' }}</button></div><div><button class="icon-button small" @click="historyDoc" :aria-label="uiZh ? '版本历史' : 'Version history'"><History :size="15" /></button><button class="icon-button small" @click="exportDoc" :aria-label="uiZh ? '导出文档' : 'Export document'"><Download :size="15" /></button><button class="save-document" :disabled="saving || !dirty" @click="saveDoc"><Save :size="14" />{{ saving ? (uiZh ? '正在保存' : 'Saving') : (uiZh ? '保存' : 'Save') }}</button></div></div><div class="document-status"><button class="text-button report-export" :disabled="dirty" @click="openReport">{{ uiZh ? '打开图示报告 ↗' : 'Open illustrated report ↗' }}</button><button class="text-button" :disabled="dirty" @click="exportReport">{{ uiZh ? '下载HTML' : 'Download HTML' }}</button><button class="text-button" :disabled="dirty" :title="dirty ? (uiZh ? '请先保存你的编辑，才能将其包含在压缩包内' : 'Save your edits to include them in the bundle') : (uiZh ? 'Markdown、图示与图文HTML' : 'Markdown, figures and illustrated HTML')" @click="exportBundle">{{ uiZh ? '下载可编辑压缩包' : 'Download editable bundle' }}</button><span>{{ uiZh ? '版本' : 'Version' }} {{ docVersion }} · {{ dirty ? (uiZh ? '未保存的编辑' : 'Unsaved edits') : (uiZh ? '已保存' : 'Saved') }}</span></div><div v-if="state.artifacts.find((a: Row) => a.id === docId)?.version !== docVersion" class="document-conflict">{{ uiZh ? '有更新的版本可用。你的编辑已保存在本地。' : 'A newer version is available. Your edits are saved locally.' }}<button class="text-button" @click="exportDoc">{{ uiZh ? '导出你的编辑' : 'Export your edits' }}</button><button class="text-button" @click="loadLatestDoc()">{{ uiZh ? '加载最新版本' : 'Load latest version' }}</button></div></div><DocumentReview v-if="state.artifacts.find((a: Row) => a.id === docId)" :key="docId" :thread-id="currentId" :document="state.artifacts.find((a: Row) => a.id === docId)!" :dirty="dirty" :version="docVersion" :expanded="documentReviewOpen" :zh="uiZh" @opened="documentReviewOpen = $event" @updated="refresh" @discuss="discussAnalysis" @source="openSource" @research="openResearch" @file="openFile" /><div v-if="showVersions && !documentReviewOpen" class="version-list"><button v-for="version in versions" :key="version.version" @click="restoreDoc(version)"><span>{{ uiZh ? '版本' : 'Version' }} {{ version.version }}<small>{{ version.author === 'agent' ? 'AMPilot' : version.author === 'user' ? (uiZh ? '你' : 'You') : (uiZh ? '导入' : 'Import') }} · {{ new Date(version.created).toLocaleString(uiZh ? 'zh-CN' : 'en-US') }}</small></span><RotateCcw :size="14" /></button></div><DocumentEditor v-if="docMode === 'edit'" v-show="!documentReviewOpen" :key="docId" v-model="docText" /><div v-else v-show="!documentReviewOpen" class="document-preview"><Markdown :text="docText" embed-sequences :thread-id="currentId" :sequence-versions="state.artifacts.find((a: Row) => a.id === docId)?.sequence_versions || {}" readable @source="openSource" @document="openDocumentLink" @discuss="discussAnalysis" @perspective="documentPerspective" /></div></template><div v-else class="inspector-scroll"><div class="panel-intro"><h2>{{ uiZh ? '给你的思考留出演变的空间。' : 'Give your thinking room to evolve.' }}</h2><p>{{ uiZh ? '和AMPilot一起编辑。每次保存都会保留一个可以返回的版本。' : 'Edit alongside AMPilot. Every save keeps a version you can return to.' }}</p></div><button class="quiet full-width" @click="newDoc"><UiIcon name="plus" :size="16" />{{ uiZh ? '新建研究笔记' : 'New research note' }}</button><div class="document-list"><button v-for="doc in state.artifacts" :key="doc.id" @click="openDoc(doc)"><FileText :size="19" /><span><strong>{{ doc.title }}</strong><small>{{ uiZh ? '版本' : 'Version' }} {{ doc.version }} · {{ doc.review?.label || (doc.stale ? (uiZh ? '需要复核' : 'Needs review') : (uiZh ? '草稿' : 'Draft')) }}</small></span><ChevronRight :size="14" /></button></div><div v-if="decisions.length" class="decisions"><h3>{{ uiZh ? '已采纳的决策' : 'Adopted decisions' }}</h3><div v-for="decision in decisions" :key="decision.id"><p>{{ decision.title }}</p><button class="text-button" @click="undoDecision(decision.id)"><RotateCcw :size="13" />{{ uiZh ? '撤销' : 'Undo' }}</button></div></div><div v-if="!state.artifacts.length && !decisions.length" class="panel-empty pilot-panel-empty"><p>{{ uiZh ? '还没有文档' : 'No documents yet' }}</p><small>{{ uiZh ? '让AMPilot把讨论整理成笔记，' : 'Ask AMPilot to turn a discussion into notes,' }}<br>{{ uiZh ? '或者从一份空白文档开始。' : 'or start with a blank document.' }}</small></div></div></div>

      <div v-if="pane === 'files'" class="inspector-scroll"><template v-if="selectedFile"><button class="text-button back" @click="fileId = ''; preview = null"><UiIcon name="arrow-left" :size="14" />{{ uiZh ? '所有文件' : 'All files' }}</button><div class="file-heading"><FileText :size="23" /><h2>{{ selectedFile.name }}</h2></div><p class="subtle">{{ Math.max(1, Math.round(selectedFile.payload.bytes / 1024)) }} KB · {{ selectedFile.payload.format.toUpperCase() }}<span v-if="selectedFile.payload.row_count"> · {{ selectedFile.payload.row_count }} {{ uiZh ? '行' : (selectedFile.payload.row_count === 1 ? 'row' : 'rows') }}</span></p><p v-for="warning in selectedFile.payload.warnings" :key="warning" class="file-warning">{{ warning }}</p><div class="file-actions"><a :href="`${prefix}/threads/${currentId}/files/${fileId}/download`" class="text-button" download><Download :size="14" />{{ uiZh ? '下载原始文件' : 'Download original' }}</a><button class="text-button" @click="attached.includes(fileId) || attached.push(fileId); composer?.focus(); tell(uiZh ? '已添加到你的下一条消息' : 'Added to your next message')"><Paperclip :size="14" />{{ uiZh ? '添加到对话' : 'Add to conversation' }}</button><a v-if="selectedFile.payload.format === 'genbank'" :href="`${prefix}/threads/${currentId}/files/${fileId}/sbol`" class="text-button" download :title="uiZh ? 'SBOL 3（Turtle）· 合成生物学的数据标准，别的工具可以直接读' : 'SBOL 3 (Turtle) — the field\'s own data standard, readable by other tools'"><Download :size="14" />{{ uiZh ? '下载 SBOL' : 'Download SBOL' }}</a></div><button v-if="selectedFile.payload.format === 'genbank'" class="primary full-width" @click="openSequence(fileId)">{{ uiZh ? '打开交互式序列视图' : 'Open interactive sequence view' }}</button><template v-if="selectedFile.payload.columns"><div class="table-scroll file-preview"><table><thead><tr><th v-for="column in selectedFile.payload.columns" :key="column">{{ column }}</th></tr></thead><tbody><tr v-for="(row, index) in previewRows" :key="index"><td v-for="column in selectedFile.payload.columns" :key="column">{{ row[column] }}</td></tr></tbody></table></div><p class="subtle">{{ uiZh ? `显示 ${previewRows.length} / ${previewMatches.length} 行${previewQuery ? '（已筛选）' : ''}${previewLoading ? ' · 正在读取完整表格…' : ''} · 原始文件存储在本地` : `Showing ${previewRows.length} of ${previewMatches.length}${previewQuery ? ' matching' : ''} rows${previewLoading ? ' · loading the full table…' : ''} · Original file stored locally` }}</p><label v-if="selectedFile.payload.rows.length > 20" class="preview-filter"><span class="visually-hidden">{{ uiZh ? '在这个文件里搜索' : 'Search this file' }}</span><input v-model="previewQuery" type="search" :placeholder="uiZh ? '搜索候选ID或序列…' : 'Search a candidate ID or sequence…'"></label><p v-if="previewQuery && !previewMatches.length" class="subtle">{{ uiZh ? '没有匹配的行。' : 'No matching rows.' }}</p><button v-if="previewMatches.length > previewRows.length" class="quiet full-width" @click="previewLimit += 200">{{ uiZh ? `显示更多（还有 ${previewMatches.length - previewRows.length} 行）` : `Show more (${previewMatches.length - previewRows.length} remaining)` }}</button><button v-if="!preview" class="quiet full-width" @click="startPreview" :disabled="previewing"><FileSpreadsheet :size="16" />{{ previewing ? (uiZh ? '正在检查…' : 'Checking…') : (uiZh ? '导入为观测数据' : 'Import as observations') }}</button><div v-if="preview" class="import-section"><h3>{{ uiZh ? '匹配你的列' : 'Match your columns' }}</h3><p>{{ uiZh ? '原始单位与实验条件会被保留。缺失值不会被自动填充。' : 'Original units and conditions are preserved. Missing values are never filled in automatically.' }}</p><label v-for="(label, key) in endpointLabels" :key="key">{{ label }}<select v-model="mapping[key]" @change="previewResults"><option value="">{{ uiZh ? '选择一列' : 'Choose a column' }}</option><option v-for="column in selectedFile.payload.columns" :key="column" :value="column">{{ column }}</option></select></label><div class="import-summary" :class="{ blocked: preview.blocked }"><Check v-if="!preview.blocked" :size="16" /><CircleHelp v-else :size="16" /><span>{{ preview.ready }} {{ uiZh ? '行已就绪' : (preview.ready === 1 ? 'row ready' : 'rows ready') }}<span v-if="preview.blocked"> · {{ preview.blocked }} {{ uiZh ? '行需要处理' : (preview.blocked === 1 ? 'row needs attention' : 'rows need attention') }}</span></span></div><ul v-if="preview.blocked" class="validation-errors"><li v-for="row in preview.rows.filter((r: Row) => r.errors.length).slice(0, 8)" :key="row.row_index">{{ uiZh ? '第' : 'Row' }} {{ row.row_index + 2 }}{{ uiZh ? '行：' : ': ' }}{{ row.errors.join('; ') }}</li></ul><button class="primary full-width" :disabled="preview.blocked > 0 || !preview.ready || importing || previewing" @click="importResults">{{ importing ? (uiZh ? '正在保存…' : 'Saving…') : (uiZh ? '保存观测数据' : 'Save observations') }}</button></div></template><pre v-else class="text-file">{{ selectedFile.payload.text }}</pre></template><template v-else><div class="panel-intro"><h2>{{ uiZh ? '你的数据属于这场对话。' : 'Your data belongs in the conversation.' }}</h2><p>{{ uiZh ? '添加论文、实验记录或结果表格。支持PDF、Excel、CSV、文本和FASTA，每份文件最大8MB。' : 'Add papers, lab notes, or result tables. PDF, Excel, CSV, text, and FASTA are supported, up to 8 MB per file.' }}</p></div><button class="upload-zone pilot-upload-zone" @click="chooseFiles('')" :disabled="uploading || loading"><strong>{{ uiZh ? '选择文件，或拖放到这里' : 'Choose files or drop them here' }}</strong><small>{{ uiZh ? '原始文件存储在本地' : 'Original files are stored locally' }}</small></button><div class="document-list"><button v-for="file in state.attachments" :key="file.id" @click="openFile(file.id)"><FileSpreadsheet v-if="file.payload.columns" :size="19" /><FileText v-else :size="19" /><span><strong>{{ file.name }}</strong><small>{{ file.payload.format.toUpperCase() }}{{ file.payload.row_count ? ' · ' + file.payload.row_count + (uiZh ? ' 行' : (file.payload.row_count === 1 ? ' row' : ' rows')) : '' }}</small></span><ChevronRight :size="14" /></button></div><div v-if="state.measurements.length" class="saved-results"><h3>{{ uiZh ? '已保存的观测数据' : 'Saved observations' }} <span class="count">{{ state.measurements.length }}</span></h3><p>{{ uiZh ? '导入的观测数据与模型预测分开存储。' : 'Imported observations are stored separately from model predictions.' }}</p><a class="text-button" :href="`${prefix}/threads/${currentId}/export?format=csv`" download><Download :size="14" />{{ uiZh ? '将观测数据导出为CSV' : 'Export observations as CSV' }}</a><div class="table-scroll"><table><thead><tr><th>{{ uiZh ? '样品' : 'Sample' }}</th><th>{{ uiZh ? '端点' : 'Endpoint' }}</th><th>{{ uiZh ? '结果' : 'Result' }}</th><th>{{ uiZh ? '条件' : 'Conditions' }}</th></tr></thead><tbody><tr v-for="measurement in state.measurements.slice(0, 100)" :key="measurement.id"><td>{{ measurement.payload.candidate_id }}</td><td>{{ measurement.payload.endpoint }}</td><td>{{ measurement.payload.qualifier === '=' ? '' : measurement.payload.qualifier }}{{ measurement.payload.value }} {{ measurement.payload.unit }}</td><td>{{ measurement.payload.condition }}</td></tr></tbody></table></div></div></template></div>
    </aside>

    <div v-if="modal" class="modal-backdrop" @click.self="modal = ''"><section class="modal" :class="{ 'history-modal': modal === 'search', 'examples-modal': modal === 'examples', 'feedback-modal': modal === 'feedback' }" role="dialog" @keydown="dialogKey" aria-modal="true" :aria-label="modal === 'settings' ? (uiZh ? '设置' : 'Settings') : modal === 'search' ? (uiZh ? '搜索研究' : 'Search research') : modal === 'examples' ? (uiZh ? '示例对话' : 'Example conversations') : modal === 'feedback' ? (uiZh ? '分享反馈' : 'Share feedback') : (uiZh ? '研究设置' : 'Research settings')"><button class="modal-close icon-button" @click="modal = ''" :aria-label="uiZh ? '关闭对话框' : 'Close dialog'"><UiIcon name="close" :size="19" /></button>
      <template v-if="modal === 'settings'"><span class="eyebrow">{{ uiZh ? '为你的研究打造' : 'Made for your research' }}</span><h2>{{ uiZh ? '设置' : 'Settings' }}</h2><p v-if="account?.role === 'guest'" class="setting-note">{{ uiZh ? '会话历史保存在此浏览器。清除网站数据会删除历史，且不会跨设备同步。服务器临时处理研究任务；关闭页面、任务结束后空闲 15 分钟清理。请在任务完成并保存后再关闭页面。提交的反馈会另存到 AMPilot 团队服务器。' : 'History is saved in this browser. Clearing site data removes it; it does not sync across devices. The server temporarily processes research and clears its cache after all pages close and tasks finish, followed by 15 minutes of inactivity. Keep the page open until results are saved. Submitted feedback is retained separately by the AMPilot team.' }}</p><dl class="settings-details"><dt>{{ uiZh ? '下一条消息' : 'Next message' }}</dt><dd>{{ modelName(selectedModel || status.model) }}</dd><dt>{{ uiZh ? '模型提供方' : 'Model provider' }}</dt><dd>{{ selectedProvider || (uiZh ? '未配置' : 'Not configured') }}</dd><dt>{{ uiZh ? '来源覆盖范围' : 'Source coverage' }}</dt><dd>{{ status.sources_scope }}</dd></dl><div class="field-label">{{ uiZh ? '研究模型' : 'Research model' }}<ModelPicker v-model="selectedModel" @update:model-value="chooseForRetry" @update:effort="chooseForRetry" :options="modelOptions" :default-model="status.model" placement="bottom" wide :zh="uiZh" /></div><div v-if="effortOptions.length" class="field-label">{{ uiZh ? '思考强度' : 'Thinking effort' }}<ReasoningPicker v-model="selectedEffort" @update:model-value="chooseForRetry" :options="effortOptions" :zh="uiZh" /></div><p class="setting-note">{{ uiZh ? '默认是"高"。"极高"可能耗时更长，但不保证证据质量更好。修改在你的下一条消息或重试时生效。' : 'High is the default. Extra high may take longer; it does not guarantee better evidence. Changes apply to your next message or retry.' }}</p><p class="setting-note">{{ uiZh ? '切换模型只影响你的下一条消息。对话和资料仍保留在一起。只有AMPilot团队启用的模型可供选择。' : 'Switch models for your next message. Conversations and materials stay together. Only models enabled by the AMPilot team are available.' }}</p><p class="setting-note">{{ uiZh ? '模型凭据由服务器统一管理。上传的文本会作为研究上下文；系统识别出的原始序列只保留在本地。' : 'Model credentials are managed on the server. Uploaded text provides research context. Recognized raw sequences stay local.' }}</p><div class="theme-row"><span>{{ uiZh ? '外观' : 'Appearance' }}</span><button class="quiet small-button" @click="setTheme(!dark)"><Sun v-if="dark" :size="16" /><Moon v-else :size="16" />{{ dark ? (uiZh ? '浅色模式' : 'Light mode') : (uiZh ? '深色模式' : 'Dark mode') }}</button></div><div class="theme-row language-row"><span>{{ uiZh ? '界面与回复语言' : 'Interface & response language' }}</span><div class="pilot-segmented" role="group" :aria-label="uiZh ? '界面语言' : 'Interface language'"><button :aria-pressed="languagePreference === 'auto'" @click="languagePreference = 'auto'">{{ uiZh ? '自动' : 'Auto' }}</button><button :aria-pressed="languagePreference === 'zh'" @click="languagePreference = 'zh'">中文</button><button :aria-pressed="languagePreference === 'en'" @click="languagePreference = 'en'">English</button></div></div><p class="setting-note">{{ uiZh ? '这个设置只影响界面按钮、状态提示等固定文案的语言。"自动"会跟随你最近发送的消息；选定中文或English后则固定为该语言，不再随消息内容变化。AMPilot自己的回复内容始终跟随你实际打字使用的语言，不受此设置影响。' : 'This only controls the language of fixed interface text -- buttons, status messages and the like. "Auto" follows your own recent messages; choosing Chinese or English fixes it regardless of what you type next. AMPilot\'s own reply content always follows the language you actually write in, independent of this setting.' }}</p><details class="integration-details"><summary>{{ uiZh ? '高级 · 开源基础设施' : 'Advanced · Open-source infrastructure' }}</summary><p>{{ uiZh ? 'AMPilot是我们自研的研究智能体。以下开源库支撑着它的运行、界面和科学工具连接。' : 'AMPilot is our own research agent. Open-source libraries support its execution, interface, and scientific tool connections.' }}</p><label v-if="!status.engine_locked" class="field-label">{{ uiZh ? '执行引擎' : 'Execution engine' }}<select v-model="engine"><option value="codex" :disabled="!status.codex_available">{{ uiZh ? 'Codex 开源运行时' : 'Codex open-source runtime' }}{{ !status.codex_available ? (uiZh ? '（不可用）' : ' (unavailable)') : '' }}</option><option value="compatible">{{ uiZh ? 'AMPilot 兼容运行时' : 'AMPilot compatible runtime' }}</option></select></label><p class="subtle">Vue · TanStack Table · CodeMirror · DOMPurify · MCP SDK</p><a class="text-button" href="/studio/THIRD_PARTY_NOTICES.txt" target="_blank" rel="noopener noreferrer">{{ uiZh ? '第三方声明' : 'Third-party notices' }}</a></details><button class="primary full-width" @click="modal = ''">{{ uiZh ? '完成' : 'Done' }}</button></template>
      <template v-else-if="modal === 'examples'">
        <span class="eyebrow">{{ uiZh ? '探索 AMPilot' : 'Explore AMPilot' }}</span>
        <h2>{{ uiZh ? '示例对话' : 'Example conversations' }}</h2>
        <p class="setting-note">{{ uiZh ? '选择一个案例，逐步查看用户与 Agent 的对话、决策和设计成果。每个案例会在新标签页打开。' : 'Choose a case to follow the conversation, decisions and saved work. Each opens in a new tab.' }}</p>
        <PublicExamples @navigate="closeSharedNavigation" :zh="uiZh" gallery />
      </template>
      <ResearchSearch @shared-open="closeSharedNavigation" v-else-if="modal === 'search'" :project-id="projectId" :project-title="activeProject.title" :zh="uiZh" @open="id => { modal = ''; switchThread(id); }" />
      <template v-else-if="modal === 'delete'"><h2>{{ uiZh ? '把这项研究移到回收站？' : 'Move this research to Trash?' }}</h2><p class="setting-note"><strong>{{ deleteTarget?.title }}</strong></p><p class="setting-note">{{ uiZh ? '进行中的工作会停止。对话、文件与文档会保留在回收站中，直到你恢复它们。它们会从研究历史与已保存的链接中消失。' : 'Active work will stop. The conversation, files and documents stay in your Trash until you restore them. They will disappear from research history and saved links.' }}</p><p v-if="accountError" class="account-error" role="alert">{{ accountError }}</p><div class="account-actions"><button class="quiet" :disabled="managing" @click="modal = ''">{{ uiZh ? '保留研究' : 'Keep research' }}</button><button class="primary" :disabled="managing" @click="deleteResearch">{{ managing ? (uiZh ? '正在移动…' : 'Moving…') : (uiZh ? '移到回收站' : 'Move to Trash') }}</button></div></template>
      <template v-else-if="modal === 'purge'"><h2>{{ uiZh ? '永久删除这项研究？' : 'Permanently delete this research?' }}</h2><p class="setting-note"><strong>{{ deleteTarget?.title }}</strong></p><p class="setting-note">{{ uiZh ? '移除当前工作区的对话、任务、研究记录、文档及此研究的文件，无法在回收站恢复。备份、已下载的导出、共享文献库、反馈和服务商日志须分别处理。此操作不承诺介质安全擦除。' : 'Remove the live conversation, tasks, research records, documents and this research’s files. Trash cannot restore them. Backups, downloaded exports, shared literature, feedback and provider logs require separate handling. This is not secure media erasure.' }}</p><label class="field-label">{{ uiZh ? '输入 DELETE 确认' : 'Type DELETE to confirm' }}<input v-model="modalTitle" autocomplete="off" /></label><p v-if="accountError" class="account-error" role="alert">{{ accountError }}</p><div class="account-actions"><button class="quiet" :disabled="managing" @click="openTrash">{{ uiZh ? '返回回收站' : 'Back to Trash' }}</button><button class="primary" :disabled="managing || modalTitle !== 'DELETE'" @click="purgeResearch">{{ uiZh ? '永久删除' : 'Permanently delete' }}</button></div></template>
      <template v-else-if="modal === 'trash'"><span class="eyebrow">{{ uiZh ? '还有改变主意的空间' : 'Room to change your mind' }}</span><h2>{{ uiZh ? '回收站' : 'Trash' }}</h2><p class="setting-note">{{ uiZh ? '恢复一段对话及其文件与文档。研究任务会保持停止状态。' : 'Restore a conversation with its files and documents. Research tasks will stay stopped.' }}</p><p v-if="accountError" class="account-error" role="alert">{{ accountError }}</p><p v-if="managing && !trashRows.length" role="status" class="setting-note">{{ uiZh ? '正在打开回收站…' : 'Opening Trash…' }}</p><div v-for="row in trashRows" :key="row.id" class="trash-row"><span><strong>{{ row.title }}</strong><small>{{ (row.state === 'archived' ? (uiZh ? '已归档 · ' : 'Archived · ') : '') + new Date(row.trashed_at || row.updated).toLocaleDateString(uiZh ? 'zh-CN' : 'en-US') }}</small></span><button v-if="row.state === 'trashed'" class="quiet small-button" :disabled="managing" @click="askPurge(row)">{{ uiZh ? '永久删除' : 'Permanently delete' }}</button><button class="quiet small-button" :disabled="managing" @click="restoreResearch(row)"><RotateCcw :size="14" />{{ uiZh ? '恢复' : 'Restore' }}</button></div><div v-if="!managing && !trashRows.length" class="panel-empty"><p>{{ uiZh ? '这里空空如也，一切正常！' : 'Nothing here. All clear!' }}</p></div></template>
      <template v-else-if="modal === 'account'"><span class="eyebrow">{{ uiZh ? '你的研究空间' : 'Your research space' }}</span><h2>{{ account?.role === 'guest' ? (uiZh ? '此浏览器的研究' : 'Research in this browser') : (uiZh ? '账户' : 'Account') }}</h2><div class="account-identity"><BrandMark /><span><strong>{{ account?.username }}</strong><small>{{ account?.role === 'guest' ? (uiZh ? '无需登录 · 本地历史' : 'No sign-in · local history') : account?.role === 'admin' ? (uiZh ? '管理员' : 'Administrator') : (uiZh ? '受邀研究者' : 'Invited researcher') }}</small></span></div><p class="setting-note">{{ uiZh ? '你的对话、文件、图谱与研究文档与其他访客相互独立。所有人都可以浏览公开的 AMP 参考库。' : 'Your conversations, files, maps and research documents are separate from other visitors. Everyone can explore the public AMP reference library.' }}</p><p v-if="account?.role === 'guest'" class="setting-note">{{ uiZh ? '历史保存在当前浏览器。清除网站数据会删除历史；同一浏览器配置中的使用者可以访问这些历史。反馈会单独提交给团队保存。' : 'History lives in this browser. Clearing site data removes it; people using the same browser profile can access it. Feedback is submitted separately and retained by the team.' }}</p><p v-if="accountUsage.daily_limit" class="setting-note"><strong>{{ uiZh ? `今日已使用 ${accountUsage.used} / ${accountUsage.daily_limit} 次研究轮次` : `${accountUsage.used} / ${accountUsage.daily_limit} research turns today` }}</strong><br>{{ uiZh ? `将于 ${accountUsage.resets} 重置。额度用完后，已保存的研究仍可查看。` : `Resets at ${accountUsage.resets}. Saved research stays available when the allowance is used.` }}</p><p v-if="accountError" class="account-error" role="alert">{{ accountError }}</p><p v-if="account?.role !== 'guest'" class="setting-note">{{ uiZh ? '如需重设密码或账户帮助，请联系AMPilot团队。' : 'For a new password or account help, contact the AMPilot team.' }}</p><template v-if="accountsEnabled"><p class="setting-note">{{ uiZh ? '在共享电脑上请记得退出登录。此浏览器标签页中未发送的草稿会被清除；已保存的研究会被保留。' : 'Sign out on a shared computer. Unsent drafts in this browser tab will be cleared; saved research is kept.' }}</p><button class="quiet full-width" @click="emit('sign-out')">{{ uiZh ? '退出登录' : 'Sign out' }}</button></template></template>
      <FeedbackPanel v-else-if="modal === 'feedback'" :zh="uiZh" :thread-id="view === 'chat' ? currentId : ''" :model="selectedModel || status.model || ''" :page="view === 'planner' ? 'measurement_planning' : 'research'" @close="modal = ''" />
      <template v-else-if="modal === 'rename'"><h2>{{ uiZh ? '为这项研究命名' : 'Name this research' }}</h2><form @submit.prevent="rename"><label class="field-label">{{ uiZh ? '研究标题' : 'Research title' }}<input v-model="modalTitle" maxlength="140" autofocus required></label><button class="primary full-width">{{ uiZh ? '保存标题' : 'Save title' }}</button></form></template>
      <template v-else-if="modal === 'project' || modal === 'newProject'"><h2>{{ modal === 'newProject' ? (uiZh ? '新建项目' : 'New project') : (uiZh ? '共享的项目背景' : 'Shared project context') }}</h2><p class="setting-note">{{ uiZh ? '添加你的目标、已知条件与偏好。AMPilot会在这个项目未来的对话中参考它们。' : 'Add your goals, known conditions, and preferences. AMPilot will reference them in future conversations in this project.' }}</p><form @submit.prevent="saveProject"><label class="field-label">{{ uiZh ? '项目名称' : 'Project name' }}<input v-model="projectTitle" required maxlength="140"></label><label class="field-label">{{ uiZh ? '研究背景' : 'Research context' }}<textarea v-model="projectNotes" rows="7" :placeholder="uiZh ? '研究主题、应用场景、现有数据，以及你想重点关注的问题……' : 'Research subject, application, existing data, and the questions you want to focus on…'"></textarea></label><button class="primary full-width">{{ uiZh ? '保存项目背景' : 'Save project context' }}</button></form></template>
      <template v-else-if="modal === 'legacy'"><h2>{{ uiZh ? '以往的研究' : 'Previous research' }}</h2><p class="setting-note">{{ uiZh ? '将一次以往的会话导入为可编辑的研究背景。原始记录仍然可用。此前的自动选择不会被采纳为决策。' : 'Import a previous session as editable research context. Original records remain available. Earlier automatic selections are not adopted as decisions.' }}</p><div class="modal-thread-list"><button v-for="row in legacy" :key="row.run_id" @click="importLegacy(row)"><History :size="17" /><span>{{ row.title || row.user_goal || row.run_id }}</span><ArrowUpRight :size="15" /></button></div></template>
    </section></div>
    <DecisionEditor v-if="decisionEditor && currentId" :key="currentId + (decisionEditor.decision?.id || decisionEditor.message?.id || 'new')" :thread-id="currentId" :revision="state.thread.revision" :decision="decisionEditor.decision" :message="decisionEditor.message" :seed="decisionEditor.seed" :busy="busy" :zh="uiZh" @close="decisionEditor = null" @saved="refresh" @updated="refresh" />
    <SequenceExplorer v-if="sequenceTarget" :key="currentId + sequenceTarget + sequenceVersion" :construct-version="sequenceVersion" :thread-id="currentId" :target-id="sequenceTarget" :decision-review="state.research_items.find((i: Row) => i.id === sequenceTarget)?.decision_review" :zh="uiZh" @close="closeSequence" @uploaded="refresh" @updated="refresh" @version="openSequence(sequenceTarget, $event)" @discuss="text => { closeSequence(); discussAnalysis(text); }" />
    <div v-if="dragDepth > 0" class="pilot-drop-overlay" aria-hidden="true"><div><strong>{{ uiZh ? '把文件拖放到这项研究中' : 'Drop files into this research' }}</strong><span>{{ uiZh ? '最多10个文件 · 每个最大8MB' : 'Up to 10 files · 8 MB each' }}</span></div></div>
    <div v-if="toast" class="toast" role="status"><Check :size="15" />{{ toast }}</div>
  </div>
</template>

<style scoped>
.transport-warning { margin:0 0 6px; text-align:center; font-size:12px; line-height:1.4; color:var(--secondary); }
.update-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 4px 12px;
  padding: 6px 12px; font-size: 13px; color: var(--ink); background: var(--warn-soft); border-bottom: 1px solid var(--line); }
.continue-clarification { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 12px;
  margin: 0 3px 8px; color: var(--secondary); font-size: 13px; line-height: 1.5; }
.continue-clarification span { flex: 1 1 230px; }
.continue-clarification button { flex-shrink: 0; font-size: inherit; }
.main-space--shared{min-width:0;overflow:hidden}.main-space--shared>.public-chat{flex:1;min-height:0;height:auto}
.feedback-modal { width:min(640px, calc(100vw - 30px)); max-height:calc(100dvh - 40px); overflow:auto; }
.planner-scroll { flex:1; overflow:auto; min-height:0; }
.main-space--welcome .conversation { flex:0 0 auto; overflow:visible; margin-top:auto; }
.main-space--welcome .composer-area { margin-top:0; margin-bottom:auto; padding-top:26px; }
.main-space--welcome .welcome { width:100%; max-width:960px; padding:24px 24px 0; margin:0 auto; text-align:center; }
.welcome-introduction { display:flex; flex-direction:column; align-items:center; gap:0; }
.welcome-copy { width:100%; }
.welcome-mark { width:64px; height:64px; margin-bottom:22px; }
.welcome-eyebrow { justify-content:center; max-width:none; min-height:0; margin:0 0 14px; }
.main-space--welcome .welcome h1 { font-size:clamp(30px,3.4vw,38px); line-height:1.25; margin:0; text-wrap:balance; }
@media (max-width:650px) {
  .main-space--welcome .welcome { padding:18px 22px 0; }
  .main-space--welcome .welcome h1 { font-size:38px; }
  .welcome-eyebrow { font-size:12px; line-height:1.5; margin-bottom:14px; }
  .main-space--welcome .composer-area { padding-top:22px; }
}
@media (max-height:580px) {
  .main-space--welcome .conversation { overflow:auto; flex:1 1 auto; margin-top:0; }
  .main-space--welcome .composer-area { margin-bottom:0; }
}
</style>
