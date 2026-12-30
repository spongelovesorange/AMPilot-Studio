<script setup lang="ts">
/**
 * Sanitized research prose with live candidate tables rendered in place.
 *
 * Markdown reaches the workspace as an HTML string, so a Vue component cannot be
 * mounted inside it. The sanitizer leaves a marker paragraph where a `candidates:`
 * link was, and this splits on those markers so the real table appears where the
 * assistant referred to it rather than appended below the paragraph discussing it.
 *
 * Responses without a table -- almost all of them -- render through the original
 * single-element path, so the reading view's heading navigation and selection
 * handling see exactly the DOM they saw before tables existed.
 */
import { computed } from 'vue';
import CandidateTable from './CandidateTable.vue';
import { candidateBlocks } from '../lib/candidate-links';

const props = defineProps<{ html: string; threadId?: string; zh?: boolean }>();
const blocks = computed(() => candidateBlocks(props.html, props.threadId));
const plain = computed(() => blocks.value.length === 1 && blocks.value[0].kind === 'html');
</script>

<template>
  <div v-if="plain" class="markdown" v-html="html"></div>
  <div v-else class="markdown">
    <template v-for="(block, index) in blocks" :key="index">
      <div v-if="block.kind === 'html'" class="markdown-chunk" v-html="block.html"></div>
      <CandidateTable
        v-else
        :thread-id="threadId!"
        :attachment-id="block.attachmentId"
        :candidate-ids="block.candidateIds"
        :label="block.label"
        :zh="zh" />
    </template>
  </div>
</template>

<style scoped>
/* Chunks are layout-transparent: prose split around a table keeps the spacing
   it would have had as one block. */
.markdown-chunk { display: contents; }
</style>
