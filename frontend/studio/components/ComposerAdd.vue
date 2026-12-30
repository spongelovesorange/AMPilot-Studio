<script setup lang="ts">
/**
 * What "+" offers, and why each entry exists.
 *
 * It used to open the file dialog straight away, with one accept list covering
 * everything from a PDF to a GenBank record. The dialog cannot say what a file will be
 * used for, so a researcher had to already know that a measurements CSV is read by
 * column name, or that a GenBank record is what the construct map is drawn from. Each
 * entry here narrows the dialog to one kind of material and says what happens to it.
 * Nothing is listed that the workspace cannot actually take.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import UiIcon from './UiIcon.vue';
const props = defineProps<{ disabled?: boolean; zh?: boolean }>();
const emit = defineEmits<{ pick: [accept: string]; paste: [text: string] }>();
const t = (cn: string, en: string) => props.zh ? cn : en;
const root = ref<HTMLElement>(), trigger = ref<HTMLButtonElement>(), pasteBox = ref<HTMLTextAreaElement>();
const open = ref(false), pasting = ref(false), draft = ref('');

const entries = computed<{ key: string; title: string; detail: string; accept: string }[]>(() => [
  { key: 'sequences', accept: '.fasta,.fa,.txt',
    title: t('候选序列', 'Peptide sequences'),
    detail: t('FASTA 或纯文本。评估、比较和设计会直接读这些序列。', 'FASTA or plain text. Evaluation and design read these directly.') },
  { key: 'measurements', accept: '.csv,.tsv,.xlsx,.json',
    title: t('实测数据', 'Your measurements'),
    detail: t('CSV / Excel。认得出 candidate_id、endpoint、value、unit、organism 这类列名;实测值会盖过同名的预测值。',
              'CSV or Excel. Columns like candidate_id, endpoint, value, unit and organism are recognised; a measured value supersedes the prediction for the same endpoint.') },
  { key: 'construct', accept: '.gb,.gbk,.genbank',
    title: t('质粒 / 载体', 'Plasmid or vector'),
    detail: t('GenBank 记录,带注释。构建图和酶切位点检查用的就是它。', 'An annotated GenBank record. This is what the construct map and cut-site checks are drawn from.') },
  { key: 'reading', accept: '.pdf,.md,.txt',
    title: t('文献或报告', 'A paper or report'),
    detail: t('PDF / Markdown / 文本。PDF 需要有文字层,扫描件读不出来。', 'PDF, Markdown or text. A PDF needs a text layer; a scan cannot be read.') },
]);

async function show() {
  if (props.disabled) return;
  open.value = true; pasting.value = false;
  await nextTick();
  root.value?.querySelector<HTMLButtonElement>('.composer-add-option')?.focus();
}
function close(restore = false) { open.value = false; pasting.value = false; if (restore) trigger.value?.focus(); }
function choose(accept: string) { close(true); emit('pick', accept); }
async function startPaste() { pasting.value = true; await nextTick(); pasteBox.value?.focus(); }
function submitPaste() {
  const text = draft.value.trim();
  if (!text) return;
  draft.value = '';
  close(true);
  emit('paste', text);
}
function keydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && open.value) { event.preventDefault(); event.stopPropagation(); close(true); }
}
function outside(event: PointerEvent) { if (!root.value?.contains(event.target as Node)) close(); }
onMounted(() => document.addEventListener('pointerdown', outside));
onBeforeUnmount(() => document.removeEventListener('pointerdown', outside));
</script>

<template>
  <div ref="root" class="composer-add" :class="{ 'is-open': open }" @keydown="keydown">
    <button ref="trigger" type="button" class="icon-button" :disabled="disabled"
            :aria-label="t('添加材料', 'Add material')" aria-haspopup="menu" :aria-expanded="open"
            @click="open ? close() : show()"><UiIcon name="plus" :size="20" /></button>
    <Transition name="composer-add-menu">
      <section v-if="open" class="composer-add-panel" role="menu">
        <header>
          <strong>{{ t('把材料加进这项研究', 'Add material to this research') }}</strong>
          <small>{{ t('选一类,文件框只会显示这一类。', 'Pick a kind and the file dialog shows only that kind.') }}</small>
        </header>
        <div v-if="!pasting" class="composer-add-options">
          <button v-for="entry in entries" :key="entry.key" type="button" role="menuitem" class="composer-add-option"
                  @click="choose(entry.accept)">
            <span class="option-orbit"></span>
            <span class="option-copy"><strong>{{ entry.title }}</strong><small>{{ entry.detail }}</small></span>
          </button>
          <button type="button" role="menuitem" class="composer-add-option" @click="startPaste">
            <span class="option-orbit"></span>
            <span class="option-copy">
              <strong>{{ t('直接粘贴序列', 'Paste sequences') }}</strong>
              <small>{{ t('从文章或表格里复制的几条序列。没有 FASTA 标题行也可以,会自动补。', 'A few sequences copied from a paper or a sheet. FASTA headers are added for you if they are missing.') }}</small>
            </span>
          </button>
        </div>
        <div v-else class="composer-add-paste">
          <label :for="'paste-' + $.uid">{{ t('一行一条,或直接粘贴 FASTA', 'One per line, or paste FASTA') }}</label>
          <textarea :id="'paste-' + $.uid" ref="pasteBox" v-model="draft" rows="5" spellcheck="false"
                    placeholder="GIGKFLHSAKKFGKAFVGEIMNS&#10;KWKLFKKIGAVLKVL"></textarea>
          <div class="paste-actions">
            <button type="button" class="text-button" @click="pasting = false">{{ t('返回', 'Back') }}</button>
            <button type="button" class="primary small-button" :disabled="!draft.trim()" @click="submitPaste">{{ t('加进研究', 'Add') }}</button>
          </div>
        </div>
        <footer>{{ t('也可以把文件直接拖进对话框。单个文件不超过 8 MB。', 'You can also drop files straight onto the conversation. Up to 8 MB each.') }}</footer>
      </section>
    </Transition>
  </div>
</template>

<style scoped>
.composer-add { position:relative; }
.composer-add-panel { position:absolute; z-index:90; bottom:calc(100% + 13px); left:0; width:min(348px,calc(100vw - 36px));
  box-sizing:border-box; padding:8px; border:1px solid color-mix(in srgb,var(--accent) 28%,var(--line)); border-radius:18px;
  background:var(--paper); box-shadow:0 5px 0 color-mix(in srgb,var(--accent) 20%,var(--line)),0 16px 44px color-mix(in srgb, var(--ink) 21%, transparent),inset 0 1px 0 color-mix(in srgb, var(--paper) 13%, transparent);
  transform-origin:bottom left; }
.composer-add-panel header { display:flex; flex-direction:column; gap:4px; padding:10px 10px 12px; }
.composer-add-panel header strong { font:15px/1.25 var(--pilot-text-font); color:var(--ink); }
.composer-add-panel header small { font-size:12px; line-height:1.5; color:var(--muted); }
.composer-add-options { display:flex; flex-direction:column; gap:3px; }
.composer-add .composer-add-option { display:flex; align-items:flex-start; gap:10px; width:100%; padding:9px 8px; border:1px solid transparent; border-radius:11px; text-align:left; background:transparent; color:var(--secondary); }
.composer-add-option:hover,.composer-add-option:focus-visible { background:var(--hover); outline:2px solid var(--accent); outline-offset:-2px; }
.option-orbit { width:34px; height:34px; display:flex; align-items:center; justify-content:center; flex-shrink:0; border-radius:11px; background:color-mix(in srgb,var(--accent) 6%,var(--paper)); }
.option-copy { flex:1; min-width:0; }
.option-copy strong { display:block; font:13px/1.35 var(--pilot-text-font); color:var(--ink); }
.option-copy small { display:block; margin-top:3px; font-size:12px; line-height:1.55; color:var(--muted); }
.composer-add-paste { padding:2px 8px 6px; display:grid; gap:7px; }
.composer-add-paste label { font-size:12px; color:var(--muted); }
.composer-add-paste textarea { width:100%; resize:vertical; padding:9px 10px; border:1px solid var(--line); background:var(--paper); color:var(--ink);
  font:12px/1.7 ui-monospace,SFMono-Regular,Menlo,monospace; letter-spacing:.02em; }
.composer-add-paste textarea:focus-visible { outline:2px solid var(--accent); outline-offset:-1px; }
.paste-actions { display:flex; align-items:center; justify-content:space-between; gap:10px; }
.composer-add-panel footer { padding:11px 9px 5px; margin-top:6px; border-top:1px dashed var(--line); color:var(--muted); font-size:12px; line-height:1.5; }
.composer-add-menu-enter-active,.composer-add-menu-leave-active { transition:opacity .14s,transform .14s; }
.composer-add-menu-enter-from,.composer-add-menu-leave-to { opacity:0; transform:translateY(5px) scale(.96); }
:global([data-pilot-motion='off']) .composer-add-panel { transition:none; }
@media(prefers-reduced-motion:reduce) { .composer-add * { transition:none!important; } }
</style>
