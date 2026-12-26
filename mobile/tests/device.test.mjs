import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';
import { create } from 'zustand';

function moduleAt(path, imports, globals = {}) {
  const code = ts.transpileModule(fs.readFileSync(new URL(path, import.meta.url), 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const exports = {};
  vm.runInNewContext(code, { exports, require: name => {
    if (!(name in imports)) throw Error(`Unexpected import ${name}`);
    return imports[name];
  }, setTimeout: (fn) => setImmediate(fn), clearTimeout, Date, Intl, ...globals });
  return exports;
}
const phone = (store) => moduleAt('../src/lib/session.ts', {
  'expo-crypto': { randomUUID: () => 'generated-id' },
  'expo-secure-store': { AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY: 1, ...store },
  'react-native': { Platform: { OS: 'android' } },
});
const authWith = (session) => moduleAt('../src/stores/auth.ts', { zustand: { create }, '../lib/session': session });

test('a busy keystore is tried again and the device identity does not change', async () => {
  let failures = 2;
  const saved = { device: 'saved-id' };
  const { deviceId } = phone({ getItemAsync: async (key) => {
    if (failures-- > 0) throw Error('busy');
    return saved[key] ?? null;
  }, setItemAsync: async () => { throw Error('must not create another identity'); } });
  assert.equal(await deviceId(), 'saved-id');
});

test('a failure to read the identity is not remembered', async () => {
  let broken = true;
  const { deviceId } = phone({ getItemAsync: async () => { if (broken) throw Error('locked'); return 'saved-id'; } });
  await assert.rejects(deviceId());
  broken = false;
  assert.equal(await deviceId(), 'saved-id');
});

test('an unreadable session is locked, not logged out, and opens on the next try', async () => {
  let broken = true;
  const removed = [];
  const { useAuth } = authWith(phone({
    getItemAsync: async () => { if (broken) throw Error('locked'); return 'refresh-token'; },
    deleteItemAsync: async (key) => removed.push(key), setItemAsync: async () => {},
  }));
  await useAuth.getState().hydrate();
  assert.equal(useAuth.getState().locked, true);
  assert.deepEqual(removed, []);
  broken = false;
  await useAuth.getState().hydrate();
  assert.equal(useAuth.getState().locked, false);
  assert.equal(useAuth.getState().refresh, 'refresh-token');
});

test('new tokens are used even when the phone cannot save them', async () => {
  const { useAuth } = authWith(phone({ getItemAsync: async () => null, setItemAsync: async () => { throw Error('full'); } }));
  await useAuth.getState().setTokens('access', 'refresh');
  assert.equal(useAuth.getState().access, 'access');
});

test('losing the connection keeps the session', async () => {
  const state = authWith({ vault: { get: async () => null, set: async () => {}, remove: async () => {} }, patiently: (w) => w() });
  for (const answer of [() => { throw Error('offline'); }, () => ({ ok: false, status: 503, text: async () => '{}', headers: new Headers() })]) {
    state.useAuth.setState({ access: null, refresh: 'token' });
    const { api } = moduleAt('../src/lib/api.ts', { './session': { deviceId: async () => 'd' }, './deviceName': { deviceName: () => 't' }, '../stores/gate': { isGate: () => false }, '../stores/auth': state },
      { process: { env: {} }, __DEV__: true, AbortController, fetch: async () => answer() });
    await assert.rejects(api('/auth/me'));
    assert.equal(state.useAuth.getState().refresh, 'token');
  }
});

function cacheWith(api) {
  let written;
  const state = authWith({ vault: { get: async () => null, set: async () => {}, remove: async () => {} }, patiently: (w) => w() });
  let read;
  const module = moduleAt('../src/lib/cache.ts', {
    react: { useCallback: (f) => f, useEffect: () => {}, useSyncExternalStore: (_, get) => { read = get; return get(); } },
    './api': { api, onWrite: (f) => { written = f; } }, '../stores/auth': state,
  });
  return { ...module, write: () => written(), value: (path) => { module.useCached(path); return read().data; }, state };
}

test('fresh answers are reused, changes make them old, logout erases them', async () => {
  let calls = 0;
  const cache = cacheWith(async () => ++calls);
  await Promise.all([cache.fetchCached('/a', 60000), cache.fetchCached('/a', 60000)]);
  await cache.fetchCached('/a', 60000);
  assert.equal(calls, 1);
  cache.write();
  assert.equal(cache.value('/a'), 1); // Still on screen while the new one arrives.
  await cache.fetchCached('/a', 60000);
  assert.equal(calls, 2);
  await cache.state.useAuth.getState().clear();
  assert.equal(cache.value('/a'), undefined);
});

test('an answer from before a change or a logout is never taken as new', async () => {
  let release;
  let calls = 0;
  const cache = cacheWith(() => { calls += 1; return new Promise((r) => { release = r; }); });
  let pending = cache.fetchCached('/a', 60000);
  cache.write();
  release('old');
  await pending;
  pending = cache.fetchCached('/a', 60000);
  assert.equal(calls, 2);
  await cache.state.useAuth.getState().clear();
  release('from another person');
  await pending;
  assert.equal(cache.value('/a'), undefined);
});

test('day titles and dates read like a diary', () => {
  const { dayTitle, monthTitle, shortDate, percentText } = moduleAt('../src/lib/days.ts', { './types': { localDate: () => '2026-03-01' } });
  assert.equal(dayTitle('2026-03-01'), 'Hoje');
  assert.equal(dayTitle('2026-02-28'), 'Ontem');
  assert.equal(dayTitle('2026-01-05'), '5 de janeiro');
  assert.equal(dayTitle('2025-12-31'), '31 de dezembro de 2025');
  assert.equal(monthTitle('2026-12'), 'dezembro de 2026');
  assert.equal(shortDate('2026-12-23'), '23/12/2026');
  assert.equal(percentText(1, 3), '33,3%');
});
