import { create } from "zustand";
import { useAuth } from "./auth";

/** What the server still needs before this account can be used. */
export const gates = [
  "birth_required",
  "guardian_required",
  "account_paused",
] as const;
export type GateCode = (typeof gates)[number];
export const isGate = (code: string): code is GateCode =>
  (gates as readonly string[]).includes(code);

export const useGate = create<{ code: GateCode | null }>(() => ({
  code: null,
}));
useAuth.subscribe((state, before) => {
  if (state.generation !== before.generation) useGate.setState({ code: null });
});
