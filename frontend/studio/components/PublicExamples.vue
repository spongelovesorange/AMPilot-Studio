<script setup lang="ts">
import { computed } from 'vue';
import { ArrowUpRight } from './icons';
import { findPublicExamples } from '../lib/public-examples';
const props = defineProps<{ query?: string; zh?: boolean; compact?: boolean; gallery?: boolean; activeId?: string }>();
const emit = defineEmits<{ navigate: [] }>();
const examples = computed(() => findPublicExamples(props.query));
</script>
<template>
  <section v-if="examples.length" class="public-examples" :class="{ 'is-compact': compact, 'is-gallery': gallery }" :aria-label="zh ? '公开示例' : 'Public examples'">
    <div class="public-examples-heading"><span>{{ zh ? '团队研究' : 'Team research' }}</span><small>{{ zh ? '公开' : 'Shared' }}</small></div>
    <a v-for="example in examples" :key="example.id" :href="`#shared/${example.id}`" @click="!$event.metaKey && !$event.ctrlKey && !$event.shiftKey && !$event.altKey && emit('navigate')" :aria-current="activeId === example.id ? 'page' : undefined" :title="`${example.title} — ${example.description}`"><span><strong>{{ example.title }}</strong><small>{{ example.description }}</small></span><ArrowUpRight :size="13" /></a>
  </section>
</template>
<style>
.public-examples{margin:10px 0 14px}.public-examples-heading{display:flex;justify-content:space-between;gap:8px;padding:5px 10px 8px;color:var(--muted);font-size:11px;letter-spacing:.04em}.public-examples-heading small{font-size:10px;letter-spacing:0}.public-examples a{display:flex;align-items:center;gap:8px;padding:10px;border-radius:9px;color:inherit;text-decoration:none}.public-examples a:hover{background:var(--hover,rgba(128,128,128,.09))}.public-examples a:focus-visible{outline:2px solid currentColor;outline-offset:-2px}.public-examples a>span{flex:1;min-width:0}.public-examples a strong{display:block;font-size:14px;font-weight:500;line-height:1.35;overflow-wrap:anywhere}.public-examples a small{display:block;font-size:11px;line-height:1.4;margin-top:3px;color:var(--muted)}.public-examples a>svg{flex-shrink:0;color:var(--muted)}.public-examples.is-compact{margin:0 0 10px;border-bottom:1px solid var(--line,rgba(128,128,128,.15));padding-bottom:9px}.public-examples.is-compact a{padding:8px}.public-examples.is-compact a strong{font-size:12px}.public-examples.is-compact a small{display:none}.private-history-label{padding:5px 8px 7px;font-size:11px;color:var(--muted)}
.public-examples.is-gallery{margin:20px 0 0}.public-examples.is-gallery a{border:1px solid var(--line);padding:18px;margin-top:10px;gap:18px;border-radius:12px}.public-examples.is-gallery a strong{font-size:16px}.public-examples.is-gallery a small{font-size:13px;margin-top:6px}.public-examples.is-gallery a>svg{width:18px;height:18px}.public-examples.is-gallery a:hover{border-color:var(--accent)}
.public-examples a[aria-current=page]{background:var(--accent-soft,#eee7f4);color:var(--accent)}
</style>
