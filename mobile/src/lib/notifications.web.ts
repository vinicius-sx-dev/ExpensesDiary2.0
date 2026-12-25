import type { Suggestions } from "./suggestions";

/** Reminders exist only on the phone, so the browser does not download their library. */
type Screen = "advisor" | "plans" | "home";
const only = "Os lembretes funcionam no aplicativo do celular.";

export async function registerPush(): Promise<"remote" | "local"> {
  throw new Error(only);
}
export async function syncLocalAlerts(data: Suggestions) {
  void data;
}
export async function syncBillAlerts() {}
export async function clearLocalAlerts() {}
export function observeAdviceNotification(open: (screen: Screen) => void) {
  void open;
  return () => {};
}
