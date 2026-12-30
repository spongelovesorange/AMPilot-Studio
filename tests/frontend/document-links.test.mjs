import assert from 'node:assert/strict';
import { documentIdFromLink, documentIdFromExport, currentDocument, sourceIdFromLink } from '../../frontend/studio/lib/document-links.ts';

const id = 'artifact_' + 'a'.repeat(20);
const thread = 'thread_' + 'b'.repeat(20);
const otherThread = 'thread_' + 'c'.repeat(20);
const origin = 'http://127.0.0.1:8766';
const path = `/api/studio/threads/${thread}/documents/${id}/export?format=html`;
assert.equal(documentIdFromLink(`document:${id}`), id);
assert.equal(documentIdFromLink(`#document:${id}`), id);
for (const invalid of [`document:${id}/extra`, `document:${id}?thread=${otherThread}`, 'document:../../private', 'https://example.org/document:' + id]) {
  assert.equal(documentIdFromLink(invalid), null);
}
assert.equal(documentIdFromLink(`#document/${thread}/${id}`, thread), id);
assert.equal(documentIdFromLink(`#document/${thread}/${id}`), null);
assert.equal(documentIdFromLink(`#document/${otherThread}/${id}`, thread), null);
assert.equal(documentIdFromLink(`#document/${thread}/${id}`, 'thread_short'), null);
for (const invalid of [`#document/${thread}/${id}/extra`, `#document//${id}`, `#document/${thread}/../${id}`]) {
  assert.equal(documentIdFromLink(invalid, thread), null);
}
assert.equal(documentIdFromExport(path, thread, origin), id);
assert.equal(documentIdFromExport(origin + path, thread, origin), id);
assert.equal(documentIdFromExport(path, otherThread, origin), null);
assert.equal(documentIdFromExport('https://example.org' + path, thread, origin), null);
assert.equal(documentIdFromExport('//example.org' + path, thread, origin), null);
assert.equal(documentIdFromExport('http://user:password@127.0.0.1:8766' + path, thread, origin), null);
assert.equal(documentIdFromExport(path + '#document', thread, origin), null);
assert.equal(documentIdFromExport(path, undefined, origin), null);
const sourceId = 's_' + 'a'.repeat(12);
assert.equal(sourceIdFromLink(`source:${sourceId}`), sourceId);
assert.equal(sourceIdFromLink(`#source:${sourceId}`), sourceId);
assert.equal(sourceIdFromLink(`#source/${thread}/${sourceId}`, thread), sourceId);
assert.equal(sourceIdFromLink(`#source/${thread}/${sourceId}`), null);
assert.equal(sourceIdFromLink(`#source/${otherThread}/${sourceId}`, thread), null);
for (const invalid of [`#source/${thread}/${sourceId}/extra`, `#source/${thread}/../${sourceId}`, `#source/${thread}/${id}`]) {
  assert.equal(sourceIdFromLink(invalid, thread), null);
}

const document = { id, kind: 'document', title: 'Saved plan' };
assert.equal(currentDocument(id, [document]), document);
assert.equal(currentDocument(id, []), undefined);
assert.equal(currentDocument(id, [{ ...document, kind: 'other' }]), undefined);
assert.equal(currentDocument('../' + id, [document]), undefined);
console.log('Document links: safe IDs, current-thread export scope, and existing-artifact lookup passed.');
