<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { Search, FileText, ArrowUpRight, LoaderCircle, X } from './icons';
import PublicExamples from './PublicExamples.vue';
import { createOperationScope } from '../lib/workspace-interaction';
const props = defineProps<{ projectId: string; projectTitle: string; zh?: boolean }>();
const t = (cn: string, en: string) => props.zh ? cn : en;
const emit = defineEmits<{ open: [id: string]; sharedOpen: [] }>();
const searchId = useId();
const query = ref(''), rows = ref<Record<string, any>[]>([]), loading = ref(true), error = ref(''), active = ref(0), input = ref<HTMLInputElement>();
let controller: AbortController | undefined, timer: ReturnType<typeof setTimeout> | undefined;
const scope = createOperationScope();
async function search() {
  clearTimeout(timer); controller?.abort(); controller = new AbortController();
  const current = scope.begin(); loading.value = true; error.value = ''; active.value = 0;
  try {
    const params = new URLSearchParams({ q: query.value.trim(), project_id: props.projectId });
    const response = await fetch('/api/studio/threads?' + params, { signal: controller.signal });
    if (!response.ok) throw new Error(t('研究搜索未能加载，请重试。', 'Research search could not load. Please try again.'));
    const result = await response.json(); if (current()) rows.value = result;
  } catch (e: any) { if (current() && e.name !== 'AbortError') error.value = e.message; }
  finally { if (current()) loading.value = false; }
}
function schedule() { scope.invalidate(); controller?.abort(); clearTimeout(timer); loading.value = true; timer = setTimeout(search, 180); }
function key(event: KeyboardEvent) {
  if (event.isComposing || loading.value || error.value) return;
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault(); if (!rows.value.length) return;
    active.value = (active.value + (event.key === 'ArrowDown' ? 1 : -1) + rows.value.length) % rows.value.length;
    nextTick(() => document.getElementById(searchId + '-result-' + active.value)?.scrollIntoView({ block: 'nearest' }));
  } else if (event.key === 'Enter' && rows.value[active.value]) { event.preventDefault(); emit('open', rows.value[active.value].id); }
}
function date(value: string) { const date = new Date(value); return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString(props.zh ? 'zh-CN' : 'en-US', { month: 'short', day: 'numeric' }); }
watch([query, () => props.projectId], schedule);
onMounted(() => { search(); nextTick(() => input.value?.focus()); });
onBeforeUnmount(() => { scope.invalidate(); controller?.abort(); clearTimeout(timer); });
</script>
<template>
  <div class="research-search">
    <span class="eyebrow">{{ projectTitle }}</span><h2>{{ t('查找你的研究', 'Find your research') }}</h2>
    <div class="research-search-field"><Search :size="19" /><input ref="input" v-model="query" class="research-search-input" role="combobox" :aria-label="t('搜索研究', 'Search research')" aria-autocomplete="list" :aria-expanded="!loading && !error && !!rows.length" :aria-controls="searchId + '-results'" :aria-activedescendant="!loading && !error && rows[active] ? searchId + '-result-' + active : undefined" :placeholder="t('搜索标题与对话…', 'Search titles and conversations…')" @keydown="key" autocomplete="off" spellcheck="false"><button v-if="query" class="icon-button small" :aria-label="t('清除研究搜索', 'Clear research search')" @click="query = ''; input?.focus()"><X :size="15" /></button></div>
    <PublicExamples :query="query" :zh="zh" @navigate="emit('sharedOpen')" /><div class="research-search-label" role="status"><span>{{ loading ? t('正在搜索你的研究…', 'Searching your research…') : error ? t('搜索不可用', 'Search unavailable') : query.trim() ? t(`${rows.length} 个匹配的对话`, rows.length + ' matching ' + (rows.length === 1 ? 'conversation' : 'conversations')) : t('你的最近对话', 'Your recent conversations') }}</span><LoaderCircle v-if="loading" :size="14" class="spin" /></div>
    <div v-if="error" class="research-search-empty"><p>{{ error }}</p><button class="text-button" @click="search">{{ t('重试', 'Try again') }}</button></div>
    <div v-else-if="!loading && !rows.length" class="research-search-empty"><Search :size="24" /><strong>{{ query.trim() ? t('没有匹配的私人对话', 'No matching private conversations') : t('还没有私人对话', 'No private conversations yet') }}</strong><p>{{ query.trim() ? t('试试不同的标题、短语或研究主题。', 'Try a different title, phrase, or research topic.') : t('你开始的研究将保存在这里。', 'Research you start will appear here.') }}</p><button v-if="query.trim()" class="text-button" @click="query = ''; input?.focus()">{{ t('显示最近的研究', 'Show recent research') }}</button></div>
    <div :id="searchId + '-results'" class="research-search-results" role="listbox" :aria-label="t('研究搜索结果', 'Research search results')" :aria-busy="loading"><button v-for="(row, index) in rows" :id="searchId + '-result-' + index" :key="row.id" role="option" :aria-selected="index === active" :disabled="loading || !!error" tabindex="-1" @pointermove="active = index" @click="emit('open', row.id)"><FileText :size="17" /><span><strong>{{ row.title }}</strong><small>{{ ['queued', 'running'].includes(row.status) ? t('进行中', 'Working') : t('研究对话', 'Research conversation') }}<span v-if="date(row.updated)"> · {{ date(row.updated) }}</span></small></span><ArrowUpRight :size="14" /></button></div>
    <div class="research-search-footer"><span><kbd>↑</kbd><kbd>↓</kbd> {{ t('导航', 'navigate') }} <kbd>↵</kbd> {{ t('打开', 'open') }}</span><span><kbd>esc</kbd> {{ t('关闭', 'close') }}</span></div>
  </div>
</template>
