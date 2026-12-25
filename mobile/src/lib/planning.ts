import type { components } from "./generated/api";
import { localDate } from "./types";

export type Cadence = "once" | "weekly" | "fortnightly" | "monthly" | "yearly";
export type Planned = Required<components["schemas"]["PlannedInput"]> & {
  id: number;
};
export type PlannedDraft = Partial<Omit<Planned, "installments">> & {
  installments?: number | null;
};
export type Occurrence = {
  item_id: number;
  due_on: string;
  title: string;
  kind: "expense" | "income";
  category: string;
  amount_cents: number;
  cadence: Cadence;
  installment: number | null;
  installments: number | null;
  status: "open" | "paid" | "skipped";
  /** Settled by a recorded movement, without the person saying so. */
  automatic: boolean;
  entry_id: number | null;
  paid_cents: number | null;
  paid_on: string | null;
};
export type Calendar = {
  today: string;
  push_ready: boolean;
  results: Occurrence[];
};
export type Outlook = {
  as_of: string;
  until: string;
  days: number;
  basis: "income" | "month";
  available_cents: number;
  bills_cents: number;
  bills_count: number;
  overdue_count: number;
  goals_cents: number;
  spent_today_cents: number;
  daily_cents: number;
  today_left_cents: number;
  tomorrow_cents: number | null;
  short_cents: number;
  income: {
    item_id: number;
    title: string;
    due_on: string;
    amount_cents: number;
    late: boolean;
  } | null;
  expected_cents: number;
  expected_daily_cents: number | null;
  after_income: {
    from: string;
    until: string;
    amount_cents: number;
    daily_cents: number;
  } | null;
  pace: {
    daily_cents: number;
    ends_cents: number;
    window_days: number;
    runs_out_on: string | null;
  } | null;
  steps: { income: boolean; bills: boolean; goal: boolean; entries: boolean };
  guide_hidden: boolean;
};
export const CADENCES: { id: Cadence; label: string }[] = [
  { id: "monthly", label: "Todo mês" },
  { id: "once", label: "Só uma vez" },
  { id: "weekly", label: "Toda semana" },
  { id: "fortnightly", label: "A cada 14 dias" },
  { id: "yearly", label: "Todo ano" },
];

const iso = (date: Date) => date.toISOString().slice(0, 10);
const utc = (value: string) => new Date(value + "T00:00:00Z");
export const addDays = (value: string, days: number) =>
  iso(new Date(utc(value).getTime() + days * 86_400_000));
export const daysBetween = (from: string, to: string) =>
  Math.round((utc(to).getTime() - utc(from).getTime()) / 86_400_000);
const weekdays = [
  "domingo",
  "segunda",
  "terça",
  "quarta",
  "quinta",
  "sexta",
  "sábado",
];

/** "Hoje", "Amanhã", "Venceu há 3 dias" or "sexta, 08/01". */
export function dueTitle(date: string, today = localDate()) {
  const distance = daysBetween(today, date);
  if (distance === 0) return "Hoje";
  if (distance === 1) return "Amanhã";
  if (distance === -1) return "Venceu ontem";
  if (distance < 0) return `Venceu há ${-distance} dias`;
  return `${weekdays[utc(date).getUTCDay()]}, ${date.slice(8)}/${date.slice(5, 7)}`;
}
export const dayMonth = (date: string) =>
  `${date.slice(8)}/${date.slice(5, 7)}`;

/** Weeks from Sunday to Saturday; days of other months are null. */
export function monthGrid(month: string): (string | null)[][] {
  const first = utc(month + "-01");
  const size = new Date(
    Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0),
  ).getUTCDate();
  const cells: (string | null)[] = Array.from(
    { length: first.getUTCDay() },
    () => null,
  );
  for (let day = 1; day <= size; day += 1)
    cells.push(`${month}-${String(day).padStart(2, "0")}`);
  while (cells.length % 7) cells.push(null);
  return Array.from({ length: cells.length / 7 }, (_, i) =>
    cells.slice(i * 7, i * 7 + 7),
  );
}
/** The next time this day of the month arrives, today included. */
export function nextMonthDay(day: number, today = localDate()) {
  const at = (step: number) => {
    const base = utc(today.slice(0, 8) + "01");
    const year = base.getUTCFullYear();
    const month = base.getUTCMonth() + step;
    const last = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
    return iso(new Date(Date.UTC(year, month, Math.min(day, last))));
  };
  return at(0) >= today ? at(0) : at(1);
}
