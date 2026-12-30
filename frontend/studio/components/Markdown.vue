<script setup lang="ts">
import { accountStorage } from '../lib/account-storage';
const localStorage = accountStorage();
import BrandMark from './BrandMark.vue';
import { pinDocumentSequenceLinks, stripBogusSequenceScheme, unescapeReferenceLinks, linkBareReferences } from '../lib/sequence-links';
import type { SequenceVersionLinks } from '../lib/sequence-links';
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { parseResearchMarkdown } from '../lib/markdown-parser';
import MarkdownBody from './MarkdownBody.vue';
import { markCandidateLinks } from '../lib/candidate-links';
import DOMPurify from 'dompurify';
import { BookOpen, List, X, ArrowUpRight } from './icons';
import '../styles/reader.css';
import { sourceTitle } from '../lib/display-text';
import { documentIdFromExport, documentIdFromLink, sourceIdFromLink } from '../lib/document-links';
const props = defineProps<{ text: string; threadId?: string; readable?: boolean; compact?: boolean; streaming?: boolean; embedSequences?: boolean; sequenceVersions?: SequenceVersionLinks }>();
const emit = defineEmits<{ source: [id: string]; document: [id: string]; discuss: [text: string]; perspective: [quote: string] }>();
const zh = computed(() => {
  const han = (props.text.match(/[\u3400-\u9fff]/gu) || []).length;
  const words = (props.text.match(/[A-Za-z]+/g) || []).length;
  return han > 0 && han >= words;
});
const t = (chinese: string, english: string) => zh.value ? chinese : english;
const readingTime = computed(() => t(`约 ${structure.value.minutes} 分钟阅读`, `About ${structure.value.minutes} min read`));
const readerId = useId();
const readingDialog = ref<HTMLDialogElement>();
const fullBody = ref<any>();
const focusBody = ref<any>();
const sectionBody = ref<HTMLElement>();
// fullBody/focusBody render through a component; unwrap it to the real element.
const element = (value: any): HTMLElement | undefined => (value?.$el ?? value) || undefined;
const headingsIn = (root?: HTMLElement | null) => root?.querySelectorAll<HTMLElement>('h1, h2, h3, h4');
const focused = ref(false), focusSection = ref(-1);
let focusReturn: HTMLElement | null = null;
const sectionsMode = ref(!props.streaming && localStorage.getItem('ampilot.readBySection') !== 'false');
// Keep a response open after watching it arrive; folding is an explicit reading action.
watch(() => props.streaming, value => { if (value) sectionsMode.value = false; });
const selectedPassage = ref('');
function captureSelection() {
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed || props.streaming) { selectedPassage.value = ''; return; }
  const range = selection.getRangeAt(0);
  const root = [element(fullBody.value), sectionBody.value, element(focusBody.value)].find(el => el?.contains(range.commonAncestorContainer));
  selectedPassage.value = root ? selection.toString().trim().slice(0, 3000) : '';
}
onMounted(() => document.addEventListener('selectionchange', captureSelection));
onBeforeUnmount(() => document.removeEventListener('selectionchange', captureSelection));
function resizeSequenceFrame(event: MessageEvent) {
  if (!props.embedSequences || event.data?.type !== 'ampilot.sequence-height' || !Number.isFinite(event.data.height)) return;
  for (const root of [element(fullBody.value), sectionBody.value, element(focusBody.value)]) {
    for (const frame of root?.querySelectorAll<HTMLIFrameElement>('iframe.report-sequence-frame') || []) {
      // Sandboxed frames have an opaque origin. Match the actual owned window,
      // never a supplied URL or arbitrary message from another tab/frame.
      if (frame.contentWindow === event.source) frame.style.height = `${Math.max(240, Math.min(6000, event.data.height))}px`;
    }
  }
}
async function fillSequenceFrames() {
  if (!props.embedSequences || props.streaming) return;
  await nextTick();
  if (props.streaming) return;
  for (const root of [element(fullBody.value), sectionBody.value, element(focusBody.value)]) {
    for (const frame of root?.querySelectorAll<HTMLIFrameElement>('iframe.report-sequence-frame[data-embed-src]') || []) {
      const url = frame.dataset.embedSrc!;
      delete frame.dataset.embedSrc;
      fetch(url, { headers: { 'x-ampilot-client': 'studio' } })
        .then(response => {
          if (response.status === 204) return null; // Construct concept: its link opens the saved choices, not a DNA map.
          return response.ok ? response.text() : Promise.reject(new Error(String(response.status)));
        })
        .then(markup => { if (markup === null) frame.remove(); else frame.srcdoc = markup; })
        .catch(() => {
          // Say the map could not be loaded rather than leaving the blank box this
          // whole change exists to remove.
          const note = document.createElement('p');
          note.className = 'sequence-frame-failed';
          note.textContent = zh.value
            ? '这张序列图没能载入。上面的链接仍然可以打开它。'
            : 'This sequence map could not be loaded. The link above still opens it.';
          frame.replaceWith(note);
        });
    }
  }
}
onMounted(fillSequenceFrames);
onMounted(() => window.addEventListener('message', resizeSequenceFrame));
onBeforeUnmount(() => window.removeEventListener('message', resizeSequenceFrame));
function usePassage(asInput = false) {
  const quote = selectedPassage.value; if (!quote) return;
  closeFocus();
  if (asInput) emit('perspective', quote);
  else emit('discuss', t(`我们来检查回复中的这段内容：\n> ${quote.replaceAll('\n', '\n> ')}\n\n请说明支持证据、假设，以及什么新证据会改变这个判断。`, `Let's examine this passage from your response:\n> ${quote.replaceAll('\n', '\n> ')}\n\nExplain the supporting evidence, the assumptions and what might change this judgment. `));
}
const readerFont = ref(Math.min(22, Math.max(14, Number(localStorage.getItem('ampilot.readerFont')) || 17)));
function resizeReading(delta: number) {
  readerFont.value = Math.min(22, Math.max(14, readerFont.value + delta));
  localStorage.setItem('ampilot.readerFont', String(readerFont.value));
}
const html = computed(() => {
  const figures: string[] = [];
  const written = linkBareReferences(unescapeReferenceLinks(props.text || ''), zh.value);
  const readingText = props.sequenceVersions ? pinDocumentSequenceLinks(written, props.threadId, props.sequenceVersions) : written;
  const input = readingText.replace(/!\[[^\]]*\]\(figure:(research_[a-f0-9]{20})\)/g, (_, id) => {
    if (!props.threadId || !/^thread_[a-f0-9]{20}$/.test(props.threadId)) return '[Open this document in its research to view the figure]';
    figures.push(id); return `AMPILOTFIGURETOKEN${figures.length - 1}END`;
  }).replace(/\]\(source:(s_[a-f0-9]{12})\)/g, (_m, id) => props.threadId ? `](#source/${props.threadId}/${id})` : `](#source:${id})`).replace(/\]\(document:(artifact_[a-f0-9]{20})\)/g, (_m, id) => props.threadId ? `](#document/${props.threadId}/${id})` : `](#document:${id})`);
  let safe = DOMPurify.sanitize(parseResearchMarkdown(markCandidateLinks(stripBogusSequenceScheme(input))), { USE_PROFILES: { html: true }, FORBID_TAGS: ['img', 'style', 'input', 'form', 'iframe', 'video', 'audio', 'source', 'object', 'embed', 'link', 'meta', 'base'], FORBID_ATTR: ['style'] });
  figures.forEach((id, index) => { safe = safe.replaceAll(`AMPILOTFIGURETOKEN${index}END`, `<img class="research-figure" alt="Research figure from saved analysis" src="/api/studio/threads/${props.threadId}/research/${id}/figure">`); });
  const doc = new DOMParser().parseFromString(safe, 'text/html');
  for (const anchor of Array.from(doc.body.querySelectorAll<HTMLAnchorElement>('a[href]'))) {
    const id = documentIdFromExport(anchor.getAttribute('href') || '', props.threadId, window.location.origin);
    if (!id) continue;
    const workspaceLink = doc.createElement('a');
    workspaceLink.href = `#document:${id}`;
    workspaceLink.className = 'document-workspace-link';
    workspaceLink.textContent = 'Open in workspace';
    workspaceLink.setAttribute('aria-label', `Open in workspace editor: ${anchor.textContent || 'Research document'}`);
    anchor.after(workspaceLink);
  }
  // Streaming replaces the markdown DOM repeatedly. Keep the link available,
  // then mount its interactive map once the response has finished rendering.
  if (props.embedSequences && !props.streaming && props.threadId && /^thread_[a-f0-9]{20}$/.test(props.threadId)) {
    const seen = new Set<string>();
    const pattern = new RegExp(`^/#sequence/${props.threadId}/((?:research|file)_[a-f0-9]{20})(?:\\?version=([1-9][0-9]*))?$`);
    for (const a of Array.from(doc.body.querySelectorAll<HTMLAnchorElement>('a[href]'))) {
      const match = (a.getAttribute('href') || '').match(pattern);
      if (!match || seen.has(match[0])) continue;
      seen.add(match[0]);
      const frame = doc.createElement('iframe');
      frame.title = `Interactive sequence map: ${a.textContent || 'reference'}`;
      frame.setAttribute('sandbox', 'allow-scripts');
      frame.className = 'report-sequence-frame';
      // Marked here, filled once it is in the live DOM. This document is serialized
      // to a string before it is rendered, so anything set on this node afterwards
      // is set on a copy nobody sees.
      //
      // Filled rather than navigated to: the embed's response carries a CSP
      // `sandbox` directive, and a browser enforces that on a subframe by blocking
      // the navigation outright -- so every map inside a report rendered as an empty
      // white box while the identical URL opened perfectly on its own. srcdoc has no
      // navigation to block. The document carries the same default-src and script
      // hash in a meta CSP, and the sandbox attribute above still gives it an opaque
      // origin, so nothing is given up by not navigating.
      frame.dataset.embedSrc = `/api/studio/threads/${props.threadId}/sequence-embeds/${match[1]}` + (match[2] ? `?version=${match[2]}` : '');
      (a.closest('p') || a).after(frame);
    }
  }
  // Earlier answers used standalone bold labels instead of Markdown headings.
  // Give those existing sections navigation without changing their wording.
  if (props.readable) {
    const citations = new Map<string, number>();
    for (const anchor of Array.from(doc.body.querySelectorAll<HTMLAnchorElement>('a[href^="#source:"], a[href^="#source/"]'))) {
      const href = anchor.getAttribute('href')!;
      if (!citations.has(href)) citations.set(href, citations.size + 1);
      const label = sourceTitle(anchor.textContent || 'Source');
      const parent = anchor.parentElement;
      const standalone = parent && ['P', 'LI'].includes(parent.tagName) && sourceTitle(parent.textContent) === label;
      anchor.textContent = label;
      // A citation inside a sentence is a marker, not a phrase. It was only turned into one
      // when the title ran past forty characters, so a short title sat in the prose as a
      // tinted block of text and a long one as a number -- the same thing, two ways, in the
      // same paragraph. A line that IS the source keeps its title; everything else numbers.
      if (!standalone) {
        const number = citations.get(href);
        anchor.textContent = String(number);
        anchor.setAttribute('data-source', label);
        anchor.setAttribute('aria-label', `Source ${number}: ${label}`);
        anchor.classList.add('source-citation');
      }
    }
    for (const table of Array.from(doc.body.querySelectorAll('table'))) {
      const headers = Array.from(table.querySelectorAll('thead th')).map(th => th.textContent || '');
      const cells = Array.from(table.querySelectorAll('tbody td'));
      if (headers.length >= 3 && cells.some(cell => (cell.textContent || '').length > 180)) {
        table.classList.add('reading-comparison');
        for (const row of Array.from(table.querySelectorAll('tbody tr'))) {
          Array.from(row.children).forEach((cell, index) => cell.setAttribute('data-label', headers[index] || ''));
        }
      }
      const wrapper = doc.createElement('div'); wrapper.className = 'reading-table';
      wrapper.tabIndex = 0; wrapper.setAttribute('role', 'region');
      wrapper.setAttribute('aria-label', `Scrollable table: ${headers.join(', ').slice(0, 120) || 'Research comparison'}`);
      table.before(wrapper); wrapper.append(table);
    }
    if (safe.length > 1600 && doc.body.querySelectorAll(':scope > h1, :scope > h2, :scope > h3').length < 2) {
      const labels = Array.from(doc.body.querySelectorAll(':scope > p')).filter(p => p.children.length === 1 && p.firstElementChild?.tagName === 'STRONG' && p.textContent?.trim() === p.firstElementChild.textContent?.trim() && p.textContent!.length > 8 && p.textContent!.length < 100);
      if (labels.length > 1) for (const label of labels) {
        const heading = doc.createElement('h3'); heading.textContent = label.textContent; label.replaceWith(heading);
      }
    }
  }
  if (props.streaming && doc.body.textContent?.trim()) {
    const cursor = doc.createElement('span'); cursor.className = 'response-cursor'; cursor.setAttribute('aria-hidden', 'true');
    let tail = doc.body.lastElementChild;
    while (tail && ['UL', 'OL', 'BLOCKQUOTE'].includes(tail.tagName)) tail = tail.lastElementChild;
    if (tail && /^(P|LI|H[1-6])$/.test(tail.tagName)) tail.append(cursor); else doc.body.append(cursor);
  }
  return doc.body.innerHTML;
});
// Re-fill whenever the rendered markup or the view changes; each pass only
// touches frames still carrying data-embed-src, so nothing is fetched twice.
watch([html, sectionsMode, focused], fillSequenceFrames);
// Split the already-sanitized document, rather than reparsing Markdown fragments:
// cross-section reference links, figures, tables and code blocks stay intact.
const structure = computed(() => {
  const doc = new DOMParser().parseFromString(html.value, 'text/html');
  const nodes = Array.from(doc.body.children);
  const headings = nodes.filter(node => /^H[1-4]$/.test(node.tagName));
  const depth = [1, 2, 3, 4].find(n => headings.filter(h => h.tagName === `H${n}`).length > 1);
  const sections: { title: string; content: string; headingIndex: number; hasVisual: boolean }[] = [];
  let intro = '';
  for (const node of nodes) {
    if (node.tagName === `H${depth}`) {
      sections.push({ title: node.textContent || 'Section', content: '', headingIndex: headings.indexOf(node), hasVisual: false });
    } else if (sections.length) {
      const section = sections[sections.length - 1];
      section.content += node.outerHTML;
      section.hasVisual ||= node.matches('figure, img, svg, iframe.report-sequence-frame') || !!node.querySelector('figure, img, svg, iframe.report-sequence-frame');
    }
    else intro += node.outerHTML;
  }
  const plain = doc.body.textContent || '';
  const cjk = (plain.match(/[\u3400-\u9fff]/g) || []).length;
  const words = (plain.replace(/[\u3400-\u9fff]/g, '').match(/\S+/g) || []).length;
  // Collapse whole sanitized blocks, never cut a table, citation, or sentence.
  const previewNodes: Element[] = []; let previewLength = 0;
  for (const node of nodes) {
    if (previewNodes.length && previewLength >= 450) break;
    previewNodes.push(node); previewLength += node.textContent?.length || 0;
  }
  return { sections, intro, preview: previewNodes.map(n => n.outerHTML).join(''), remainder: nodes.slice(previewNodes.length).map(n => n.outerHTML).join(''), minutes: Math.max(1, Math.ceil(words / 220 + cjk / 450)), long: words + cjk / 2 >= 260 };
});
const readingTools = computed(() => props.readable && !props.streaming && structure.value.long);
function toggleSections() {
  sectionsMode.value = !sectionsMode.value;
  localStorage.setItem('ampilot.readBySection', String(sectionsMode.value));
}
async function openFocus() {
  focusReturn = document.activeElement as HTMLElement; focusSection.value = -1; focused.value = true;
  await nextTick();
  readingDialog.value?.showModal();
}
function closeFocus() { readingDialog.value?.close(); }
function focusClosed() { focused.value = false; nextTick(() => { if (focusReturn?.isConnected) focusReturn.focus({ preventScroll: true }); }); }
function focusScrolled(event: Event) {
  const top = (event.currentTarget as HTMLElement).getBoundingClientRect().top;
  const headings = headingsIn(element(focusBody.value));
  if (!headings) return; let active = -1;
  structure.value.sections.forEach((section, index) => { if (headings[section.headingIndex]?.getBoundingClientRect().top <= top + 65) active = index; });
  focusSection.value = active;
}
async function jump(index: number, inFocus = false) {
  if (!structure.value.sections[index]) return;
  let heading: HTMLElement | undefined;
  if (inFocus || !sectionsMode.value) {
    const headings = headingsIn(element(inFocus ? focusBody.value : fullBody.value));
    heading = headings?.[structure.value.sections[index].headingIndex];
  } else {
    const section = sectionBody.value?.querySelectorAll<HTMLDetailsElement>(':scope > details')[index];
    if (section) { section.open = true; heading = section.querySelector('summary') || undefined; }
  }
  await nextTick();
  heading?.scrollIntoView({ block: 'start' });
  if (heading) { heading.tabIndex = -1; heading.focus({ preventScroll: true }); }
}
function discuss(title: string) {
  closeFocus();
  emit('discuss', t(`我们来讨论回复中的“${title}”。`, `Let's discuss “${title}” from your response. `));
}
function clicked(event: MouseEvent) {
  const anchor = (event.target as Element).closest('a');
  if (!anchor) return;
  const href = anchor.getAttribute('href') || '';
  if (href.startsWith('#source')) {
    const id = sourceIdFromLink(href, props.threadId);
    if (id) { event.preventDefault(); closeFocus(); emit('source', id); }
  }
  else if (href.startsWith('#document')) {
    const id = documentIdFromLink(href, props.threadId);
    if (id) { event.preventDefault(); closeFocus(); emit('document', id); }
  }
  else if (href.startsWith('document:')) {
    event.preventDefault();
    const id = documentIdFromLink(href, props.threadId);
    if (id) { closeFocus(); emit('document', id); }
  }
  else if (/^https?:/.test(href)) { event.preventDefault(); window.open(href, '_blank', 'noopener,noreferrer'); }
}
</script>
<template>
  <div class="research-reading">
    <div v-if="readingTools" class="reading-toolbar">
      <span>{{ readingTime }}</span>
      <div>
        <button v-if="structure.sections.length > 1" :aria-pressed="sectionsMode" @click="toggleSections"><List :size="14" />{{ sectionsMode ? t('展开全文', 'Show full response') : t('分节阅读', 'Read by section') }}</button>
        <button @click="openFocus"><BookOpen :size="14" />{{ t('专注阅读', 'Focus view') }}</button>
      </div>
    </div>
    <div v-if="readingTools && sectionsMode && structure.sections.length > 1" ref="sectionBody" class="reading-sections" @click="clicked">
      <MarkdownBody v-if="structure.intro" :html="structure.intro" :thread-id="threadId" :zh="zh" class="reading-intro" />
      <p class="reading-hint">{{ t(`${structure.sections.length} 个章节 · 按需展开，完整内容均已保留。`, `${structure.sections.length} sections · Expand the parts you need. The full response is preserved.`) }}</p>
      <details v-for="(section, index) in structure.sections" :key="index" :open="index === 0 || section.hasVisual">
        <summary>{{ section.title }}</summary>
        <MarkdownBody :html="section.content" :thread-id="threadId" :zh="zh" />
        <button class="discuss-section" @click="discuss(section.title)">{{ t('讨论这一节', 'Discuss this section') }} <ArrowUpRight :size="13" /></button>
      </details>
    </div>
    <div v-else-if="readingTools && sectionsMode && compact && structure.remainder" ref="sectionBody" class="reading-sections" @click="clicked"><MarkdownBody :html="structure.preview" :thread-id="threadId" :zh="zh" /><details><summary>{{ t('继续阅读 · 完整说明', 'Continue reading · Full explanation') }}</summary><MarkdownBody :html="structure.remainder" :thread-id="threadId" :zh="zh" /></details></div>
    <MarkdownBody v-else ref="fullBody" :html="html" :thread-id="threadId" :zh="zh" @click="clicked" />
    <div v-if="selectedPassage && !focused" class="passage-actions" role="group" :aria-label="t('选中段落', 'Selected passage')"><span>{{ t('选中段落', 'Selected passage') }}</span><button class="text-button" @mousedown.prevent @click="usePassage()">{{ t('讨论这段内容', 'Discuss passage') }}</button><button class="text-button" @mousedown.prevent @click="usePassage(true)">{{ t('补充我的看法', 'Add my perspective') }}</button></div>
    <dialog v-if="focused" ref="readingDialog" class="focus-reader" :style="{ '--reader-font-size': readerFont + 'px' }" :aria-labelledby="readerId + '-title'" @close="focusClosed">
      <header><div><BrandMark style="width: 26px; height: 24px" /><strong :id="readerId + '-title'">{{ t('专注阅读', 'Focus view') }}</strong><span>{{ readingTime }}</span></div><div class="focus-controls"><button class="reader-size" :disabled="readerFont <= 14" :aria-label="t('缩小文字', 'Smaller text')" @click="resizeReading(-1)">A−</button><button class="reader-size" :disabled="readerFont >= 22" :aria-label="t('放大文字', 'Larger text')" @click="resizeReading(1)">A+</button><button autofocus class="icon-button" :aria-label="t('关闭专注阅读', 'Close focus view')" @click="closeFocus"><X :size="20" /></button></div></header>
      <label v-if="structure.sections.length > 1" class="focus-mobile-jump"><span>{{ t('本次回复', 'In this response') }}</span><select :aria-label="t('跳转章节', 'Jump to response section')" :value="focusSection" @change="jump(Number(($event.target as HTMLSelectElement).value), true)"><option :value="-1" disabled>{{ t('选择章节…', 'Choose a section…') }}</option><option v-for="(section, index) in structure.sections" :key="index" :value="index">{{ section.title }}</option></select></label>
      <div class="focus-layout">
        <nav v-if="structure.sections.length > 1" :aria-label="t('回复章节', 'Response sections')"><span>{{ t('本次回复', 'In this response') }}</span><button v-for="(section, index) in structure.sections" :key="index" :aria-current="focusSection === index ? 'location' : undefined" @click="jump(index, true)">{{ section.title }}</button></nav>
        <div class="focus-scroll" @scroll="focusScrolled"><MarkdownBody ref="focusBody" :html="html" :thread-id="threadId" :zh="zh" @click="clicked" /><div v-if="selectedPassage" class="passage-actions" role="group" :aria-label="t('选中段落', 'Selected passage')"><button class="text-button" @mousedown.prevent @click="usePassage()">{{ t('讨论这段内容', 'Discuss passage') }}</button><button class="text-button" @mousedown.prevent @click="usePassage(true)">{{ t('补充我的看法', 'Add my perspective') }}</button></div><p class="focus-end">{{ t('已读完 · 关闭此视图以继续对话。', 'End of response · Close this view to continue the conversation.') }}</p></div>
      </div>
    </dialog>
  </div>
</template>
