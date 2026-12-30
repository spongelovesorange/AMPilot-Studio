<script setup lang="ts">
/* Kebab-case alias for the icon set, kept because nine call sites read better as
   <UiIcon name="arrow-up-right" /> than as an imported component per glyph. */
import { Icon, type IconName } from './icons';
const names = {
  plus: 'Plus', search: 'Search', 'arrow-up': 'ArrowUp', 'arrow-up-right': 'ArrowUpRight',
  'arrow-left': 'ArrowLeft', 'chevron-right': 'ChevronRight', close: 'X', check: 'Check',
  shuffle: 'Shuffle', replay: 'RotateCcw', play: 'Play', pause: 'Pause',
  download: 'Download', loading: 'LoaderCircle',
} satisfies Record<string, IconName>;
withDefaults(defineProps<{ name: keyof typeof names; size?: number }>(), { size: 18 });
</script>
<template><Icon :name="names[name]" :size="size" /></template>
