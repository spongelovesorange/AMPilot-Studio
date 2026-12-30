import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const read = name =>
  readFileSync(new URL(`../../frontend/studio/components/${name}`, import.meta.url), 'utf8');

// App.vue opens with `const localStorage = accountStorage()`, which is sessionStorage namespaced
// per account. That shadowing is deliberate and right for drafts and the selected model, and it
// is wrong for anything that should outlive the browser session.
//
// The interface language was reading and writing the shadowed one. Two consequences, both found
// by driving the English interface: the language chosen in Settings was forgotten when the tab
// closed, and the language chosen on the SIGN-IN screen -- which writes the real localStorage --
// was never read by the workspace at all, so picking English before signing in did nothing. The
// theme is already qualified as window.localStorage for exactly this reason.
test('the interface language is stored where it survives the session', () => {
  const app = read('App.vue');
  const line = app.split('\n').find(l => l.includes("ref(") && l.includes("'ampilot.language'"));
  assert.ok(line, 'the languagePreference initialiser moved; this guard needs its new shape');
  assert.match(line, /window\.localStorage\.getItem\('ampilot\.language'\)/,
    'languagePreference reads the account-scoped sessionStorage shadow, so it is forgotten when '
    + 'the tab closes and never sees what the sign-in screen wrote');
  const write = app.split('\n').find(l => l.includes("setItem('ampilot.language'"));
  assert.match(write, /window\.localStorage\.setItem/,
    'the write has to go to the same store the read does, and the same one SessionGate uses');
});

test('the sign-in screen and the workspace agree on where the language lives', () => {
  const gate = read('SessionGate.vue'), app = read('App.vue');
  assert.match(gate, /localStorage\.setItem\('ampilot\.language'/,
    'the sign-in language toggle no longer writes the key the workspace reads');
  // Neither side may reach it through the account-scoped wrapper.
  for (const [name, source] of [['SessionGate.vue', gate], ['App.vue', app]]) {
    for (const line of source.split('\n')) {
      if (!line.includes("'ampilot.language'")) continue;
      if (line.trimStart().startsWith('//')) continue;
      assert.ok(/window\.localStorage|^\s*(?!.*accountStorage)/.test(line),
        `${name} touches ampilot.language through a non-global storage: ${line.trim()}`);
    }
  }
});
