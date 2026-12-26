import type { components } from "./generated/api";
export type Category = {
  id: string;
  label: string;
  group: string;
  kind: "income" | "expense";
};
export type Account = {
  id: number | null;
  label: string;
  available_cents: number;
  opening_cents?: number;
  opening_date?: string;
  archived?: boolean;
  version?: number;
};
export type Entry = {
  account_id?: number | null;
  context?: {
    merchant?: string;
    address?: string;
    occurred_at?: string;
    niche?: string;
    unplanned?: boolean;
  };
  id: number;
  request_id: string;
  kind: "income" | "expense";
  category: string;
  amount_cents: number;
  on_date: string;
  description: string;
  essential_reviewed?: boolean;
  essential: boolean;
  payment_method: string;
};
export type Movement =
  | Entry
  | (Omit<Entry, "kind"> & {
      kind:
        | "contribution"
        | "refund"
        | "transfer"
        | "withdrawal"
        | "transfer_reversal"
        | "refund_reversal";
      goal_id?: number;
    });
export type MovementPage = { items: Movement[]; next_cursor: string | null };
export type Budget = {
  id: number;
  month: string;
  category: string;
  limit_cents: number;
};
export type Goal = {
  planned_monthly_cents?: number;
  contribution_day?: number;
  id: number;
  title: string;
  motivation: string;
  target_cents: number | null;
  deadline: string | null;
  saved_cents?: number | null;
};
export type Contribution = {
  id: number;
  goal_id: number;
  request_id: string;
  amount_cents: number;
  on_date: string;
};
export type Report = {
  insight?: Insight;
  available_cents?: number;
  reserved_total_cents?: number;
  recorded_total_cents?: number;
  week_start: string;
  week_end: string;
  partial: boolean;
  income_cents: number;
  expense_cents: number;
  net_cents: number;
  reserved_cents: number;
  contributed_week_cents?: number;
  withdrawn_week_cents?: number;
  net_reserved_week_cents?: number;
  withdrawn_cents?: number;
  unreserved_flow_cents: number;
  required_weekly_cents: number;
  goal_gap_cents: number;
  note: string;
  income_categories?: { category: string; amount_cents: number }[];
  daily?: { date: string; income_cents: number; expense_cents: number }[];
  categories: {
    category: string;
    amount_cents: number;
    essential_cents?: number;
  }[];
  budgets: (Budget & {
    spent_cents: number;
    remaining_cents: number;
    status: string;
  })[];
  goals: (Goal & {
    target_cents: number;
    deadline: string;
    saved_cents: number;
    remaining_cents: number;
    required_weekly_cents: number;
    projection?: {
      periods_until_deadline: number;
      monthly_required_cents: number | null;
      monthly_planned_cents: number;
      estimated_completion_date: string | null;
      shortfall_at_deadline_cents: number;
    };
    status: string;
  })[];
};
export type Insight = components["schemas"]["Insight"];
const real = new Intl.NumberFormat("pt-BR", {
  style: "currency",
  currency: "BRL",
});
let veiled = false;
/** While true, every amount on screen becomes dots. */
export const setVeiled = (value: boolean) => {
  veiled = value;
};
export const isVeiled = () => veiled;
/** For files the person asked for: they always carry the amounts. */
export const plainMoney = (cents: number) => real.format(cents / 100);
export const money = (cents: number) =>
  veiled ? "R$ ••••" : plainMoney(cents);
/** Sentences written by the server already carry amounts. */
export const veil = (text: string) =>
  veiled ? text.replace(/R\$\s?[\d.]+(?:,\d{2})?/g, "R$ ••••") : text;
export const localDate = (instant = new Date()) =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "America/Sao_Paulo" }).format(
    instant,
  );
export const month = (instant = new Date()) =>
  localDate(instant).slice(0, 7) + "-01";
export function cents(text: string): number {
  if (!/^\d{1,9}([,.]\d{1,2})?$/.test(text.trim()))
    throw new Error("Informe um valor como 125,50, sem separador de milhar.");
  const [whole, fraction = ""] = text.trim().replace(",", ".").split(".");
  const result = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
  if (!Number.isSafeInteger(result) || result <= 0 || result > 10_000_000_000)
    throw new Error("Informe um valor positivo dentro do limite.");
  return result;
}
export const inputMoney = (value: number) =>
  (value / 100).toFixed(2).replace(".", ",");
export function isoDate(text: string): string {
  if (
    !/^\d{4}-\d{2}-\d{2}$/.test(text) ||
    !Number.isFinite(Date.parse(text)) ||
    new Date(text).toISOString().slice(0, 10) !== text
  )
    throw new Error("Use uma data válida, como 25/12/2026.");
  return text;
}

/** Full years on the given day. Both dates are AAAA-MM-DD. */
export function ageOn(birth: string, today = localDate()) {
  const years = Number(today.slice(0, 4)) - Number(birth.slice(0, 4));
  return today.slice(5) < birth.slice(5) ? years - 1 : years;
}
/** 123.456.789-09 while typing. */
export const maskCpf = (text: string) =>
  text
    .replace(/\D/g, "")
    .slice(0, 11)
    .replace(/(\d{3})(\d)/, "$1.$2")
    .replace(/(\d{3})\.(\d{3})(\d)/, "$1.$2.$3")
    .replace(/(\d{3})(\d{1,2})$/, "$1-$2");
