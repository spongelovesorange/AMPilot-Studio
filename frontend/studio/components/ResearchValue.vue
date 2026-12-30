<script setup lang="ts">
const props = defineProps<{ value: any; zh?: boolean }>();
const label = (key: string) => key.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
const scalar = (value: any) => value == null ? (props.zh ? '暂无' : 'Not available') : typeof value === 'boolean' ? (value ? (props.zh ? '是' : 'Yes') : (props.zh ? '否' : 'No')) : String(value);
</script>
<template>
  <span v-if="value == null || typeof value !== 'object'">{{ scalar(value) }}</span>
  <ul v-else-if="Array.isArray(value)" class="research-values"><li v-for="(entry, i) in value" :key="i"><ResearchValue :value="entry" :zh="zh" /></li><li v-if="!value.length" class="subtle">{{ zh ? '无记录' : 'None reported' }}</li></ul>
  <dl v-else class="research-fields"><template v-for="(entry, key) in value" :key="key"><dt>{{ label(String(key)) }}</dt><dd><ResearchValue :value="entry" :zh="zh" /></dd></template></dl>
</template>
