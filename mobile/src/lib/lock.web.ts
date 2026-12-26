import { create } from "zustand";

/** The browser session lives only in memory, so there is nothing to lock. */
export const lockSupported = false;
export const canLock = async () => false;
export async function confirmOwner(reason: string) {
  return !reason;
}
type State = { closed: boolean; close: () => void; open: () => void };
export const useLock = create<State>(() => ({
  closed: false,
  close: () => {},
  open: () => {},
}));
export const stepOutside = <T>(work: () => Promise<T>) => work();
export const holdForBank = () => () => {};
export const watchLock = () => () => {};
export function useShield() {}
