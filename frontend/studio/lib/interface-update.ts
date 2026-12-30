// Compare the two HTML entry points. A server revision can stay unchanged
// across a UI release, and an old tab may still load all its original chunks.
function entry(page: Document) {
  const src = page.querySelector('script[type="module"][src^="/studio/assets/index-"]')?.getAttribute('src');
  return src && /^\/studio\/assets\/index-[\w-]+\.js$/.test(src) ? src : null;
}

export function watchInterfaceUpdate(notify: () => void): () => void {
  const current = entry(document);
  if (!current) return () => {}; // Vite dev server or a different page.
  let poll: ReturnType<typeof setInterval> | undefined;
  let timeout: ReturnType<typeof setTimeout> | undefined;
  let request: AbortController | undefined;
  let lastCheck = -Infinity;
  let stopped = false;

  async function check() {
    if (stopped || document.hidden || request || Date.now() - lastCheck < 5000) return;
    lastCheck = Date.now();
    const controller = request = new AbortController();
    timeout = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch('/', {
        mode: 'same-origin', cache: 'no-store', redirect: 'error', signal: controller.signal,
      });
      if (!response.ok || !response.headers.get('content-type')?.startsWith('text/html')) return;
      const page = new DOMParser().parseFromString(await response.text(), 'text/html');
      const latest = entry(page);
      if (!controller.signal.aborted && latest && latest !== current) {
        stop();
        notify();
      }
    } catch {
      // An offline tab, timeout or login redirect tells us nothing about the build.
    } finally {
      clearTimeout(timeout);
      request = undefined;
    }
  }
  function visibility() {
    clearInterval(poll);
    if (!document.hidden) {
      poll = setInterval(check, 120_000);
      void check();
    }
  }
  function stop() {
    stopped = true;
    clearInterval(poll);
    clearTimeout(timeout);
    request?.abort();
    document.removeEventListener('visibilitychange', visibility);
    window.removeEventListener('focus', check);
    window.removeEventListener('online', check);
  }
  document.addEventListener('visibilitychange', visibility);
  window.addEventListener('focus', check);
  window.addEventListener('online', check);
  visibility();
  return stop;
}
