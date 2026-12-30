<script setup lang="ts">
/**
 * What this research has produced, in the order it happened.
 *
 * The other tabs answer "which drawer is this filed in". A researcher opening the
 * panel is asking something else -- what came out of this work, and what have I not
 * looked at -- and no drawer answers that. This is one list: evaluations, candidate
 * batches, constructs, reports, decisions and uploads together, newest first, each row
 * opening the thing itself.
 *
 * Evidence is the exception. Sixty cited sources would bury three evaluations, and a
 * source is something you search rather than a result you produced, so it appears as a
 * single row that hands over to its own tab.
 */
import { computed } from 'vue';
import UiIcon from './UiIcon.vue';
type Row = Record<string, any>;
const props = withDefaults(defineProps<{
  items: Row[]; artifacts: Row[]; attachments: Row[]; decisions: Row[]; sources: Row[]; zh?: boolean;
}>(), { zh: false });
const emit = defineEmits<{ open: [kind: string, id: string] }>();
const t = (cn: string, en: string) => props.zh ? cn : en;

const KINDS: Record<string, { cn: string; en: string; tone: string }> = {
  generation: { cn: '候选生成', en: 'Candidates', tone: 'make' },
  evaluation: { cn: '评估', en: 'Evaluation', tone: 'read' },
  formulation: { cn: '制剂', en: 'Formulation', tone: 'read' },
  construct: { cn: '构建', en: 'Construct', tone: 'make' },
  document: { cn: '报告', en: 'Report', tone: 'write' },
  decision: { cn: '决定', en: 'Decision', tone: 'decide' },
  upload: { cn: '上传', en: 'Upload', tone: 'given' },
};

function when(value: string) {
  const stamp = Date.parse(value || '');
  if (!Number.isFinite(stamp)) return '';
  const minutes = Math.round((Date.now() - stamp) / 60000);
  if (minutes < 1) return t('刚刚', 'just now');
  if (minutes < 60) return t(`${minutes} 分钟前`, `${minutes} min ago`);
  const hours = Math.round(minutes / 60);
  if (hours < 24) return t(`${hours} 小时前`, `${hours} h ago`);
  const days = Math.round(hours / 24);
  if (days < 30) return t(`${days} 天前`, `${days} d ago`);
  return new Date(stamp).toLocaleDateString(props.zh ? 'zh-CN' : 'en-GB', { month: 'short', day: 'numeric' });
}

const rows = computed(() => {
  const out: Row[] = [];
  for (const item of props.items || []) {
    if (['plan', 'figure'].includes(item.kind)) continue;
    out.push({ key: 'i' + item.id, open: 'research', id: item.id, kind: item.kind,
               title: item.title, detail: item.summary, stamp: item.updated || item.created,
               version: item.version });
  }
  for (const doc of props.artifacts || []) {
    out.push({ key: 'a' + doc.id, open: 'document', id: doc.id, kind: 'document', title: doc.title,
               detail: doc.stale ? t('内容有变化，建议复核', 'Its context changed; worth re-reading') : '',
               stamp: doc.updated, version: doc.version, flag: !!doc.stale });
  }
  for (const decision of props.decisions || []) {
    if (decision.revoked) continue;
    out.push({ key: 'd' + decision.id, open: 'research', id: '', kind: 'decision',
               title: decision.title, detail: '', stamp: decision.created });
  }
  for (const file of props.attachments || []) {
    const payload = file.payload || {};
    const size = payload.bytes ? Math.max(1, Math.round(payload.bytes / 1024)) + ' KB' : '';
    out.push({ key: 'f' + file.id, open: 'file', id: file.id, kind: 'upload', title: file.name,
               detail: [String(payload.format || '').toUpperCase(), payload.row_count ? payload.row_count + t(' 行', ' rows') : '', size]
                 .filter(Boolean).join(' · '),
               stamp: file.created });
  }
  return out.sort((a, b) => Date.parse(b.stamp || '') - Date.parse(a.stamp || ''));
});
const label = (kind: string) => props.zh ? KINDS[kind]?.cn || kind : KINDS[kind]?.en || kind;
</script>

<template>
  <div class="materials-overview">
    <ol v-if="rows.length" class="overview-list">
      <li v-for="row in rows" :key="row.key">
        <button class="overview-row" @click="emit('open', row.open, row.id)">
          <span class="row-art"></span>
          <span class="row-body">
            <span class="row-head">
              <span class="row-kind" :class="'tone-' + (KINDS[row.kind]?.tone || 'read')">{{ label(row.kind) }}</span>
              <span class="row-when">{{ when(row.stamp) }}</span>
              <span v-if="row.version > 1" class="row-version">v{{ row.version }}</span>
            </span>
            <strong>{{ row.title }}</strong>
            <small v-if="row.detail" :class="{ flagged: row.flag }">{{ row.detail }}</small>
          </span>
          <UiIcon name="chevron-right" :size="14" class="row-go" />
        </button>
      </li>
    </ol>
    <button v-if="sources.length" class="overview-evidence" @click="emit('open', 'evidence', '')">
      <span><strong>{{ sources.length }}</strong>{{ t(' 条引用的证据', ' cited sources') }}</span>
      <small>{{ t('在证据一栏里按来源和年份查', 'Browse them by source and year in Evidence') }}</small>
      <UiIcon name="chevron-right" :size="14" class="row-go" />
    </button>
  </div>
</template>

<style scoped>
.materials-overview{padding:19px 21px 30px}
.overview-list{list-style:none;margin:0;padding:0;display:grid;gap:6px}
.overview-row{display:flex;align-items:flex-start;gap:11px;width:100%;text-align:left;font:inherit;color:inherit;
  padding:11px 10px;border:1px solid transparent;border-radius:11px;background:transparent}
.overview-row:hover,.overview-row:focus-visible{background:var(--hover);border-color:color-mix(in srgb,var(--accent) 22%,var(--line))}
.row-art{flex:0 0 auto;width:32px;height:32px;display:flex;align-items:center;justify-content:center;
  border-radius:10px;background:color-mix(in srgb,var(--accent) 6%,var(--paper))}
.row-body{flex:1;min-width:0}
.row-head{display:flex;align-items:center;gap:8px;margin-bottom:4px}
.row-kind{font-size:12px;letter-spacing:.06em;text-transform:uppercase;padding:2px 6px;border-radius:5px;
  color:var(--tone);background:color-mix(in srgb,var(--tone) 13%,transparent)}
.row-when,.row-version{font-size:12px;color:var(--muted)}
.row-version{margin-left:auto}
.overview-row strong{display:block;font-size:12px;font-weight:550;line-height:1.5;color:var(--ink);overflow-wrap:anywhere}
.overview-row small{display:block;margin-top:3px;font-size:12px;line-height:1.6;color:var(--secondary);
  display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.overview-row small.flagged{color:var(--error)}
.row-go{flex:0 0 auto;color:var(--muted);margin-top:9px}

/* One hue per kind of act: what the run made, what it read, what it wrote, what you
   decided, what you supplied. */
.tone-make{--tone:var(--accent)}
.tone-read{--tone:var(--accent)}
.tone-write{--tone:var(--warn)}
.tone-decide{--tone:var(--ok)}
.tone-given{--tone:var(--muted)}
:root[data-theme='dark'] .tone-make{--tone:var(--accent)}
:root[data-theme='dark'] .tone-read{--tone:var(--accent)}
:root[data-theme='dark'] .tone-write{--tone:var(--warn)}
:root[data-theme='dark'] .tone-decide{--tone:var(--ok)}
:root[data-theme='dark'] .tone-given{--tone:var(--accent)}

.overview-evidence{display:flex;align-items:center;gap:11px;width:100%;text-align:left;font:inherit;color:inherit;
  margin-top:14px;padding:13px 11px;border:1px solid var(--line);border-radius:11px;background:transparent}
.overview-evidence:hover,.overview-evidence:focus-visible{background:var(--hover);border-color:color-mix(in srgb,var(--accent) 24%,var(--line))}
.overview-evidence span{font-size:12px;color:var(--ink)}
.overview-evidence strong{font-size:13px;font-variant-numeric:tabular-nums}
.overview-evidence small{flex:1;font-size:12px;color:var(--muted);line-height:1.5}
</style>
