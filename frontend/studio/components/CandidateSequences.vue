<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import BrandMark from './BrandMark.vue';
const props = defineProps<{ threadId: string; attachmentId: string; candidateId?: string; zh?: boolean }>();
const t = (cn: string, en: string) => props.zh ? cn : en;
const packet = ref<any>(null), error = ref(''), copied = ref(''), busy = ref(false);
let controller: AbortController | undefined;
async function load() {
  controller?.abort(); const current = new AbortController(); controller = current;
  packet.value = null; error.value = ''; copied.value = ''; busy.value = true;
  const timer = setTimeout(() => current.abort(), 20000);
  try {
    const response = await fetch(`/api/studio/threads/${props.threadId}/files/${props.attachmentId}/peptides`, { signal: current.signal });
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail || t('无法读取已保存的序列。', 'Could not read the saved sequences.'));
    if (controller === current) packet.value = body;
  } catch (e: any) { if (controller === current) error.value = current.signal.aborted ? t('打开序列超时，请重试。', 'Opening sequences timed out. Please retry.') : e.message; }
  finally { clearTimeout(timer); if (controller === current) busy.value = false; }
}
watch([() => props.threadId, () => props.attachmentId], load, { immediate: true });
watch(() => props.candidateId, () => { copied.value = ''; });
onBeforeUnmount(() => { controller?.abort(); controller = undefined; });
const rows = computed(() => (packet.value?.rows || []).filter((r: any) => !props.candidateId || r.candidate_id === props.candidateId));
async function copy(row: any) {
  try { await navigator.clipboard.writeText(row.sequence); copied.value = row.candidate_id; }
  catch { copied.value = 'failed'; }
}
function fasta() {
  const text = rows.value.map((r: any) => `>${r.candidate_id}\n${r.sequence}\n`).join('');
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
  const a = document.createElement('a'); a.href = url; a.download = 'verified-candidates.fasta'; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
</script>
<template>
  <section class="candidate-sequences" :aria-label="t('已保存的肽序列', 'Saved peptide sequences')">
    <header><BrandMark /><div><h3>{{ t('已保存的肽序列', 'Saved peptide sequences') }}</h3><p>{{ t('直接读取自已保存的候选文件。完整序列不会进入外部模型的上下文。', 'Read directly from the saved candidate file. Complete sequences stay outside the external model context.') }}</p></div></header>
    <p v-if="busy" role="status">{{ t('正在校验已保存的文件…', 'Verifying the saved file…') }}</p>
    <div v-else-if="error"><p role="alert">{{ error }}</p><button class="quiet" @click="load">{{ t('重试加载序列', 'Retry sequence loading') }}</button></div>
    <template v-else-if="packet">
      <p class="subtle">{{ t(`文件校验和已验证 · ${packet.rows.length} 条记录 · 生物活性仍未经验证。`, `File checksum verified · ${packet.rows.length} records · Biological activity remains unverified.`) }}</p>
      <p v-if="packet.provenance" class="analysis-note">{{ t(`建议的序列顺序对照 · 母本 ${packet.provenance.parent_candidate_id} · 种子 ${packet.provenance.seed} · 组成匹配。未被确立为无活性对照或实验背景。`, `Proposed sequence-order control · Parent ${packet.provenance.parent_candidate_id} · Seed ${packet.provenance.seed} · Composition matched. Not established as inactive or an assay background.`) }}</p>
      <div v-for="row in rows" :key="row.candidate_id" class="peptide-row">
        <strong>{{ row.candidate_id }} <small>{{ row.length }} aa</small></strong>
        <code :aria-label="t('序列 ', 'Sequence ') + row.candidate_id">{{ row.sequence }}</code>
        <button class="text-button" :aria-label="t('复制序列 ', 'Copy sequence ') + row.candidate_id" @click="copy(row)">{{ copied === row.candidate_id ? t('已复制', 'Copied') : t('复制序列', 'Copy sequence') }}</button>
        <details><summary>{{ t('序列校验和', 'Sequence checksum') }}</summary><code>{{ row.sequence_sha256 }}</code></details>
      </div>
      <p v-if="!rows.length" role="alert">{{ t('在已保存的候选文件里没有找到这个候选。', 'This candidate was not found in the saved candidate file.') }}</p>
      <p v-if="copied === 'failed'" role="alert">{{ t('剪贴板不可用。请手动选中序列文本，或下载文件。', 'Clipboard unavailable. Select the sequence text or download the file.') }}</p>
      <div class="peptide-downloads"><a class="text-button" :href="packet.download_url" download>{{ t('下载原始CSV / 文件', 'Download original CSV / file') }}</a><button v-if="rows.length" class="text-button" @click="fasta">{{ t('下载已显示的FASTA', 'Download displayed FASTA') }}</button></div>
    </template>
  </section>
</template>
<style scoped>
.candidate-sequences { border: 1px solid var(--line, var(--accent-line)); border-radius: 16px; padding: 16px; margin: 18px 0; min-width: 0; }
header { display: flex; align-items: center; gap: 12px; } header :deep(svg), header :deep(img) { width: 32px; height: 32px; } h3 { margin: 0; } header p { font-size: 13px; margin: 5px 0; }
.peptide-row { border-top: 1px solid var(--line, var(--accent-line)); padding: 12px 0; } .peptide-row > strong, .peptide-row > code { display: block; margin-bottom: 6px; } small { font-weight: normal; }
code { overflow-wrap: anywhere; word-break: break-all; user-select: text; font-size: 13px; } details { font-size: 12px; margin-top: 6px; } .peptide-downloads { display: flex; gap: 12px; flex-wrap: wrap; }
</style>
