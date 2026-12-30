<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch } from 'vue';
import { EditorView, basicSetup } from 'codemirror';
import { markdown } from '@codemirror/lang-markdown';
const props = defineProps<{ modelValue: string }>();
const emit = defineEmits<{ 'update:modelValue': [value: string] }>();
const host = ref<HTMLElement>(); let view: EditorView | undefined;
onMounted(() => { view = new EditorView({ doc: props.modelValue, parent: host.value, extensions: [basicSetup, markdown(), EditorView.lineWrapping, EditorView.contentAttributes.of({ 'aria-label': 'Research document editor' }), EditorView.updateListener.of(u => { if (u.docChanged) emit('update:modelValue', u.state.doc.toString()); }), EditorView.theme({ '&': { height: '100%', background: 'var(--paper)' }, '.cm-scroller': { fontFamily: 'inherit', fontSize: '14px', lineHeight: '1.85', overflow: 'auto' }, '.cm-gutters': { display: 'none' }, '.cm-content': { padding: '20px' }, '&.cm-focused': { outline: 'none' } })] }); });
watch(() => props.modelValue, value => { if (view && view.state.doc.toString() !== value) view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: value } }); });
onBeforeUnmount(() => view?.destroy());
</script>
<template><div ref="host" class="document-editor"></div></template>
