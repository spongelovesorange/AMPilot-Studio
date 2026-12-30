/** Drafts belong to the signed-in account, including drafts for a new project. */
let namespace = 'ampilot.account.signed-out.';
let generation = 0;
let persistent = false;
export function selectAccountStorage(id: string, local = false) {
  const next = `ampilot.account.${id}.`;
  if (next === namespace && persistent === local) return;
  persistent = local;
  try { for (const key of Object.keys(sessionStorage)) if (key.startsWith('ampilot.account.') && !key.startsWith(next)) sessionStorage.removeItem(key); } catch { /* Disabled storage. */ }
  namespace = next; generation++;
}
export function accountStorage() {
  const prefix = namespace, owner = generation;
  const local = persistent;
  const storage = () => local ? globalThis.localStorage : globalThis.sessionStorage;
  return {
    getItem(key: string) { try { return owner === generation ? storage().getItem(prefix + key) : null; } catch { return null; } },
    setItem(key: string, value: string) { try { if (owner === generation) storage().setItem(prefix + key, value); } catch { /* Server saving remains available. */ } },
    removeItem(key: string) { try { if (owner === generation) storage().removeItem(prefix + key); } catch { /* Disabled storage. */ } },
  };
}
