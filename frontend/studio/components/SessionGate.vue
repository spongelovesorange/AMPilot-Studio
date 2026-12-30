<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import BrandLogo from './BrandLogo.vue';
import UiIcon from './UiIcon.vue';
import { Moon, Sun, ArrowUpRight } from './icons';
import { useMotion } from '../lib/motion';
import { prepareGuestWorkspace } from '../lib/guest-workspace';
import { selectAccountStorage } from '../lib/account-storage';

const App = defineAsyncComponent(() => import('./App.vue'));
// Honor a saved language choice; new visitors start in English on every browser.
const zh = ref((() => {
  try {
    const chosen = localStorage.getItem('ampilot.language');
    if (chosen === 'zh' || chosen === 'en') return chosen === 'zh';
  } catch { /* storage can be unavailable; use English */ }
  return false;
})());
// Share the explicit choice with the workspace.
function setLanguage(next: boolean) {
  zh.value = next;
  try { localStorage.setItem('ampilot.language', next ? 'zh' : 'en'); } catch { /* ignore */ }
}
const t = (cn: string, en: string) => (zh.value ? cn : en);
type User = { id: string; username: string; role: string };
const guestMode = ref(true);
const user = ref<User | null>(null), required = ref(true), checking = ref(true), working = ref(false);
const username = ref(''), password = ref(''), showPassword = ref(false), error = ref(''), formError = ref('');
const accountFocused = ref(false), passwordFocused = ref(false), capsLock = ref(false), arriving = ref(false);
const dark = ref(localStorage.getItem('ampilot.theme') === 'dark');
// The workspace can change the theme while this sign-in view is unmounted.
watch(user, value => { if (!value) dark.value = localStorage.getItem('ampilot.theme') === 'dark'; });
const { motion, setMotion } = useMotion();
let poll: ReturnType<typeof setInterval> | undefined;
let serial = 0, disposed = false;
const channel = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('ampilot-session');

function theme() { document.documentElement.dataset.theme = dark.value ? 'dark' : 'light'; localStorage.setItem('ampilot.theme', dark.value ? 'dark' : 'light'); }
function changeTheme() { dark.value = !dark.value; theme(); }
async function check() {
  const request = ++serial;
  try {
    const response = await fetch('/api/auth/session', { cache: 'no-store' });
    if (!response.ok) throw new Error('AMPilot could not check your session. Please try again.');
    let data = await response.json();
    guestMode.value = !!data.guest;
    if (data.guest) {
      await prepareGuestWorkspace();
      const session = await fetch('/api/auth/session', { cache: 'no-store' });
      if (!session.ok) throw new Error('Could not open your local workspace. Please retry.');
      data = await session.json();
    }
    if (request !== serial || disposed) return;
    required.value = data.required;
    if (user.value?.id !== data.user?.id) {
      // Unmount first: its cleanup saves drafts under the previous account key.
      user.value = null;
      await nextTick();
      if (request !== serial || disposed) return;
      selectAccountStorage(data.user?.id || 'signed-out', data.user?.role === 'guest');
      user.value = data.user;
    }
    error.value = '';
  } catch (e: any) {
    if (request === serial && !disposed) error.value = e.message;
  } finally { if (request === serial && !disposed) checking.value = false; }
}
async function signIn(event: Event) {
  if (working.value) return;
  working.value = true; formError.value = '';
  try {
    const form = new FormData(event.currentTarget as HTMLFormElement);
    username.value = String(form.get('username') || username.value);
    password.value = String(form.get('password') || password.value);
    const response = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-AMPilot-Client': 'studio' }, body: JSON.stringify({ username: username.value, password: password.value }) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not sign in. Please try again.');
    password.value = ''; showPassword.value = false;
    arriving.value = true; location.hash = ''; await check(); channel?.postMessage('changed');
  } catch (e: any) { formError.value = e.message; }
  finally { working.value = false; }
}
async function signOut() {
  if (working.value) return;
  working.value = true; ++serial;
  try {
    const response = await fetch('/api/auth/logout', { method: 'POST', headers: { 'X-AMPilot-Client': 'studio' } });
    if (!response.ok) throw new Error('Could not sign out. Please retry.');
    ++serial; user.value = null; await nextTick(); selectAccountStorage('signed-out'); location.hash = ''; channel?.postMessage('changed');
  } catch (e: any) { error.value = e.message; }
  finally { working.value = false; }
}
// focus and visibilitychange both fire when a tab is returned to, and the
// 30s poll can land on top of them, so one switch back produced a burst of
// identical session requests. Coalesce them; a genuinely stale session is
// still caught by the next interval or by an expiry event.
let lastCheck = 0;
function visible() {
  if (document.hidden || working.value || Date.now() - lastCheck < 5000) return;
  lastCheck = Date.now();
  check();
}
function localSaveError(event: Event) { error.value = (event as CustomEvent).detail; }
function localSaveOk() { error.value = ''; }
function expired() { user.value = null; nextTick(() => { selectAccountStorage('signed-out'); }); check(); }
onMounted(() => {
  window.addEventListener('ampilot-local-save-error', localSaveError);
  window.addEventListener('ampilot-local-save-ok', localSaveOk);
  theme(); lastCheck = Date.now(); check(); poll = setInterval(visible, 30000);
  window.addEventListener('focus', visible); document.addEventListener('visibilitychange', visible);
  window.addEventListener('ampilot-session-ended', expired);
  if (channel) channel.onmessage = check;
});
onBeforeUnmount(() => { window.removeEventListener('ampilot-local-save-error', localSaveError); window.removeEventListener('ampilot-local-save-ok', localSaveOk); disposed = true; ++serial; clearInterval(poll); channel?.close(); window.removeEventListener('focus', visible); document.removeEventListener('visibilitychange', visible); window.removeEventListener('ampilot-session-ended', expired); });
</script>

<template>
  <App v-if="user" :key="user.id" :account="user" :accounts-enabled="required" :just-signed-in="arriving" @sign-out="signOut" />
  <main v-else class="boarding-page">
    <header class="boarding-header"><div class="boarding-controls"><button class="icon-button" :aria-label="dark ? t('切换到浅色', 'Switch to light mode') : t('切换到深色', 'Switch to dark mode')" @click="changeTheme"><Sun v-if="dark" :size="19" /><Moon v-else :size="19" /></button><button class="icon-button" :aria-label="motion === 'off' ? t('开启动画', 'Enable animations') : t('暂停动画', 'Pause animations')" @click="setMotion(motion === 'off' ? 'full' : 'off')"><UiIcon :name="motion === 'off' ? 'play' : 'pause'" :size="19" /></button></div></header>
    <div class="boarding-content">
      <section class="boarding-form" :aria-label="t('登录', 'Sign in')">
        <div class="boarding-brand"><BrandLogo :width="220" /></div>
        <h2>{{ guestMode ? t('打开本地研究', 'Opening local research') : t('登录', 'Sign in') }}</h2><p class="boarding-intro">{{ t('抗菌肽设计：从立题到实验台交接。', 'Antimicrobial peptide design, from framing to a bench handoff.') }}</p>
        <div v-if="checking" class="boarding-check" role="status"><span class="running-dot"></span>{{ t('正在打开你的工作区…', 'Opening your workspace…') }}</div>
        <div v-else-if="guestMode"><p v-if="error" role="alert">{{ error }}</p><button class="primary" @click="check">{{ t('重试', 'Retry') }}</button></div>
        <form v-else @submit.prevent="signIn">
          <label class="field-label" for="account-name">{{ t('账号名', 'Account name') }}<input id="account-name" v-model="username" name="username" autocomplete="username" autocapitalize="none" spellcheck="false" :placeholder="t('邀请里给你的账号名', 'Account name from your invitation')" required maxlength="64" :disabled="working" @input="formError = ''" @focus="accountFocused = true" @blur="accountFocused = false"></label>
          <label class="field-label" for="account-password">{{ t('密码', 'Password') }}<span class="password-field" @focusin="passwordFocused = true" @focusout="passwordFocused = !!($event.relatedTarget && ($event.currentTarget as HTMLElement).contains($event.relatedTarget as Node))"><input id="account-password" v-model="password" name="password" :type="showPassword ? 'text' : 'password'" autocomplete="current-password" required maxlength="256" :disabled="working" @input="formError = ''" :aria-describedby="capsLock ? 'caps-lock-hint' : undefined" @keydown="capsLock = $event.getModifierState('CapsLock')" @keyup="capsLock = $event.getModifierState('CapsLock')"><button type="button" :aria-label="showPassword ? t('隐藏密码', 'Hide password') : t('显示密码', 'Show password')" :aria-pressed="showPassword" aria-controls="account-password" :disabled="working" @click="showPassword = !showPassword">{{ showPassword ? t('隐藏', 'Hide') : t('显示', 'Show') }}</button></span></label>
          <p v-if="capsLock" id="caps-lock-hint" class="password-hint" role="status">{{ t('大写锁定已开启。', 'Caps Lock is on.') }}</p>
          <p v-if="formError || error" class="account-error" role="alert">{{ formError || error }}</p>
          <button type="submit" class="primary boarding-submit" :disabled="working"><span>{{ working ? t('正在登录…', 'Signing in…') : t('登录', 'Sign in') }}</span><ArrowUpRight :size="19" /></button>
          <details class="boarding-help"><summary>{{ t('需要账号或重置密码？', 'Need an account or a password reset?') }}</summary><p>{{ t('向 AMPilot 团队索取邀请或新密码。这个预览版只对受邀研究者开放。', 'Ask the AMPilot team for an invitation or a new password. This preview is open to invited researchers.') }}</p></details>
        </form>
        <p v-if="!guestMode" class="boarding-private"><UiIcon name="check" :size="15" /><span>{{ t('其他研究者打不开你的对话和文件。服务器由 AMPilot 团队运维；你的请求走它配置的模型服务。', 'Other researchers cannot open your conversations or files. The AMPilot team operates the server; your requests use its configured model service.') }}</span></p>
      </section>
    </div>
    <footer class="boarding-footer"><span>XJTLU-SOFTWARE · 2026</span><button type="button" class="boarding-language" @click="setLanguage(!zh)">{{ zh ? 'English' : '中文' }}</button></footer>
  </main>
  <div v-if="user && error" class="session-notice" role="alert">{{ error }}<button class="text-button" @click="check">{{ t('重试', 'Retry') }}</button></div>
</template>
