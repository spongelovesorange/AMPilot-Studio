<script setup lang="ts">
// Unmodified Wiki header artwork, release cb898347:
// https://static.igem.wiki/teams/6219/wiki/brand/ampilot-peptide-navigator-v1.avif
withDefaults(defineProps<{ width?: number }>(), { width: 166 });
</script>
<template>
  <img class="brand-logo" :src="'/public/brand/ampilot-peptide-navigator-v1.avif'"
       :width="width" :height="Math.round(width * 758 / 2073)" alt="AMPilot">
</template>
<style>
.brand-logo { display: block; flex: none; max-width: 100%; height: auto; object-fit: contain; }
</style>
