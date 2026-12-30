/* Embedded in every standalone page. Relative URLs also work with file://. */
(() => {
  const english = document.documentElement.lang === 'en';
  const current = new URL(location.href);
  const file = current.pathname.split('/').pop() || 'index.html';
  const zh = new URL((english ? '../' : './') + file, current);
  const en = new URL((english ? './' : 'en/') + file, current);
  for (const [url, lang] of [[zh, 'zh'], [en, 'en']]) {
    url.search = current.search;
    url.searchParams.set('lang', lang);
    url.hash = current.hash;
  }
  const requested = current.searchParams.get('lang');
  let saved;
  try { saved = localStorage.getItem('ampilot-kb-language'); } catch (_) {}
  // Explicit deep links select their language. Remember preference only at the
  // legacy landing page, so a direct /en/ URL always opens the English edition.
  if (!english && file === 'index.html' && requested !== 'zh' && (requested === 'en' || saved === 'en')) {
    location.replace(en.href);
    return;
  }
  try { localStorage.setItem('ampilot-kb-language', english ? 'en' : 'zh'); } catch (_) {}
  const nav = document.createElement('nav');
  nav.className = 'kb-language';
  nav.setAttribute('aria-label', english ? 'Language' : '语言');
  for (const [url, lang, label] of [[zh, 'zh', english ? 'Chinese' : '中文'], [en, 'en', 'English']]) {
    const link = document.createElement('a');
    link.href = url.href;
    link.hreflang = lang === 'zh' ? 'zh-CN' : 'en';
    link.lang = link.hreflang;
    link.textContent = label;
    link.setAttribute('aria-current', String((lang === 'en') === english));
    link.addEventListener('click', () => {
      // A detail panel may change the hash after this toolbar was created.
      const next = new URL(link.href);
      next.hash = location.hash;
      link.href = next.href;
      try { localStorage.setItem('ampilot-kb-language', lang); } catch (_) {}
    });
    nav.append(link);
  }
  (document.querySelector('.topbar .tnav') || document.querySelector('.topbar')).append(nav);
  if (file !== 'index.html') {
    const brand = document.querySelector('.brand .mark');
    if (brand && brand.tagName !== 'A') {
      const home = document.createElement('a');
      home.className = brand.className;
      home.textContent = brand.textContent;
      home.href = 'index.html';
      home.setAttribute('aria-label', english ? 'Knowledge base home' : '知识库首页');
      brand.replaceWith(home);
    }
  }
})();
