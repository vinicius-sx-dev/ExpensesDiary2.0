import { create } from "zustand";
import { patiently, vault } from "../lib/session";

let storageQueue: Promise<void> = Promise.resolve();
function serialize(work: () => Promise<void>) {
  const next = storageQueue.then(work, work);
  storageQueue = next.catch(() => {});
  return next;
}
type State = {
  access: string | null;
  refresh: string | null;
  ready: boolean;
  /** The saved session exists but could not be read. It is not a logout. */
  locked: boolean;
  generation: number;
  setTokens: (a: string, r: string) => Promise<void>;
  clear: () => Promise<void>;
  hydrate: () => Promise<void>;
};
export const useAuth = create<State>((set, get) => ({
  access: null,
  refresh: null,
  ready: false,
  locked: false,
  generation: 0,
  setTokens: async (access, refresh) => {
    const generation = get().generation;
    await serialize(async () => {
      if (get().generation !== generation) return;
      // The server already replaced the old token: use the new one even if saving fails.
      set({ access, refresh, ready: true, locked: false });
      await patiently(() => vault.set("refresh", refresh)).catch(() => {});
    });
  },
  clear: async () => {
    set({
      access: null,
      refresh: null,
      ready: true,
      locked: false,
      generation: get().generation + 1,
    });
    await serialize(() => vault.remove("refresh"));
  },
  hydrate: async () => {
    const generation = get().generation;
    set({ ready: false, locked: false });
    try {
      const refresh = await patiently(() => vault.get("refresh"));
      if (get().generation === generation) set({ refresh, ready: true });
    } catch {
      if (get().generation === generation) set({ locked: true, ready: true });
    }
  },
}));
