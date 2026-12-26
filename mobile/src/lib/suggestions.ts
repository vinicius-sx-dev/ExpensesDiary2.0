import { api } from "./api";

export type Suggestion = {
  strategy: string;
  label: string;
  title: string;
  body: string;
  discreet_body: string;
  average_cents: number;
  saving_cents: number;
  monthly_saving_cents: number;
  times_per_month: number;
  days_earlier: number | null;
  confirmed: boolean;
  alert_at: string | null;
  alternative: {
    name: string;
    consumed_cents: number;
    low_cents?: number;
    high_cents?: number;
    portions?: number;
    minutes?: number;
    steps: string;
    allergens?: string;
    note?: string;
    ingredients?: {
      name: string;
      quantity: number | string;
      unit: string;
      consumed_cents: number;
    }[];
  };
};
export type Suggestions = {
  results: Suggestion[];
  push_ready: boolean;
  estimate_reference: string;
  sources: { name: string; url: string }[];
};
export const loadSuggestions = () => api<Suggestions>("/advisor/suggestions");
