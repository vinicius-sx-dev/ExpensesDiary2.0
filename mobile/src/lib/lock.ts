import { useEffect } from "react";
import { AppState, Platform } from "react-native";
import * as Local from "expo-local-authentication";
import * as Capture from "expo-screen-capture";
import { create } from "zustand";
import { useLook } from "./look";

/** Android and iOS ask for finger or face, and accept the phone's own password. */
export const lockSupported = true;

export async function canLock() {
  return (await Local.getEnrolledLevelAsync()) !== Local.SecurityLevel.NONE;
}

let asking: Promise<boolean> | null = null;
export function confirmOwner(reason: string) {
  asking ??= Local.authenticateAsync({
    promptMessage: reason,
    cancelLabel: "Cancelar",
    fallbackLabel: "Usar a senha do aparelho",
    disableDeviceFallback: false,
  })
    .then((result) => result.success)
    .catch(() => false)
    .finally(() => {
      asking = null;
      leftAt = null;
    });
  return asking;
}

type State = { closed: boolean; close: () => void; open: () => void };
export const useLock = create<State>((set) => ({
  closed: false,
  close: () => set({ closed: true }),
  open: () => set({ closed: false }),
}));

let leftAt: number | null = null;
let outside = 0;
const OUTSIDE_LIMIT = 5 * 60_000;
/** Camera, files and sharing leave the app for a moment. That is not leaving the phone. */
export async function stepOutside<T>(work: () => Promise<T>): Promise<T> {
  outside += 1;
  try {
    return await work();
  } finally {
    // The app may return to the front just after the answer.
    setTimeout(() => {
      outside -= 1;
    }, 1000);
  }
}

let atTheBank = 0;
const BANK_LIMIT = 15 * 60_000;
/** The bank opens its own app or page and may ask for codes: closing here would lose the connection. */
export function holdForBank() {
  atTheBank += 1;
  let held = true;
  return () => {
    if (held)
      setTimeout(() => {
        atTheBank -= 1;
      }, 1000);
    held = false;
  };
}

export function watchLock() {
  const listener = AppState.addEventListener("change", (state) => {
    if (asking) return;
    const { lock, lockAfter } = useLook.getState();
    if (state === "background") {
      leftAt = Date.now();
      if (lock && !lockAfter && !outside && !atTheBank)
        useLock.getState().close();
    } else if (state === "active" && leftAt !== null) {
      const away = Date.now() - leftAt;
      leftAt = null;
      const limit = Math.max(
        lockAfter * 1000,
        outside ? OUTSIDE_LIMIT : 0,
        atTheBank ? BANK_LIMIT : 0,
      );
      // A clock set backwards also closes.
      if (lock && (away < 0 || away >= limit)) useLock.getState().close();
    }
  });
  return () => listener.remove();
}

/** Hides the content in the list of recent apps. On Android this also blocks screenshots. */
export function useShield() {
  const shield = useLook((s) => s.shield);
  useEffect(() => {
    if (!shield) return;
    const ios = Platform.OS === "ios";
    void (
      ios
        ? Capture.enableAppSwitcherProtectionAsync()
        : Capture.preventScreenCaptureAsync("app")
    ).catch(() => {});
    return () => {
      void (
        ios
          ? Capture.disableAppSwitcherProtectionAsync()
          : Capture.allowScreenCaptureAsync("app")
      ).catch(() => {});
    };
  }, [shield]);
}
