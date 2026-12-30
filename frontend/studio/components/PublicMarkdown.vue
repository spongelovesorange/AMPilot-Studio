<script setup lang="ts">
import { computed } from 'vue';
import DOMPurify from 'dompurify';
import { parseResearchMarkdown } from '../lib/markdown-parser';
import { publicConversationLink, type PublicLink } from '../lib/public-conversation';
const props = defineProps<{ text: string }>();
const emit = defineEmits<{ open: [link: PublicLink] }>();
const html = computed(() => {
  const safe = DOMPurify.sanitize(parseResearchMarkdown(props.text || ''), {
    USE_PROFILES: { html: true }, FORBID_TAGS: ['img', 'style', 'input', 'form', 'iframe', 'video', 'audio', 'object', 'embed', 'link', 'meta', 'base'],
    FORBID_ATTR: ['style', 'id'], ALLOW_DATA_ATTR: false,
    // Internal research schemes are converted immediately below into buttons.
    ADD_URI_SAFE_ATTR: ['href'],
  });
  const doc = new DOMParser().parseFromString(safe, 'text/html');
  for (const a of doc.querySelectorAll<HTMLAnchorElement>('a')) {
    const link = publicConversationLink(a.getAttribute('href') || '');
    if (link.kind === 'external') { a.href = link.url; a.target = '_blank'; a.rel = 'noopener noreferrer'; }
    else if (link.kind === 'none') { a.removeAttribute('href'); a.className = 'shared-unavailable-link'; }
    else {
      const button = doc.createElement('button'); button.type = 'button'; button.className = 'shared-inline-link';
      button.dataset.sharedKind = link.kind; button.dataset.sharedId = link.id; button.textContent = a.textContent;
      a.replaceWith(button);
    }
  }
  for (const table of doc.querySelectorAll('table')) {
    const wrapper = doc.createElement('div'); wrapper.className = 'shared-table'; wrapper.tabIndex = 0;
    wrapper.setAttribute('role', 'region'); wrapper.setAttribute('aria-label', 'Scrollable research table');
    table.before(wrapper); wrapper.append(table);
  }
  return doc.body.innerHTML;
});
function clicked(event: MouseEvent) {
  const button = (event.target as Element).closest<HTMLButtonElement>('button[data-shared-kind]');
  if (button) emit('open', { kind: button.dataset.sharedKind, id: button.dataset.sharedId } as PublicLink);
}
</script>
<template><div class="shared-markdown" @click="clicked" v-html="html"></div></template>
