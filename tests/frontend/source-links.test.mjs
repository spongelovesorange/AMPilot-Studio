import assert from 'node:assert/strict';
import { publicSourceUrl } from '../../frontend/studio/lib/source-links.ts';

for (const value of ['https://pubmed.ncbi.nlm.nih.gov/123456/', 'https://doi.org/10.1000/example', 'http://example.org/paper?q=coating%20evidence']) {
  assert.equal(publicSourceUrl(value), value);
}
for (const value of [
  'https://aps.unmc.edu/database/peptide (POST ID: 02671)',
  'https://example.org/paper\nextra', 'https://example.org/<paper>',
  'https://example.org/\u007f', ' https://example.org', 'https://',
  '/database/peptide', 'https:example.org', 'https://example.org\\paper', 'javascript:alert(1)', 'https://user:secret@example.org/paper',
  undefined, null, { url: 'https://example.org' },
]) {
  assert.equal(publicSourceUrl(value), null);
}
console.log('Public source links: verified URL forms accepted; annotations and unsafe values stay metadata.');
