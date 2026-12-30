<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { Check, Copy, LoaderCircle, MessageSquare } from './icons';
import { accountStorage } from '../lib/account-storage';
import { blankFeedback, feedbackIssues, feedbackPayload, feedbackAttempt, submitFeedback, FeedbackError, type FeedbackAttempt, type FeedbackReceipt, type FeedbackContext } from '../lib/feedback';
const props = withDefaults(defineProps<{zh?:boolean; threadId?:string; model?:string; page?:'research'|'measurement_planning'}>(), {zh:false, threadId:'', model:'', page:'research'});
const emit = defineEmits<{'close':[]}>();
const t = (zh:string,en:string) => props.zh ? zh : en;
const storage = accountStorage(), key = 'feedback-draft.v2';
const draft = reactive(blankFeedback());
const receipt = ref<FeedbackReceipt|null>(null), attempt = ref<FeedbackAttempt|null>(null);
try {
  const saved = JSON.parse(storage.getItem(key) || 'null');
  if (saved?.draft) {
    for (const field of ['title','text','replyEmail','threadId'] as const) if (typeof saved.draft[field] === 'string') draft[field] = saved.draft[field];
    if (['problem','research_quality','idea'].includes(saved.draft.category)) draft.category = saved.draft.category;
    draft.includeContext = saved.draft.includeContext === true;
    if (draft.threadId !== props.threadId) draft.threadId = '';
  }
  if (typeof saved?.attempt?.signature === 'string' && /^[a-zA-Z0-9_-]{16,80}$/.test(saved.attempt.clientId)) attempt.value = saved.attempt;
  if (saved?.receipt?.saved === true && /^[a-f0-9]{32}$/.test(saved.receipt.id) && Number.isFinite(saved.receipt.created)) receipt.value = saved.receipt;
} catch { /* An invalid saved draft must not block feedback. */ }
const persist = () => storage.setItem(key, JSON.stringify({draft:{...draft},attempt:attempt.value,receipt:receipt.value}));
watch([draft,attempt,receipt],persist,{deep:true,flush:'sync'});
const busy = ref(false), tried = ref(false), failure = ref<number|null>(null), copied = ref(false);
const receiptHeading = ref<HTMLElement|null>(null);
const issues = computed(() => feedbackIssues(draft));
const context = computed<FeedbackContext>(() => ({page:props.page,model:props.model,language:props.zh?'zh':'en'}));
const categories = computed(() => [
  {value:'problem',label:t('使用问题','Something broke'),detail:t('错误、卡住或无法完成','Errors or blocked steps')},
  {value:'research_quality',label:t('研究质量','Research quality'),detail:t('回答、证据或设计结果','Answers and evidence')},
  {value:'idea',label:t('改进建议','An idea'),detail:t('让研究更顺手','A better way to work')},
]);
const prompt = computed(() => draft.category === 'idea' ? t('你想完成什么？什么改进会对你有帮助？','What are you trying to do, and what would make it easier?') : draft.category === 'research_quality' ? t('哪条回答或结果需要改进？你期望得到什么？','Which answer or result needs improvement? What would you expect instead?') : t('你做了什么、期望发生什么，以及实际出现了什么？','What did you do, what did you expect, and what happened instead?'));
const failureText = computed(() => failure.value === 429 ? t('今日反馈数量已达上限，这条没有保存。草稿已保留，请稍后再试。','The daily feedback limit was reached. This submission was not saved. Your draft is kept; try again later.') : [401,410].includes(failure.value || 0) ? t('工作区连接已过期。草稿已保留；刷新页面后可重新提交。','Your workspace connection expired. Your draft is kept; reload the page to submit again.') : failure.value === 422 ? t('服务器无法接受这些字段。请检查标题、详细内容和邮箱。','Some fields were not accepted. Check the summary, details and email address.') : t('暂时无法确认是否收到反馈。草稿已保留；重试不会重复创建同一次提交。','We could not confirm receipt. Your draft is kept. Retrying this submission will not create a duplicate.'));
let disposed = false, request:AbortController|null = null;
onBeforeUnmount(() => {disposed=true;request?.abort();});
async function send() {
  if (busy.value) return;
  tried.value = true; failure.value = null;
  if (Object.values(issues.value).some(Boolean)) {await nextTick();document.querySelector<HTMLElement>('.feedback-panel [aria-invalid="true"]')?.focus();return;}
  const payload = feedbackPayload(draft,context.value,props.threadId);
  attempt.value = feedbackAttempt(payload,attempt.value); persist();
  busy.value = true; request = new AbortController();
  try {
    const saved = await submitFeedback(payload,attempt.value,{signal:request.signal});
    if (disposed) return;
    Object.assign(draft,blankFeedback()); attempt.value = null; receipt.value = saved; persist();
    await nextTick();receiptHeading.value?.focus();
  } catch (error) {
    if (!disposed) {failure.value = error instanceof FeedbackError ? error.status : 0;if(failure.value === 409) attempt.value = null;}
  } finally {if(!disposed) busy.value=false;}
}
async function another() {receipt.value=null;tried.value=false;failure.value=null;copied.value=false;await nextTick();document.querySelector<HTMLInputElement>('.feedback-panel input[maxlength="140"]')?.focus();}
async function copyReceipt() {try{await navigator.clipboard.writeText(receipt.value?.id || '');copied.value=true;}catch{copied.value=false;}}
function reload() {location.reload();}
</script>

<template>
  <div class="feedback-panel">
    <template v-if="receipt">
      <div class="feedback-received-icon"><Check :size="26" /></div>
      <span class="feedback-eyebrow">{{ t('反馈已送达','Feedback received') }}</span>
      <h2 ref="receiptHeading" tabindex="-1">{{ t('谢谢，你的反馈已保存。','Thank you. Your feedback is saved.') }}</h2>
      <p class="feedback-lead">{{ t('AMPilot 团队可以查看这条反馈。请保留下面的编号，方便后续沟通。','The AMPilot team can access your feedback. Keep this reference if you follow up.') }}</p>
      <div class="feedback-receipt"><span>{{ t('回执编号','Submission reference') }}</span><code>{{ receipt.id }}</code><button type="button" @click="copyReceipt"><Copy :size="14" />{{ copied ? t('已复制','Copied') : t('复制编号','Copy reference') }}</button><small>{{ new Date(receipt.created*1000).toLocaleString(zh ? 'zh-CN' : 'en-US') }}</small></div>
      <p class="feedback-note">{{ t('反馈不会公开到示例对话。若你填写了邮箱，团队可用它联系你；不会自动发送确认邮件。','Feedback is not published in example conversations. If you left an email, the team can use it to follow up; no automatic confirmation email is sent.') }}</p>
      <div class="feedback-actions"><button class="feedback-secondary" type="button" @click="another">{{ t('再写一条','Send another') }}</button><button class="feedback-primary" type="button" @click="emit('close')">{{ t('完成','Done') }}</button></div>
    </template>
    <template v-else>
      <span class="feedback-eyebrow"><MessageSquare :size="15" />{{ t('帮助 AMPilot 变得更好','Help improve AMPilot') }}</span>
      <h2>{{ t('告诉我们哪里可以改进','What could work better?') }}</h2>
      <p class="feedback-lead">{{ t('告诉我们你遇到的问题，或下一步希望做到的事。','Tell us what got in your way, or what you would like to do next.') }}</p>
      <form @submit.prevent="send" novalidate>
        <fieldset class="feedback-fields" :disabled="busy">
          <fieldset class="feedback-categories"><legend class="sr-only">{{ t('反馈类型','Feedback type') }}</legend><label v-for="item in categories" :key="item.value" :class="{selected:draft.category===item.value}"><input type="radio" v-model="draft.category" :value="item.value" name="feedback-category"><span><strong>{{ item.label }}</strong><small>{{ item.detail }}</small></span></label></fieldset>
          <label class="feedback-field"><span>{{ t('一句话概括','Short summary') }}<small>{{ draft.title.length }}/140</small></span><input v-model="draft.title" maxlength="140" :placeholder="t('例如：点击导出后没有下载文件','e.g. The export button did not download a file')" :aria-invalid="tried && issues.title" aria-describedby="feedback-title-error"><small v-if="tried && issues.title" id="feedback-title-error" class="feedback-invalid">{{ t('请填写简短的标题。','Add a short summary.') }}</small></label>
          <label class="feedback-field"><span>{{ t('详细说明','Details') }}<small>{{ draft.text.length.toLocaleString() }}/5,000</small></span><textarea v-model="draft.text" rows="4" maxlength="5000" :placeholder="prompt" :aria-invalid="tried && issues.text" aria-describedby="feedback-detail-help feedback-text-error"></textarea><small id="feedback-detail-help">{{ t('复现步骤或具体例子有助于我们定位问题。','Steps to reproduce or a specific example help us investigate.') }}</small><small v-if="tried && issues.text" id="feedback-text-error" class="feedback-invalid">{{ t('请至少填写 5 个字符。','Add at least 5 characters of detail.') }}</small></label>
          <label class="feedback-field"><span>{{ t('联系邮箱','Email for a reply') }}<small>{{ t('可选','Optional') }}</small></span><input v-model="draft.replyEmail" type="email" inputmode="email" autocomplete="email" maxlength="254" placeholder="you@example.com" :aria-invalid="(tried || !!draft.replyEmail) && issues.email" aria-describedby="feedback-email-error"><small v-if="(tried || !!draft.replyEmail) && issues.email" id="feedback-email-error" class="feedback-invalid">{{ t('请填写有效邮箱，或留空。','Enter a valid email address, or leave it blank.') }}</small></label>
          <div class="feedback-context"><label><input type="checkbox" v-model="draft.includeContext"><span>{{ t('附上基本页面信息','Include basic page information') }}<small>{{ t('页面、所选模型和界面语言；不附聊天内容或文件。','Page, selected model and interface language. No chat contents or files.') }}</small></span></label><p v-if="draft.includeContext">{{ page==='measurement_planning' ? 'Measurement planning' : 'Research' }} · {{ model || '—' }} · {{ zh ? '中文' : 'English' }}</p><label v-if="threadId"><input type="checkbox" :checked="draft.threadId===threadId" @change="draft.threadId=($event.target as HTMLInputElement).checked ? threadId : ''"><span>{{ t('附上当前对话编号','Include this conversation’s reference') }}<small>{{ t('仅编号；本地聊天内容不会随反馈上传。','Reference only; the local conversation is not uploaded with feedback.') }}</small></span></label></div>
        </fieldset>
        <div v-if="failure !== null" class="feedback-error" role="alert"><strong>{{ t('尚未确认送达','Delivery not confirmed') }}</strong><p>{{ failureText }}</p><button v-if="[401,410].includes(failure)" type="button" class="feedback-secondary" @click="reload">{{ t('刷新页面','Reload page') }}</button></div>
        <div class="feedback-submit"><span aria-live="polite">{{ busy ? t('正在等待服务器回执…','Waiting for a receipt…') : t('草稿保存在此浏览器','Draft kept in this browser') }}</span><button class="feedback-primary" type="submit" :disabled="busy"><LoaderCircle v-if="busy" class="feedback-spin" :size="16" />{{ busy ? t('正在提交…','Sending…') : failure !== null ? t('重试提交','Retry submission') : t('发送反馈','Send feedback') }}</button></div>
        <p class="feedback-note">{{ t('填写的内容会发送给 AMPilot 团队保存，不会公开。请勿填写密码或 API 密钥。','What you enter is saved for the AMPilot team and is not public. Please leave out passwords and API keys.') }}</p>
      </form>
    </template>
  </div>
</template>

<style scoped>
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}
.feedback-panel{color:var(--ink)}.feedback-eyebrow{display:flex;align-items:center;gap:7px;color:var(--accent);font-size:11px;margin-bottom:12px}.feedback-panel h2{font-size:25px;line-height:1.25;letter-spacing:-.025em;font-weight:550;margin:0 28px 10px 0;outline:none}.feedback-lead{font-size:13px;line-height:1.65;color:var(--secondary);margin:0 0 22px}.feedback-fields{border:0;padding:0;margin:0;display:grid;gap:17px;min-width:0}.feedback-categories{border:0;padding:0;margin:0;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;min-width:0}.feedback-categories label{display:flex;align-items:flex-start;gap:7px;border:1px solid var(--line);border-radius:10px;padding:12px 10px;cursor:pointer}.feedback-categories label.selected{border-color:var(--accent);background:color-mix(in srgb,var(--accent) 5%,transparent)}.feedback-categories input{margin:3px 0 0;accent-color:var(--accent);flex-shrink:0}.feedback-categories strong{font-weight:500;font-size:12px;line-height:1.5;display:block}.feedback-categories small{display:block;font-size:10px;line-height:1.5;color:var(--muted);margin-top:4px}.feedback-field{display:grid;gap:7px;min-width:0}.feedback-field>span{display:flex;justify-content:space-between;gap:8px;font-size:12px;font-weight:500}.feedback-field small{font-size:11px;line-height:1.5;color:var(--muted);font-weight:400}.feedback-field input,.feedback-field textarea{width:100%;border:1px solid var(--line);border-radius:8px;padding:10px 12px;background:var(--paper);font:inherit;font-size:13px;line-height:1.6;color:var(--ink);box-sizing:border-box}.feedback-field textarea{resize:vertical;min-height:105px;max-height:280px}.feedback-field input:focus,.feedback-field textarea:focus{outline:2px solid color-mix(in srgb,var(--accent) 60%,transparent);outline-offset:1px}.feedback-field [aria-invalid=true]{border-color:var(--warn)}.feedback-field .feedback-invalid{color:var(--warn)}.feedback-context{border-top:1px solid var(--line);padding-top:13px;display:grid;gap:10px}.feedback-context label{display:flex;align-items:flex-start;gap:9px;font-size:12px;line-height:1.5}.feedback-context input{margin:3px 0 0;accent-color:var(--accent)}.feedback-context small{display:block;color:var(--muted);font-size:10.5px;margin-top:3px}.feedback-context p{margin:0 0 0 23px;color:var(--secondary);font-size:11px;overflow-wrap:anywhere}.feedback-submit{position:sticky;bottom:-1px;background:var(--paper);padding:12px 0;border-top:1px solid var(--line)}.feedback-submit,.feedback-actions{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-top:20px}.feedback-submit>span{font-size:11px;color:var(--muted)}.feedback-primary,.feedback-secondary{display:inline-flex;align-items:center;justify-content:center;gap:7px;font:inherit;font-size:12px;font-weight:500;border:1px solid var(--line);border-radius:8px;padding:10px 17px;cursor:pointer}.feedback-primary{background:var(--accent);border-color:var(--accent);color:var(--paper)}.feedback-secondary{background:transparent;color:var(--ink)}.feedback-primary:disabled{opacity:.6;cursor:default}.feedback-note{font-size:10.5px;line-height:1.7;color:var(--muted);margin:14px 0 0}.feedback-error{margin-top:16px;border-left:2px solid var(--warn);background:color-mix(in srgb,var(--warn) 5%,transparent);padding:12px 14px;color:var(--ink);font-size:12px;line-height:1.65}.feedback-error p{margin:5px 0 0;color:var(--secondary)}.feedback-received-icon{width:54px;height:54px;border-radius:50%;display:grid;place-items:center;background:color-mix(in srgb,var(--ok) 10%,transparent);color:var(--ok);margin-bottom:22px}.feedback-receipt{display:grid;gap:10px;padding:18px;border:1px solid var(--line);border-radius:12px}.feedback-receipt>span,.feedback-receipt small{font-size:11px;color:var(--muted)}.feedback-receipt code{font-size:12px;overflow-wrap:anywhere;user-select:all}.feedback-receipt button{display:flex;align-items:center;gap:6px;justify-self:start;color:var(--accent);font-size:11px}.feedback-spin{animation:feedback-spin 1s linear infinite}@keyframes feedback-spin{to{transform:rotate(360deg)}}
@media(max-width:540px){.feedback-panel h2{font-size:22px}.feedback-categories{grid-template-columns:1fr}.feedback-categories label{padding:9px 11px;align-items:center}.feedback-categories label>span{display:flex;align-items:center;justify-content:space-between;gap:12px;flex:1}.feedback-categories small{margin:0}.feedback-categories input{margin:0}.feedback-field input,.feedback-field textarea{font-size:16px}.feedback-submit{align-items:flex-start;flex-direction:column;gap:10px}.feedback-submit .feedback-primary{width:100%}}
</style>
