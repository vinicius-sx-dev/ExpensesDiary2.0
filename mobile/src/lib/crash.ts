import Constants from "expo-constants";
import { Platform } from "react-native";
import { framesOf } from "./frames";

const BASE = (process.env.EXPO_PUBLIC_API_URL || "").trim().replace(/\/+$/, "");
const screens = ["auth", "home", "ledger", "plans", "reports", "advisor"];
const sent = new Set<string>();
let screen = "auth";
export const visiting = (name: string) => {
  screen = screens.includes(name) ? name : "other";
};

/** Sends where the code broke. No message, account, device or value goes along. */
export function reportFailure(cause: unknown, fatal = false) {
  if (__DEV__ || !BASE.startsWith("https://")) return;
  const error = cause instanceof Error ? cause : null;
  const frames = framesOf(error?.stack);
  const name = error?.name ?? "Error";
  const key = [name, ...frames.slice(0, 3)].join("|");
  if (!frames.length || sent.has(key) || sent.size >= 5) return;
  sent.add(key);
  void fetch(BASE + "/client-errors", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      platform: Platform.OS,
      app_version: Constants.expoConfig?.version ?? "0.0.0",
      name: name.slice(0, 60),
      screen,
      fatal,
      frames,
    }),
  }).catch(() => {});
}

type Handler = (error: unknown, fatal?: boolean) => void;
type Native = {
  getGlobalHandler: () => Handler;
  setGlobalHandler: (h: Handler) => void;
};
export function watchFailures() {
  const native = (globalThis as { ErrorUtils?: Native }).ErrorUtils;
  if (Platform.OS !== "web" && native) {
    const before = native.getGlobalHandler();
    native.setGlobalHandler((error, fatal) => {
      reportFailure(error, fatal);
      before(error, fatal);
    });
  } else if (typeof window !== "undefined" && window.addEventListener) {
    window.addEventListener("error", (e) => reportFailure(e.error, true));
  }
}
