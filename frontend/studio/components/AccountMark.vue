<script setup lang="ts">
/**
 * The signed-in account, as its own initial.
 *
 * The account row used to carry Pilot's head, which read as "Pilot" in a place that
 * means "you" -- and made four identical faces in one column. A letter is unmistakably
 * the person's own.
 */
import { computed } from 'vue';
const props = withDefaults(defineProps<{ name: string; size?: number }>(), { size: 18 });
const initial = computed(() => {
  const text = String(props.name || '').trim();
  // Take the first character that carries meaning, in any script.
  return (text.match(/[\p{L}\p{N}]/u)?.[0] || '·').toUpperCase();
});
</script>
<template>
  <span class="account-mark" :style="{ '--mark': size + 'px' }" aria-hidden="true">{{ initial }}</span>
</template>
<style scoped>
/* A hard-bordered box read as an input field. The tile takes the same stepped pixel
   corners as the workspace's other small surfaces instead, and sits at the size of the
   space objects on the rows around it. */
.account-mark{width:var(--mark);height:var(--mark);flex:0 0 auto;display:grid;place-items:center;
  /* Text face, not the pixel one: an initial has to be unmistakable, and the pixel
     face renders O and 0 -- and 5 and 8 -- almost identically at this size. */
  font:600 max(12px, calc(var(--mark) * .5))/1 var(--pilot-text-font);
  letter-spacing:.01em;color:var(--accent);border-radius:var(--radius-sm);
  background:color-mix(in srgb,var(--accent) 17%,var(--paper));}
.nav-link:hover .account-mark,.nav-link:focus-visible .account-mark{background:color-mix(in srgb,var(--accent) 28%,var(--paper));}
</style>
