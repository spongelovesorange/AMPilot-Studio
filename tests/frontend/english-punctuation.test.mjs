import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

// Full-width CJK punctuation. Correct inside a Chinese string; wrong when it sits in the
// template itself, because then it renders in BOTH languages.
const FULL_WIDTH = '：（）、，。；！？％';
const BETWEEN_INTERPOLATIONS = new RegExp(`(\\}\\}\\s*[${FULL_WIDTH}])|([${FULL_WIDTH}]\\s*\\{\\{)`);

function vueFiles(dir) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...vueFiles(path));
    else if (entry.name.endsWith('.vue')) out.push(path);
  }
  return out;
}

// Found by driving the English interface rather than by reading the code: an expanded candidate
// card read "Liabilities：deamidation · oxidation", and a milestone card read "What would
// establish it: 实测溶血（RBC）实验。". Both labels were correctly bilingual; the punctuation
// joining them to the value was not, so it stayed Chinese in English.
test('punctuation between two interpolations is not hard-coded full-width', () => {
  const offenders = [];
  for (const file of vueFiles(new URL('../../frontend/studio', import.meta.url).pathname)) {
    readFileSync(file, 'utf8').split('\n').forEach((line, i) => {
      if (BETWEEN_INTERPOLATIONS.test(line)) offenders.push(`${file.split('/').pop()}:${i + 1}`);
    });
  }
  assert.deepEqual(offenders, [],
    'a full-width colon or period between {{ }} renders in English too; put it inside t()');
});

// The separator inside a join() has the same problem and is easier to miss, because the label
// around it is already bilingual. Only inside an interpolation, though: App.vue builds whole
// Chinese sentences in the Chinese branch of a ternary, and join('、') is right there.
test('a list rendered in a template does not hard-code the Chinese enumeration comma', () => {
  const offenders = [];
  for (const file of vueFiles(new URL('../../frontend/studio', import.meta.url).pathname)) {
    readFileSync(file, 'utf8').split('\n').forEach((line, i) => {
      for (const interpolation of line.match(/\{\{[^}]*\}\}/g) || []) {
        if (/\.join\(\s*(['"`])\s*、\s*\1\s*\)/.test(interpolation)) {
          offenders.push(`${file.split('/').pop()}:${i + 1}`);
        }
      }
    });
  }
  assert.deepEqual(offenders, [],
    "join('、') inside {{ }} renders the Chinese enumeration comma in English; use t('、', ', ')");
});
