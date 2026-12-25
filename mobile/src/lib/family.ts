import { useCached } from "./cache";
import { localDate } from "./types";

export type Guardian = {
  name: string;
  since: number;
  bank_allowed: boolean;
  sees: string[];
  blocked: string[];
  events: { at: number; action: string }[];
};
export type Me = {
  state: "ok" | "birth_required" | "guardian_required" | "account_paused";
  minor: boolean;
  minors_available: boolean;
  guardian: Guardian | null;
  invite: { email: string; expires_at: number } | null;
};
export type Invitation = {
  minor_id: number;
  name: string;
  age: number;
  sees: string[];
  blocked: string[];
  version: string;
};
export type Minor = {
  minor_id: number;
  name: string;
  paused: boolean;
  bank_allowed: boolean;
  since: number;
  summary: {
    month: string;
    income_cents: number;
    expense_cents: number;
    available_cents: number;
    goals: {
      title: string;
      target_cents: number | null;
      saved_cents: number;
    }[];
  };
};

export const useFamily = () => useCached<Me>("/family/me", 3_600_000);
/** Screens blocked by the server for minors are not offered to them. */
export const useMinor = () => !!useFamily().data?.minor;

export const actions: Record<string, string> = {
  authorized: "Autorizou sua conta",
  authorized_with_bank: "Autorizou sua conta e a conexão com banco",
  paused: "Pausou sua conta",
  resumed: "Liberou sua conta de novo",
  bank_allowed: "Liberou a conexão com banco",
  bank_revoked: "Retirou a conexão com banco",
  exported: "Baixou uma cópia dos seus dados",
};
export const day = (seconds: number) =>
  localDate(new Date(seconds * 1000))
    .split("-")
    .reverse()
    .join("/");
