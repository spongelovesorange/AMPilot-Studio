<script setup lang="ts">
import { computed, ref } from 'vue';
import { Search, X, ChevronRight, ArrowUpRight } from './icons';
import { analysisKinds, analysisKindsZh, analysisLabel, findAnalyses } from '../lib/research-materials';
const props = defineProps<{ items: Record<string, any>[]; zh?: boolean }>();
const t = (cn: string, en: string) => props.zh ? cn : en;
const emit = defineEmits<{ open: [id: string]; input: [] }>();
const query = ref(''), kind = ref(''), search = ref<HTMLInputElement>();
const all = computed(() => findAnalyses(props.items as any[]));
const results = computed(() => findAnalyses(props.items as any[], query.value, kind.value));
const kinds = computed(() => [...new Set(all.value.map(item => item.kind))]);
function updatedLabel(value: string) { const date = new Date(value); return Number.isNaN(date.getTime()) ? '' : date.toLocaleString(props.zh ? 'zh-CN' : 'en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }); }
function clear() { query.value = ''; kind.value = ''; search.value?.focus(); }
</script>
<template>
  <section class="analysis-library" :aria-label="t('已保存的分析', 'Saved analyses')">
    <div class="analysis-library-heading"><div><h2>{{ t('已保存的分析', 'Saved analyses') }}</h2><p>{{ t('找到一项结果，从你上次停下的地方继续。', 'Find a result and pick up where you left off.') }}</p></div><button class="text-button" @click="emit('input')">{{ t('你的实验室条件', 'Your lab context') }}<ArrowUpRight :size="14" /></button></div>
    <div v-if="all.length" class="analysis-library-controls">
      <label class="analysis-search"><Search :size="16" /><input ref="search" v-model="query" type="search" :placeholder="t('查找分析或候选…', 'Find an analysis or candidate…')" :aria-label="t('搜索已保存的分析', 'Search saved analyses')"><button v-if="query" class="icon-button" :aria-label="t('清除分析搜索', 'Clear analysis search')" @click="query = ''; search?.focus()"><X :size="14" /></button></label>
      <label class="analysis-kind"><span>{{ t('类型', 'Type') }}</span><select v-model="kind" :aria-label="t('分析类型', 'Analysis type')"><option value="">{{ t('所有类型', 'All types') }}</option><option v-for="value in kinds" :key="value" :value="value">{{ (zh ? analysisKindsZh : analysisKinds)[value] || analysisLabel(value, zh) }}</option></select></label>
    </div>
    <p v-if="all.length" class="analysis-count" role="status">{{ results.length }} {{ t('/', 'of') }} {{ all.length }} {{ t('项分析', all.length === 1 ? 'analysis' : 'analyses') }}<span>{{ t('最近更新优先', 'Recently updated first') }}</span></p>
    <div class="document-list analysis-library-list"><button v-for="item in results" :key="item.id" @click="emit('open', item.id)"><span><small class="analysis-type"><span>{{ analysisLabel(item.kind, zh) }} · v{{ item.version }}</span><time v-if="updatedLabel(item.updated)" :datetime="item.updated" :title="t('更新于 ', 'Updated ') + new Date(item.updated).toLocaleString(zh ? 'zh-CN' : 'en-US')">{{ updatedLabel(item.updated) }}</time></small><strong :title="item.title">{{ item.title }}</strong><small class="analysis-description" :title="item.summary" :class="{ 'analysis-review-needed': item.decision_review?.status === 'needs_review' }">{{ item.decision_review?.status === 'needs_review' ? t('你的选择已变更 · 需要复核', 'Your choice changed · Review needed') : item.summary }}</small></span><ChevronRight :size="16" /></button></div>
    <div v-if="all.length && !results.length" class="analysis-no-match"><p>{{ t('没有分析符合这些筛选条件。', 'No analyses match these filters.') }}</p><button class="text-button" @click="clear">{{ t('清除筛选', 'Clear filters') }}</button></div>
    <p v-else-if="!all.length" class="analysis-no-match">{{ t('当你与AMPilot一起保存研究后，评估与审查会显示在这里。你可以先在下方分享你的实验室条件。', 'Evaluations and reviews will appear here when you save research together. You can start by sharing your lab context below.') }}</p>
  </section>
</template>
