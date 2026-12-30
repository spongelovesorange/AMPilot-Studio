<script setup lang="ts">
import { computed } from 'vue';
import { Plus, Pencil, RotateCcw, ArrowUpRight } from './icons';
import '../styles/research-decisions.css';
type Row = Record<string, any>;
const props = defineProps<{ decisions: Row[]; items: Row[]; zh?: boolean }>();
const t = (cn: string, en: string) => props.zh ? cn : en;
const emit = defineEmits<{ edit: [decision?: Row]; undo: [id: string]; discuss: [text: string]; open: [id: string]; source: [id: string] }>();
const active = computed(() => props.decisions.filter(d => !d.revoked));
const history = computed(() => props.decisions.filter(d => d.revoked).slice().reverse());
const related = (id: string) => props.items.filter(i => i.decision_review?.decision_id === id);
const replacement = (id: string) => props.decisions.find(d => d.payload.supersedes_id === id);
const when = (date: string) => new Date(date).toLocaleString(props.zh ? 'zh-CN' : 'en-US', { dateStyle: 'medium', timeStyle: 'short' });
</script>

<template>
  <section class="input-decisions" :aria-label="t('你的决策', 'Your decisions')">
    <div class="input-heading"><h3>{{ t('你的决策', 'Your decisions') }} <small v-if="active.length">{{ active.length }}</small></h3><button class="quiet" @click="emit('edit')"><Plus :size="14" />{{ t('添加决策', 'Add decision') }}</button></div>
    <p class="subtle">{{ t('你的选择与理由会一直保留在设计中。修订一个选择会保留其历史记录。', 'Your choices and reasoning stay with the design. Revising a choice keeps its history.') }}</p>
    <p v-if="!active.length" class="input-empty">{{ t('目前还没有已记录的选择。一起探索，准备好后再保存一条决策。', 'No recorded choices yet. Explore together, then save a decision when you are ready.') }}</p>
    <details v-for="decision in active" :key="decision.id" class="decision-entry">
      <summary>{{ decision.title }}</summary><p class="input-note-text">{{ decision.payload.answer || decision.payload.rationale }}</p>
      <p v-if="decision.payload.answer && decision.payload.rationale" class="input-note-text"><strong>{{ t('你的理由', 'Your reasoning') }}</strong><br>{{ decision.payload.rationale }}</p>
      <p v-if="decision.payload.would_change_mind" class="input-note-text"><strong>{{ t('以下情况下需要重新考虑', 'Revisit if') }}</strong><br>{{ decision.payload.would_change_mind }}</p>
      <p class="decision-origin">{{ decision.payload.action === 'researcher_recorded' ? t('由你记录', 'Recorded by you') : decision.payload.question_id ? t('你对一个研究问题的回答', 'Your answer to a research question') : t('由你采纳的建议', 'Proposal adopted by you') }} · {{ when(decision.created) }}</p>
      <button v-if="decision.payload.source_message_id" class="text-button" @click="emit('source', decision.payload.source_message_id)">{{ t('查看你的原始消息', 'See your original message') }}<ArrowUpRight :size="13" /></button>
      <div v-if="related(decision.id).length" class="decision-related"><span>{{ t('用于', 'Used in') }}</span><button v-for="item in related(decision.id)" :key="item.id" class="text-button" @click="emit('open', item.id)">{{ item.title }}<ArrowUpRight :size="12" /></button></div>
      <div class="input-note-actions"><button class="text-button" @click="emit('discuss', t(`重新审视决策 ${decision.id}：${decision.title}。请结合我目前的实验室经验与已保存的证据。说明目前仍然支持它的理由，以及什么可能会改变我的选择。在我明确修订之前，请保留当前决策。`, `Revisit decision ${decision.id}: ${decision.title}. Use my current lab experience and saved evidence. Explain what still supports it and what could change my choice. Keep the current decision until I explicitly revise it.`))">{{ t('讨论权衡', 'Discuss tradeoffs') }}</button><button class="text-button" @click="emit('edit', decision)"><Pencil :size="13" />{{ t('修订', 'Revise') }}</button><button class="text-button" @click="emit('undo', decision.id)"><RotateCcw :size="13" />{{ t('撤回', 'Withdraw') }}</button></div>
    </details>
    <details v-if="history.length" class="decision-history"><summary>{{ t('决策历史', 'Decision history') }} · {{ history.length }}</summary><p class="subtle">{{ t('更早的选择被保留在这里，它们不再指导设计。', 'Previous choices are preserved here. They no longer guide the design.') }}</p><article v-for="decision in history" :key="decision.id"><h4>{{ decision.title }}</h4><small>{{ replacement(decision.id) ? t('已修订', 'Revised') : t('已撤回', 'Withdrawn') }} · {{ t('最初保存于', 'originally saved') }} {{ when(decision.created) }}</small><p class="input-note-text">{{ decision.payload.answer || decision.payload.rationale }}</p><p v-if="decision.payload.answer && decision.payload.rationale" class="input-note-text subtle">{{ decision.payload.rationale }}</p><p v-if="decision.payload.would_change_mind" class="input-note-text subtle">{{ t('需要重新考虑的情况：', 'Revisit if: ') }}{{ decision.payload.would_change_mind }}</p><p v-if="replacement(decision.id)" class="subtle">{{ t('已被替换为：', 'Replaced by: ') }}{{ replacement(decision.id)?.title }}</p><button v-if="decision.payload.source_message_id" class="text-button" @click="emit('source', decision.payload.source_message_id)">{{ t('查看原始消息', 'See original message') }}</button><button v-for="item in related(decision.id)" :key="item.id" class="text-button decision-old-construct" @click="emit('open', item.id)">{{ t('查看受影响的构建体', 'Review affected construct') }}<ArrowUpRight :size="12" /></button></article></details>
  </section>
</template>
