import { create } from "zustand";
import { api } from "../lib/api";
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

type State = {
  accounts: Account[];
  categories: Category[];
  entries: Movement[];
  goals: Goal[];
  budgets: Budget[];
  report: Report | null;
  loading: boolean;
  error: string | null;
  load: () => Promise<void>;
  loadMore: () => Promise<void>;
  more: boolean;
  cursor: string | null;
  reset: () => void;
};
const empty = {
  accounts: [],
  categories: [],
  entries: [],
  goals: [],
  budgets: [],
  report: null,
  loading: false,
  error: null,
  more: false,
  cursor: null,
};
let requestVersion = 0;

export const useFinance = create<State>((set, get) => ({
  ...empty,
  reset: () => set(empty),
  load: async () => {
    const generation = useAuth.getState().generation;
    const version = ++requestVersion;
    set({ loading: true, error: null });
    try {
      const [categories, entries, goals, budgets, report, accounts] =
        await Promise.allSettled([
          api<Category[]>("/categories"),
          api<MovementPage>("/movements/page"),
          api<{ items: Goal[] }>("/goals/page?limit=100").then(
            (page) => page.items,
          ),
          api<Budget[]>("/budgets?month=" + month()),
          api<Report>("/reports/weekly"),
          api<Account[]>("/accounts?include_archived=true"),
        ]);
      if (
        useAuth.getState().generation === generation &&
        version === requestVersion
      )
        set({
          accounts:
            accounts.status === "fulfilled" && Array.isArray(accounts.value)
              ? accounts.value
              : get().accounts,
          categories:
            categories.status === "fulfilled"
              ? categories.value
              : get().categories,
          entries:
            entries.status === "fulfilled"
              ? entries.value.items
              : get().entries,
          goals: goals.status === "fulfilled" ? goals.value : get().goals,
          budgets:
            budgets.status === "fulfilled" ? budgets.value : get().budgets,
          report: report.status === "fulfilled" ? report.value : get().report,
          more:
            entries.status === "fulfilled"
              ? Boolean(entries.value.next_cursor)
              : get().more,
          cursor:
            entries.status === "fulfilled"
              ? entries.value.next_cursor
              : get().cursor,
          error: [categories, entries, goals, budgets, report, accounts].some(
            (r) => r.status === "rejected",
          )
            ? "Alguns dados não puderam ser atualizados. Tente atualizar novamente."
            : null,
        });
    } catch (e) {
      if (
        useAuth.getState().generation === generation &&
        version === requestVersion
      )
        set({ error: e instanceof Error ? e.message : "Erro ao atualizar" });
    } finally {
      if (
        useAuth.getState().generation === generation &&
        version === requestVersion
      )
        set({ loading: false });
    }
  },
  loadMore: async () => {
    const cursor = get().cursor;
    if (get().loading || !cursor) return;
    const generation = useAuth.getState().generation;
    const version = ++requestVersion;
    set({ loading: true });
    try {
      const next = await api<MovementPage>(
        "/movements/page?cursor=" + encodeURIComponent(cursor),
      );
      if (
        useAuth.getState().generation === generation &&
        version === requestVersion
      )
        set({
          entries: [...get().entries, ...next.items],
          more: Boolean(next.next_cursor),
          cursor: next.next_cursor,
        });
    } catch (e) {
      if (
        useAuth.getState().generation === generation &&
        version === requestVersion
      )
        set({ error: e instanceof Error ? e.message : "Erro ao carregar" });
    } finally {
      if (
        useAuth.getState().generation === generation &&
        version === requestVersion
      )
        set({ loading: false });
    }
  },
}));
useAuth.subscribe((state, prev) => {
  if (state.generation !== prev.generation) useFinance.getState().reset();
});
