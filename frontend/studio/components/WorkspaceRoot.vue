<script setup lang="ts">
import { defineAsyncComponent, onBeforeUnmount, ref } from 'vue';
const SessionGate = defineAsyncComponent(() => import('./SessionGate.vue'));
const PublicConversation = defineAsyncComponent(() => import('./PublicConversation.vue'));
const caseId = ref('');
function route() { caseId.value = window.location.hash.match(/^#example\/([^/?]+)/)?.[1] || ''; }
route();
window.addEventListener('hashchange', route);
onBeforeUnmount(() => window.removeEventListener('hashchange', route));
</script>
<template><PublicConversation v-if="caseId" :key="caseId" :case-id="caseId" /><SessionGate v-else /></template>
