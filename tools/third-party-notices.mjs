import { readFile, writeFile, readdir } from 'node:fs/promises';
import { join } from 'node:path';
const lock = JSON.parse(await readFile('package-lock.json', 'utf8'));
const sections = ['AMPilot — third-party notices\n\nThe AMPilot name, astronaut artwork, and original application code are not granted a license by this notice. This file records licenses from the installed dependencies.\n\nOptional execution runtime: OpenAI Codex CLI / app-server, Apache-2.0. Distributed separately; no desktop application or proprietary Claude Code source is included.\nhttps://github.com/openai/codex/blob/main/LICENSE'];
for (const [path, metadata] of Object.entries(lock.packages).sort(([a], [b]) => a.localeCompare(b))) {
  if (!path.startsWith('node_modules/')) continue;
  try {
    const pkg = JSON.parse(await readFile(join(path, 'package.json'), 'utf8'));
    const names = (await readdir(path)).filter(name => /^(licen[sc]e|copying|notice)([.-]|$)/i.test(name));
    const texts = [];
    for (const name of names) {
      try { texts.push(name + '\n' + await readFile(join(path, name), 'utf8')); } catch { /* directory */ }
    }
    sections.push(`${pkg.name} ${metadata.version}\nDeclared license: ${metadata.license || pkg.license || 'See package'}\n${texts.join('\n\n')}`);
  } catch { /* platform-specific optional dependency is not installed */ }
}
await writeFile('frontend/studio-dist/THIRD_PARTY_NOTICES.txt', sections.join('\n\n' + '='.repeat(72) + '\n\n'));
console.log('Third-party notices bundled with the interface.');
