<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import Markdown from './Markdown.vue';
import { useMotion } from '../lib/motion';
import { createTextReveal } from '../lib/text-reveal';
const props = defineProps<{ text: string; status: string; live: boolean; threadId: string }>();
const emit = defineEmits<{ source: [id: string]; document: [id: string]; discuss: [text: string]; perspective: [quote: string]; rendered: [] }>();
const { motion } = useMotion();
const visible = ref(!document.hidden), liveSession = ref(props.live);
const reveal = createTextReveal(props.live ? '' : props.text);
const displayed = ref(reveal.value), draining = ref(false);
const presenting = computed(() => props.status === 'streaming' || draining.value);
let frame = 0, lastPaint = 0;
function paint(time: number) {
  frame = 0;
  if (time - lastPaint >= 30) { displayed.value = reveal.advance(time); draining.value = reveal.pending; lastPaint = time; }
  if (reveal.pending) frame = requestAnimationFrame(paint);
}
function update() {
  liveSession.value ||= props.live;
  const animate = liveSession.value && visible.value && motion.value !== 'off' && ['streaming', 'completed'].includes(props.status);
  displayed.value = reveal.update(props.text, animate, performance.now()); draining.value = reveal.pending;
  if (reveal.pending && !frame) frame = requestAnimationFrame(paint);
  if (!reveal.pending && frame) { cancelAnimationFrame(frame); frame = 0; }
}
watch([() => props.text, () => props.status, () => props.live, motion, visible], update, { immediate: true });
watch([displayed, presenting], () => emit('rendered'), { flush: 'post' });
function visibilityChanged() { visible.value = !document.hidden; }
onMounted(() => { document.addEventListener('visibilitychange', visibilityChanged); emit('rendered'); });
onBeforeUnmount(() => { cancelAnimationFrame(frame); document.removeEventListener('visibilitychange', visibilityChanged); });
</script>
<template>
  <div class="streaming-response" :aria-busy="presenting">
    <Markdown :text="displayed" :thread-id="threadId" readable compact embed-sequences :streaming="presenting" @source="emit('source', $event)" @document="emit('document', $event)" @discuss="emit('discuss', $event)" @perspective="emit('perspective', $event)" />
  </div>
</template>
