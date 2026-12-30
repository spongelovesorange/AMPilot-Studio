<script setup lang="ts">
import { ref, onBeforeUnmount } from 'vue';
import { Search, ArrowUpRight, Download } from './icons';
const props = defineProps<{ threadId: string; zh?: boolean }>();
const t = (cn: string, en: string) => props.zh ? cn : en;
const emit = defineEmits<{ imported: [id: string] }>();
const query = ref('His6 SUMO'), provider = ref('catalog'), rows = ref<Record<string, any>[]>([]);
const busy = ref(false), importing = ref(''), error = ref(''), searched = ref(false);
let controller: AbortController | undefined;
async function search() {
  controller?.abort(); const active = controller = new AbortController(); busy.value = true; error.value = '';
  try {
    const response = await fetch(`/api/studio/sequence-references?query=${encodeURIComponent(query.value)}&provider=${provider.value}`, { signal: active.signal });
    const data = await response.json(); if (!response.ok) throw new Error(data.detail || t('参考序列搜索目前不可用。', 'Reference search is unavailable.'));
    if (controller !== active) return;
    rows.value = data.records; searched.value = true;
  } catch (e: any) { if (e.name !== 'AbortError' && controller === active) error.value = e.message; }
  finally { if (controller === active) busy.value = false; }
}
async function load(row: Record<string, any>) {
  if (importing.value) return;
  importing.value = row.id; error.value = '';
  try {
    const response = await fetch(`/api/studio/threads/${props.threadId}/sequence-references`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-AMPilot-Client': 'studio' }, body: JSON.stringify({ reference_id: row.id }) });
    const data = await response.json(); if (!response.ok) throw new Error(data.detail || t('这份参考文件未能加载。', 'This reference could not be loaded.'));
    emit('imported', data.attachment_id);
  } catch (e: any) { error.value = e.message; }
  finally { importing.value = ''; }
}
onBeforeUnmount(() => controller?.abort());
</script>
<template>
  <section class="reference-search">
    <h3>{{ t('查找参考序列', 'Find a reference') }}</h3><p class="subtle">{{ t('Pilot 可以帮你带上这个文件。在选定设计前先查看一条原始序列。', 'Pilot can bring the file along. Explore an original sequence before choosing your design.') }}</p>
    <form @submit.prevent="search"><label class="field-label">{{ t('载体名称或编号', 'Vector name or accession') }}<input v-model="query" maxlength="180" placeholder="1S, His6 SUMO, pUC19…"></label>
      <label class="field-label">{{ t('搜索位置', 'Search in') }}<select v-model="provider"><option value="catalog">{{ t('作者参考目录', 'Author reference catalog') }}</option><option value="ncbi">{{ t('NCBI Nucleotide · 在线', 'NCBI Nucleotide · online') }}</option></select></label>
      <button class="quiet full-width" :disabled="busy"><Search :size="15" />{{ busy ? t('正在查找参考序列…', 'Looking for references…') : t('查找序列', 'Find sequences') }}</button>
    </form>
    <p v-if="error" role="alert" class="account-error">{{ error }}</p>
    <p v-if="searched && !rows.length && !busy" class="subtle">{{ t('没有匹配这些关键词的结果。试试更短的载体名称，或使用NCBI。', 'No matches for those words. Try a shorter vector name or NCBI.') }}</p>
    <article v-for="row in rows" :key="row.id" class="sequence-library-entry"><h4>{{ row.name }}</h4><p>{{ row.description }}</p><small>{{ row.length_bp?.toLocaleString() }} bp · {{ row.available_offline ? t('可离线获取', 'Available offline') : t('按需获取', 'Retrieved on request') }}</small><p class="subtle">{{ row.status }}</p>
      <a :href="row.source_url" target="_blank" rel="noopener noreferrer" class="text-button">{{ t('原始来源', 'Original source') }}<ArrowUpRight :size="13" /></a>
      <button class="quiet full-width" :disabled="!!importing" @click="load(row)"><Download :size="15" />{{ importing === row.id ? t('正在检查原始文件…', 'Checking the original file…') : t('加载参考序列并打开图谱', 'Load reference & open map') }}</button>
    </article>
  </section>
</template>
<style scoped>
.reference-search{margin:20px 0;padding:16px;border:1px solid var(--line,var(--accent-line));border-radius:16px;background:var(--surface)}
h3,h4{margin:0 0 8px}.field-label{display:grid;gap:5px;margin:10px 0}.field-label input,.field-label select{width:100%;min-width:0;padding:9px;border-radius:9px}.sequence-library-entry p{overflow-wrap:anywhere}.text-button{margin:10px 0}
</style>
