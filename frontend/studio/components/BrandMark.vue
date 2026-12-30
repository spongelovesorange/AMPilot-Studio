<script setup lang="ts">
// The compact mark from the live XJTLU-Software Wiki brand set.
withDefaults(defineProps<{ size?: number; label?: string }>(), { size: 22, label: '' });
</script>
<template>
  <img class="brand-mark" :src="'/public/brand/ampilot-avatar.svg'" :width="size" :height="size"
       :alt="label" :aria-hidden="label ? undefined : 'true'">
</template>
<style>
.brand-mark { display: block; flex: none; object-fit: contain; }
</style>
