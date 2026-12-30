/** IndexedDB owns guest history; the server holds only an expiring execution cache. */
const nativeFetch = window.fetch.bind(window);
let guestId = '', etag = '', booting: Promise<void> | undefined;
let saving: Promise<void> | undefined, saveAgain = false;
let database: Promise<IDBDatabase> | undefined;
const headers = { 'X-AMPilot-Client': 'studio' };
function db() {
  return database ||= new Promise((resolve, reject) => {
    const request = indexedDB.open('ampilot-local-research', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('workspaces');
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(new Error('Browser storage is unavailable. Enable site storage to keep your research.'));
  });
}
async function read(id: string): Promise<Blob | undefined> {
  const database = await db();
  return new Promise((resolve, reject) => {
    const request = database.transaction('workspaces').objectStore('workspaces').get(id);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}
async function write(id: string, data: Blob) {
  const database = await db();
  await new Promise<void>((resolve, reject) => {
    const transaction = database.transaction('workspaces', 'readwrite');
    transaction.objectStore('workspaces').put(data, id);
    transaction.oncomplete = () => resolve();
    transaction.onabort = transaction.onerror = () => reject(new Error('Research could not be saved in this browser. Free storage space and keep this page open.'));
  });
}
function notice(error: unknown) {
  window.dispatchEvent(new CustomEvent('ampilot-local-save-error', { detail: error instanceof Error ? error.message : String(error) }));
}
async function checked(response: Response) {
  if (!response.ok) {
    let message = 'Could not restore local research. Keep this page open and retry.';
    try { message = (await response.json()).detail || message; } catch { /* upstream error */ }
    throw new Error(message);
  }
  return response;
}
async function bootstrap() {
  const response = await checked(await nativeFetch('/api/auth/guest', {method: 'POST', headers}));
  const session = await response.json();
  guestId = session.user.id;
  // Verify storage works before allowing anyone to begin research.
  await write('__storage-probe__', new Blob());
  if (!session.exists) {
    const saved = await read(guestId);
    await checked(await nativeFetch('/api/auth/guest/restore', {method: 'POST', headers, body: saved}));
    etag = '';
  }
}
function ready() {
  if (!booting) booting = (navigator.locks ? navigator.locks.request('ampilot-guest-open', bootstrap) : bootstrap()).then(() => undefined).finally(() => { booting = undefined; });
  return booting;
}
export async function saveGuestWorkspace() {
  if (!guestId) return;
  if (saving) { saveAgain = true; return saving; }
  const save = async () => {
    const response = await nativeFetch('/api/auth/guest/checkpoint', {headers: etag ? {'If-None-Match': etag} : {}, cache: 'no-store'});
    if (response.status === 304) return;
    if (response.status === 410) { await ready(); return; }
    await checked(response);
    await write(guestId, await response.blob());
    etag = response.headers.get('ETag') || '';
    window.dispatchEvent(new Event('ampilot-local-save-ok'));
  };
  saving = (async () => {
    do {
      saveAgain = false;
      try {
        if (navigator.locks) await navigator.locks.request('ampilot-local-checkpoint', save);
        else await save();
      } catch (error) { notice(error); break; }
    } while (saveAgain);
  })().finally(() => { saving = undefined; });
  return saving;
}
let installed = false;
export async function prepareGuestWorkspace() {
  await ready();
  if (!installed) {
    installed = true;
    window.addEventListener('beforeunload', event => { if (saving) { event.preventDefault(); event.returnValue = ''; } });
    window.fetch = async (input, init) => {
      const url = new URL(typeof input === 'string' ? input : input instanceof URL ? input.href : input.url, location.href);
      const workspace = url.origin === location.origin && url.pathname.startsWith('/api/studio/');
      let response = await nativeFetch(input, init);
      if (workspace && response.status === 410) {
        await ready();
        response = await nativeFetch(input, init);
      }
      // A checkpoint may keep coalescing updates throughout a live turn. Its
      // duration must not hold the already-acknowledged send/stop response and
      // leave the next question disabled. Storage failures still raise notice(),
      // and the unload guard remains active until the checkpoint is persisted.
      if (workspace && response.ok && (init?.method || 'GET') !== 'GET') void saveGuestWorkspace();
      return response;
    };
    setInterval(() => { void saveGuestWorkspace(); }, 3000);
    document.addEventListener('visibilitychange', () => { if (document.hidden) void saveGuestWorkspace(); });
  }
  // Storage was verified by bootstrap(). A live turn in another tab can keep
  // checkpointing continuously; opening this workspace must not wait for that
  // queue to become idle. The unload guard and save-error notice still apply.
  void saveGuestWorkspace();
}
