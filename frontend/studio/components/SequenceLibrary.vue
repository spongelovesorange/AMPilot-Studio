<script setup lang="ts">
import { computed } from 'vue';
import { ArrowUpRight, Plus } from './icons';
import { sequenceEntries } from '../lib/research-orientation';
import ReferenceSearch from './ReferenceSearch.vue';
const props = defineProps<{ threadId: string; items: Record<string, any>[]; files: Record<string, any>[]; uploading: boolean; zh?: boolean }>();
const t = (cn: string, en: string) => props.zh ? cn : en;
const emit = defineEmits<{ open: [id: string]; upload: []; imported: [id: string]; discuss: [text: string] }>();
const entries = computed(() => sequenceEntries(props.items, props.files, props.zh));
</script>
<template>
  <div class="inspector-scroll sequence-library">
    <div class="panel-intro"><span class="eyebrow">{{ t('你的序列工作区', 'Your sequence workspace') }}</span><h2>{{ t('序列与图谱', 'Sequences & maps') }}</h2><p>{{ t('查看已提供的DNA、来源注释与构建体概念。', 'Inspect supplied DNA, source annotations and construct concepts.') }}</p></div>
    <button class="quiet full-width" :disabled="uploading" @click="emit('upload')"><Plus :size="15" />{{ t('添加GenBank文件', 'Add a GenBank file') }}</button>
    <ReferenceSearch :thread-id="threadId" :zh="zh" @imported="emit('imported', $event)" />
    <article v-for="entry in entries" :key="entry.id" class="sequence-library-entry"><span class="eyebrow">{{ entry.label }}<template v-if="entry.version"> · v{{ entry.version }}</template></span><h3>{{ entry.title }}</h3><p v-if="entry.needsReview" class="subtle">{{ t('一项研究者选择已发生变化。这个构建体需要复核。', 'A researcher choice changed. This construct needs review.') }}</p><p v-if="entry.kind === 'concept'" class="subtle">{{ t('仅有结构设计。需要实际的DNA才能绘制序列图。', 'Architecture only. Actual DNA is needed to draw a sequence map.') }}</p><p v-else-if="entry.kind === 'file'" class="subtle">{{ t('原始上传的记录。打开它并不会将其关联到某个候选。', 'Original uploaded record. Opening it does not link it to a candidate.') }}</p><button class="text-button" @click="emit('open', entry.id)">{{ entry.action }}<ArrowUpRight :size="14" /></button></article>
    <div v-if="!entries.length" class="sequence-library-empty"><h3>{{ t('还没有序列图', 'No sequence maps yet') }}</h3><p>{{ t('一条肽序列不足以定义质粒，所以这里先要一份 DNA 记录。多数抗菌肽项目走化学合成，根本不需要质粒；如果你要走重组表达，下面这些骨架已经内置，一键就能打开图谱。', 'A peptide sequence alone does not define a plasmid, so this view needs a DNA record first. Most antimicrobial peptide projects use chemical synthesis and need no plasmid at all. If you are going recombinant, the backbones below ship with the server and open in one click.') }}</p>
      <div class="sequence-library-routes">
        <button class="quiet" @click="emit('discuss', t('我这个项目到底该走化学合成还是重组表达？请结合已保存的候选、我的预算和实验室条件比较两条路线，给出推荐和主要取舍。缺关键信息就直接问我，不要替我定。', 'For this project, should I use chemical synthesis or recombinant expression? Compare both against the saved candidates, my budget and my lab, then recommend one with its main trade-off. Ask me for the missing facts rather than deciding for me.'))">{{ t('先帮我决定：合成还是表达', 'Help me choose: synthesis or expression') }}<ArrowUpRight :size="13" /></button>
        <button class="quiet" @click="emit('discuss', t('我要走重组表达。请从已内置的骨架里选一个合适的（大肠杆菌 His6-SUMO 用 1S、His6-MBP 用 14C，酿酒酵母用 12-URA-B），导入它，然后把选中候选插入后的质粒图给我。', 'I am going recombinant. Pick a suitable bundled backbone (1S for His6-SUMO in E. coli, 14C for His6-MBP, 12-URA-B for S. cerevisiae), import it, and show me the plasmid map with the selected candidate inserted.'))">{{ t('我要走重组表达，帮我选骨架', 'Recombinant route: pick a backbone for me') }}<ArrowUpRight :size="13" /></button>
      </div>
      <p class="subtle">{{ t('已内置且无需联网：1S（大肠杆菌 His6-SUMO）、14C（大肠杆菌 His6-MBP）、12-URA-B（酿酒酵母）。目录里另有 150 多条公开记录，按需下载。', 'Bundled and needing no network: 1S (E. coli His6-SUMO), 14C (E. coli His6-MBP), 12-URA-B (S. cerevisiae). The catalog holds 150+ more public records, fetched on request.') }}</p></div>
  </div>
</template>

<style scoped>
.sequence-library-routes { display: grid; gap: 8px; margin: 14px 0 10px; }
.sequence-library-routes .quiet { display: flex; align-items: center; justify-content: space-between; gap: 10px; text-align: left; }
</style>
