import { create } from "zustand";
import { api } from "../lib/api";
import type { Outlook } from "../lib/planning";
import { useAuth } from "./auth";
import {
  Account,
  Category,
  Movement,
  MovementPage,
  Goal,
  Budget,
  Report,
  month,
} from "../lib/types";

type Data = {
  accounts: Account[];
  categories: Category[];
  entries: Movement[];
  goals: Goal[];
  budgets: Budget[];
  report: Report | null;
  outlook: Outlook | null;
  more: boolean;
  cursor: string | null;
};
export type Part =
  | "accounts"
  | "categories"
  | "entries"
  | "goals"
  | "budgets"
  | "report"
  | "outlook";
type State = Data & {
  loading: boolean;
  paging: boolean;
  error: string | null;
  loadedAt: number;
  /** Without arguments updates everything. Categories never change while signed in. */
  load: (...parts: Part[]) => Promise<void>;
  loadMore: () => Promise<void>;
  reset: () => void;
};

const loaders: Record<Part, () => Promise<Partial<Data>>> = {
  categories: async () => ({
    categories: await api<Category[]>("/categories"),
  }),
  entries: async () => {
    const page = await api<MovementPage>("/movements/page");
    return {
      entries: page.items,
      cursor: page.next_cursor,
      more: Boolean(page.next_cursor),
    };
  },
  goals: async () => ({
    goals: (await api<{ items: Goal[] }>("/goals/page?limit=100")).items,
  }),
  budgets: async () => ({
    budgets: await api<Budget[]>("/budgets?month=" + month()),
  }),
  report: async () => ({ report: await api<Report>("/reports/weekly") }),
  outlook: async () => {
    const outlook = await api<Outlook>("/outlook");
    return outlook?.steps ? { outlook } : {};
  },
  accounts: async () => {
    const accounts = await api<Account[]>("/accounts?include_archived=true");
    return Array.isArray(accounts) ? { accounts } : {};
  },
};
/** What a new, changed or removed movement affects. */
export const MOVEMENT: Part[] = ["entries", "report", "accounts", "outlook"];

const empty = {
  accounts: [],
  categories: [],
  entries: [],
  goals: [],
  budgets: [],
  report: null,
  outlook: null,
  loading: false,
  paging: false,
  error: null,
  loadedAt: 0,
  more: false,
  cursor: null,
};
const versions = {} as Record<Part, number>;
let running = 0;

export const useFinance = create<State>((set, get) => ({
  ...empty,
  reset: () => {
    running = 0;
    set(empty);
  },
  load: async (...asked) => {
    const full = !asked.length;
    const parts = full
      ? (Object.keys(loaders) as Part[]).filter(
          (part) => part !== "categories" || !get().categories.length,
        )
      : asked;
    const generation = useAuth.getState().generation;
    const alive = () => useAuth.getState().generation === generation;
    const failures: Part[] = [];
    if (full) {
      running += 1;
      set({ loading: true });
    }
    // Each part appears as soon as it arrives, without waiting for the slowest one.
    await Promise.all(
      parts.map(async (part) => {
        const version = (versions[part] = (versions[part] ?? 0) + 1);
        try {
          const value = await loaders[part]();
          if (alive() && versions[part] === version) set(value);
        } catch {
          failures.push(part);
        }
      }),
    );
    if (!alive()) return;
    if (full) running = Math.max(0, running - 1);
    set({
      ...(full ? { loading: running > 0, loadedAt: Date.now() } : {}),
      error: failures.length
        ? "Alguns dados não puderam ser atualizados. Tente atualizar novamente."
        : full
          ? null
          : get().error,
    });
  },
  loadMore: async () => {
    const cursor = get().cursor;
    if (get().paging || !cursor) return;
    const generation = useAuth.getState().generation;
    const version = versions.entries;
    const valid = () =>
      useAuth.getState().generation === generation &&
      versions.entries === version;
    set({ paging: true });
    try {
      const next = await api<MovementPage>(
        "/movements/page?cursor=" + encodeURIComponent(cursor),
      );
      if (valid())
        set({
          entries: [...get().entries, ...next.items],
          more: Boolean(next.next_cursor),
          cursor: next.next_cursor,
        });
    } catch (e) {
      if (valid())
        set({ error: e instanceof Error ? e.message : "Erro ao carregar" });
    } finally {
      if (useAuth.getState().generation === generation) set({ paging: false });
    }
  },
}));
useAuth.subscribe((state, prev) => {
  if (state.generation !== prev.generation) useFinance.getState().reset();
});
