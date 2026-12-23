import { useCallback, useEffect, useSyncExternalStore } from "react";
import { api, onWrite } from "./api";
import { useAuth } from "../stores/auth";

/**
 * Answers already on the phone appear at once and are refreshed only when old.
 * Memory only: financial data is never written to the disk.
 */
type Slot = {
  data: unknown;
  error: string | null;
  at: number;
  pending: Promise<void> | null;
};
const empty: Slot = { data: undefined, error: null, at: 0, pending: null };
const slots = new Map<string, Slot>();
const listeners = new Set<() => void>();
let version = 0;

function put(path: string, slot: Slot) {
  slots.set(path, slot);
  for (const listener of listeners) listener();
}
export function expire(prefix = "") {
  version += 1;
  for (const [path, slot] of slots)
    if (path.startsWith(prefix)) slots.set(path, { ...slot, at: 0 });
}
onWrite(() => expire());
useAuth.subscribe((state, before) => {
  if (state.generation === before.generation) return;
  version += 1;
  slots.clear();
  for (const listener of listeners) listener();
});

export function fetchCached(path: string, maxAge: number): Promise<void> {
  const slot = slots.get(path) ?? empty;
  if (slot.pending) return slot.pending;
  if (slot.at && Date.now() - slot.at < maxAge) return Promise.resolve();
  const generation = useAuth.getState().generation;
  const started = version;
  const current = () => useAuth.getState().generation === generation;
  const pending = api(path).then(
    (data) => {
      // A change made meanwhile leaves this answer visible, but already old.
      if (current())
        put(path, {
          data,
          error: null,
          at: version === started ? Date.now() : 0,
          pending: null,
        });
    },
    (cause: Error) => {
      if (current())
        put(path, {
          ...(slots.get(path) ?? empty),
          error: cause.message,
          at: 0,
          pending: null,
        });
    },
  );
  put(path, { ...slot, pending });
  return pending;
}

export function useCached<T>(path: string, maxAge = 60_000) {
  const slot = useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => slots.get(path) ?? empty,
    () => empty,
  );
  useEffect(() => {
    void fetchCached(path, maxAge);
  }, [path, maxAge]);
  const reload = useCallback(async () => {
    await slots.get(path)?.pending;
    await fetchCached(path, 0);
  }, [path]);
  return { data: slot.data as T | undefined, error: slot.error, reload };
}
