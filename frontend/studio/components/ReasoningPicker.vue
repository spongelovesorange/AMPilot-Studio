<script setup lang="ts">
/**
 * Thinking effort, as a segmented control rather than a dropdown.
 *
 * It used to be a bare native select sitting beside the model picker's pixel shell,
 * which looked like a different application and took two interactions to change one
 * of four values. Every option is visible and one click away here, and the control
 * matches the other segmented choices in Settings.
 */
const props = defineProps<{ modelValue: string; options: string[]; disabled?: boolean; zh?: boolean }>();
const emit = defineEmits<{ 'update:modelValue': [value: string] }>();
const labels: Record<string, string> = { low: 'Low', medium: 'Medium', high: 'High', xhigh: 'Extra' };
const labelsZh: Record<string, string> = { low: '低', medium: '中', high: '高', xhigh: '极高' };
const title = (option: string) => ({
  low: props.zh ? '最快，适合简单确认' : 'Fastest; for simple confirmations',
  medium: props.zh ? '较快' : 'Quicker',
  high: props.zh ? '默认' : 'The default',
  xhigh: props.zh ? '更慢，不保证证据更好' : 'Slower; no guarantee of better evidence',
}[option] || option);
</script>
<template>
  <div class="reasoning-picker pilot-segmented" role="group" :aria-label="zh ? '思考强度' : 'Thinking effort'">
    <button v-for="option in options" :key="option" type="button" :disabled="disabled"
            :aria-pressed="modelValue === option" :title="title(option)"
            @click="emit('update:modelValue', option)">{{ (zh ? labelsZh[option] : labels[option]) || option }}</button>
  </div>
</template>
<style scoped>
.reasoning-picker { align-items:center; min-width:0; }
.reasoning-mark { flex:0 0 auto; margin:0 3px 0 1px; }
/* The shared segmented style sets 14px for touch targets in the settings panel; the
   composer toolbar is tighter, so this control asks for a smaller step of the same
   button rather than a different-looking one. */
.reasoning-picker.pilot-segmented > button { font:12px/1.3 var(--pilot-text-font); padding:5px 10px; min-height:30px; white-space:nowrap; }
@media(max-width:760px) { .reasoning-mark { display:none; } .reasoning-picker.pilot-segmented > button { padding:5px 7px; font-size:12px; } }
</style>
