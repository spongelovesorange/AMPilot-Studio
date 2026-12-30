<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { Check, ChevronDown } from './icons';

const props = withDefaults(defineProps<{
  modelValue: string;
  options: { id: string; name: string; detail: string }[];
  defaultModel?: string;
  disabled?: boolean;
  placement?: 'top' | 'bottom';
  wide?: boolean;
  zh?: boolean;
  // Thinking effort lives in this menu rather than beside it. Standing next to the
  // model chip it was the widest thing in the composer, and a first-time reader met
  // four buttons before a single line of their own question.
  effort?: string;
  effortOptions?: string[];
}>(), { defaultModel: '', placement: 'top', effort: '', effortOptions: () => [] });
const emit = defineEmits<{ 'update:modelValue': [value: string]; 'update:effort': [value: string] }>();
const EFFORT: Record<string, [string, string]> = {
  low: ['低', 'Low'], medium: ['中', 'Medium'], high: ['高', 'High'], xhigh: ['极高', 'Extra'],
};
const effortLabel = (option: string) => (props.zh ? EFFORT[option]?.[0] : EFFORT[option]?.[1]) || option;
const root = ref<HTMLElement>(), trigger = ref<HTMLButtonElement>();
const open = ref(false), focusIndex = ref(0);
const menuStyle = ref<Record<string, string>>({});
const side = ref('top'), id = useId();
const current = computed(() => props.options.find(option => option.id === props.modelValue));

async function focusOption(index: number) {
  focusIndex.value = (index + props.options.length) % props.options.length;
  await nextTick();
  root.value?.querySelectorAll<HTMLButtonElement>('[role="option"]')[focusIndex.value]?.focus();
}
async function show() {
  if (props.disabled || !props.options.length || !root.value) return;
  const rect = root.value.getBoundingClientRect(), width = Math.min(304, window.innerWidth - 32);
  const above = rect.top - 16, below = window.innerHeight - rect.bottom - 16;
  side.value = props.placement === 'top' ? (above >= 280 || above > below ? 'top' : 'bottom') : (below >= 280 || below > above ? 'bottom' : 'top');
  menuStyle.value = {
    width: `${width}px`,
    left: `${Math.max(16 - rect.left, Math.min(0, window.innerWidth - 16 - rect.left - width))}px`,
    maxHeight: `${Math.max(120, (side.value === 'top' ? above : below) - 12)}px`,
  };
  open.value = true;
  await focusOption(Math.max(0, props.options.findIndex(option => option.id === props.modelValue)));
}
function close(restoreFocus = false) {
  open.value = false;
  if (restoreFocus) trigger.value?.focus();
}
function choose(value: string) {
  emit('update:modelValue', value);
  close(true);
}
function keydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && open.value) { event.preventDefault(); event.stopPropagation(); close(true); return; }
  if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
    event.preventDefault(); event.stopPropagation();
    if (!open.value) { show(); return; }
    focusOption(event.key === 'Home' ? 0 : event.key === 'End' ? props.options.length - 1 : focusIndex.value + (event.key === 'ArrowDown' ? 1 : -1));
  }
  if (open.value && event.key === 'Tab') close(true);
}
function outside(event: PointerEvent) { if (!root.value?.contains(event.target as Node)) close(); }
function focusout(event: FocusEvent) { if (event.relatedTarget && !root.value?.contains(event.relatedTarget as Node)) close(); }
function resized() { close(); }
watch(() => props.disabled, value => { if (value) close(); });
watch(() => props.options.map(option => option.id).join(','), () => close());
onMounted(() => { document.addEventListener('pointerdown', outside); window.addEventListener('resize', resized); });
onBeforeUnmount(() => { document.removeEventListener('pointerdown', outside); window.removeEventListener('resize', resized); });
</script>

<template>
  <div ref="root" class="model-switcher" :class="{ 'model-switcher--wide': wide, 'is-open': open }" @keydown="keydown" @focusout="focusout">
    <button ref="trigger" type="button" class="model-switch-trigger" :disabled="disabled || !options.length" :aria-label="zh ? '选择研究模型' : 'Choose research model'" aria-haspopup="listbox" :aria-expanded="open" :aria-controls="open ? id : undefined" :title="(zh ? '下一条消息：' : 'Next message: ') + (current?.name || (zh ? '连接中…' : 'Connecting…'))" @click="open ? close() : show()">
      <span class="model-switch-name">{{ current?.name || (zh ? '连接中…' : 'Connecting…') }}</span>
      <ChevronDown class="model-switch-chevron" :size="13" aria-hidden="true" />
    </button>
    <span class="visually-hidden" role="status">{{ zh ? '下一条消息：' : 'Next message: ' }}{{ current?.name }}</span>
    <Transition name="model-menu">
      <section v-if="open" class="model-switch-menu" :class="'opens-' + side" :style="menuStyle">
        <header><span><strong>{{ zh ? '选择模型' : 'Choose a model' }}</strong></span><small>{{ zh ? '用于你的下一条消息' : 'For your next message' }}</small></header>
        <div :id="id" role="listbox" :aria-label="zh ? '研究模型' : 'Research model'" class="model-switch-options">
          <button v-for="(option, index) in options" :key="option.id" type="button" role="option" :aria-selected="modelValue === option.id" :tabindex="focusIndex === index ? 0 : -1" class="model-switch-option" @focus="focusIndex = index" @click="choose(option.id)">
            <span class="model-switch-copy"><span><strong>{{ option.name }}</strong><small v-if="option.id === defaultModel" class="model-switch-default">{{ zh ? '默认' : 'Default' }}</small></span><small>{{ option.detail }}</small></span>
            <Check v-if="modelValue === option.id" :size="15" class="model-switch-check" aria-hidden="true" />
          </button>
        </div>
        <div v-if="effortOptions.length" class="model-switch-effort">
          <span>{{ zh ? '思考强度' : 'Thinking effort' }}</span>
          <div class="pilot-segmented" role="group" :aria-label="zh ? '思考强度' : 'Thinking effort'">
            <button v-for="option in effortOptions" :key="option" type="button" :aria-pressed="effort === option"
                    @click="emit('update:effort', option)">{{ effortLabel(option) }}</button>
          </div>
        </div>
        <footer>{{ zh ? '你的对话会保留在一起。' : 'Your conversation stays together.' }}</footer>
      </section>
    </Transition>
  </div>
</template>

<style scoped>
.model-switcher { position:relative; min-width:0; color:var(--secondary); }
/* Which model writes the next message: a setting, not an action -- and it was the loudest
   thing on the screen. An accent-tinted ground, an accent border, an inset highlight, a 3px
   shadow standing it off the page, a glow on hover and a press that moved it down two pixels:
   the pixel keycap, still alive inside a component's own style block long after the rest of
   the interface stopped using it. It pulled the eye off the send button, which is the only
   thing on that row anyone has to find. */
.model-switcher .model-switch-trigger { display:flex; align-items:center; gap:6px;
  min-height:var(--control-h); max-width:220px; padding:0 var(--s2);
  border:1px solid transparent; border-radius:var(--radius-sm);
  color:var(--muted); background:transparent;
  transition:background-color .15s var(--ease),color .15s var(--ease); }
.model-switch-trigger:hover:not(:disabled),.is-open .model-switch-trigger { background:var(--hover); color:var(--ink); }
.model-switch-trigger:active:not(:disabled) { background:var(--line); }
.model-switch-name { font-size:13px; line-height:1.3; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.model-switch-chevron { flex-shrink:0; color:var(--muted); transition:transform .16s; }
.is-open .model-switch-chevron { transform:rotate(180deg); }
.model-switch-trigger:disabled { color:var(--faint); cursor:wait; }
.model-switch-trigger:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
/* An overlay is the one place a shadow earns itself -- it has to separate from what it covers.
   It does not also need an accent border, a 5px coloured ledge and an inset highlight. */
.model-switch-menu { position:absolute; z-index:90; box-sizing:border-box; overflow:auto;
  padding:var(--s1); border:1px solid var(--line); border-radius:var(--radius);
  background:var(--surface); box-shadow:var(--lift-lg); }
.opens-top { bottom:calc(100% + 13px); transform-origin:bottom left; }
.opens-bottom { top:calc(100% + 13px); transform-origin:top left; }
.model-switch-menu header { display:flex; flex-direction:column; gap:4px; padding:10px 10px 12px; }
.model-switch-menu header > span { display:flex; align-items:center; gap:7px; color:var(--ink); }
.model-switch-menu header strong { font:17px/1.2 var(--pilot-text-font); }
.model-switch-menu header small { font-size:12px; line-height:1.5; color:var(--muted); }
.model-switch-options { display:flex; flex-direction:column; gap:4px; }
.model-switcher .model-switch-option { display:flex; align-items:center; gap:10px; width:100%; padding:9px 8px; border:1px solid transparent; border-radius:11px; text-align:left; background:transparent; color:var(--secondary); }
.model-switch-option:hover,.model-switch-option:focus-visible { background:var(--hover); outline:2px solid var(--accent); outline-offset:-2px; }
.model-switch-option[aria-selected='true'] { background:var(--accent-soft); border-color:color-mix(in srgb,var(--accent) 25%,var(--line)); }
.model-switch-copy { flex:1; min-width:0; }
.model-switch-copy > span { display:flex; align-items:center; gap:7px; }
.model-switch-copy strong { font:13px/1.35 var(--pilot-text-font); color:var(--ink); overflow-wrap:anywhere; }
.model-switch-copy > small { display:block; margin-top:3px; color:var(--muted); font-size:12px; line-height:1.5; }
.model-switch-default { font-size:12px; line-height:1.5; padding:1px 5px; background:var(--paper); color:var(--accent); border-radius:5px; }
.model-switch-check { color:var(--accent); flex-shrink:0; }
.model-switch-effort { display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap; padding:11px 9px 3px; margin-top:6px; border-top:1px dashed var(--line); }
.model-switch-effort > span { font-size:12px; color:var(--muted); }
.model-switch-effort .pilot-segmented > button { font:12px/1.3 var(--pilot-text-font); padding:4px 9px; min-height:28px; }
.model-switch-menu footer { padding:11px 9px 5px; margin-top:6px; border-top:1px dashed var(--line); color:var(--muted); font-size:12px; line-height:1.5; }
.model-switcher--wide .model-switch-trigger { width:100%; max-width:none; min-height:43px; }
.model-switcher--wide .model-switch-name { flex:1; text-align:left; }
.model-menu-enter-active,.model-menu-leave-active { transition:opacity .14s,transform .14s; }
.model-menu-enter-from,.model-menu-leave-to { opacity:0; transform:translateY(5px) scale(.96); }
:global([data-pilot-motion='off']) .model-switch-menu { transition:none; }
@media(prefers-reduced-motion:reduce) { .model-switcher * { transition:none!important; } }
@media(max-width:620px) { .model-switcher .model-switch-trigger { gap:5px; padding-inline:5px 8px; max-width:200px; }.model-switch-name { font-size:13px; } }
</style>
