import Constants from "expo-constants";
import * as Device from "expo-device";
import * as Notifications from "expo-notifications";
import { Platform } from "react-native";
import { api } from "./api";
import { alertPlan, billPlan, LocalAlert } from "./alerts";
import { loadPreferences } from "./preferences";
import { addDays, Calendar } from "./planning";
import type { Suggestions } from "./suggestions";
import { localDate, plainMoney } from "./types";

const HABIT = "habit:";
const BILL = "bill:";
type Screen = "advisor" | "plans" | "home";

if (Platform.OS !== "web")
  Notifications.setNotificationHandler({
    handleNotification: async () => ({
      shouldShowBanner: true,
      shouldShowList: true,
      shouldPlaySound: false,
      shouldSetBadge: false,
    }),
  });

async function allow() {
  if (Platform.OS === "web")
    throw new Error("Os lembretes funcionam no aplicativo do celular.");
  if (Platform.OS === "android")
    await Notifications.setNotificationChannelAsync("advisor", {
      name: "Dicas e metas",
      importance: Notifications.AndroidImportance.DEFAULT,
    });
  let permission = await Notifications.getPermissionsAsync();
  if (permission.status !== "granted")
    permission = await Notifications.requestPermissionsAsync();
  if (permission.status !== "granted")
    throw new Error(
      "Permita as notificações nas configurações do aparelho para receber as dicas.",
    );
}

/** Remote push when it is configured; reminders stored on the phone otherwise. */
export async function registerPush(): Promise<"remote" | "local"> {
  await allow();
  const projectId = Constants.expoConfig?.extra?.eas?.projectId;
  if (!projectId || !Device.isDevice) return "local";
  try {
    const { data } = await Notifications.getExpoPushTokenAsync({ projectId });
    await api("/advisor/devices", "POST", { token: data });
    return "remote";
  } catch {
    return "local"; // Firebase or APNs not configured yet.
  }
}

export async function clearLocalAlerts(...prefixes: string[]) {
  const kinds = prefixes.length ? prefixes : [HABIT, BILL];
  const scheduled = await Notifications.getAllScheduledNotificationsAsync();
  await Promise.all(
    scheduled
      .filter((n) => kinds.some((kind) => n.identifier.startsWith(kind)))
      .map((n) => Notifications.cancelScheduledNotificationAsync(n.identifier)),
  );
}

/** Rebuilds the next reminders from current data. Skipped when the server sends them. */
export async function syncLocalAlerts(suggestions: Suggestions) {
  await clearLocalAlerts(HABIT);
  const preferences = await loadPreferences();
  if (!preferences.notifications_enabled || suggestions.push_ready) return;
  const alerts = alertPlan(
    suggestions.results,
    preferences.max_per_week ?? 2,
    preferences.discreet_notifications ?? false,
    new Date(),
  );
  await keep(HABIT, "advisor", alerts);
}

let billing: Promise<void> = Promise.resolve();
/** Bills of the next month, kept on the phone when the server does not send them. */
export function syncBillAlerts() {
  const work = async () => {
    const [preferences, calendar] = await Promise.all([
      loadPreferences(),
      api<Calendar>(
        `/planned/calendar?start=${localDate()}&end=${addDays(localDate(), 35)}`,
      ),
    ]);
    await clearLocalAlerts(BILL);
    if (
      !preferences.notifications_enabled ||
      preferences.bill_reminders_enabled === false ||
      calendar.push_ready
    )
      return;
    const alerts = billPlan(
      calendar.results,
      preferences.bill_days_before ?? 1,
      preferences.quiet_end ?? 9,
      preferences.discreet_notifications ?? false,
      new Date(),
      plainMoney,
    );
    // iOS keeps at most 64 reminders per app.
    await keep(BILL, "plans", alerts.slice(0, 30));
  };
  billing = billing.then(work, work);
  return billing;
}

async function keep(prefix: string, screen: Screen, alerts: LocalAlert[]) {
  const permission = await Notifications.getPermissionsAsync();
  if (permission.status !== "granted") return;
  for (const alert of alerts)
    await Notifications.scheduleNotificationAsync({
      identifier: prefix + alert.key,
      content: {
        title: alert.title,
        body: alert.body,
        data: { screen },
      },
      trigger: {
        type: Notifications.SchedulableTriggerInputTypes.DATE,
        date: alert.date,
        channelId: "advisor",
      },
    });
}

export function observeAdviceNotification(open: (screen: Screen) => void) {
  if (Platform.OS === "web") return () => {};
  const handle = (r: Notifications.NotificationResponse | null) => {
    const screen = r?.notification.request.content.data?.screen;
    if (screen === "advisor" || screen === "plans" || screen === "home")
      open(screen);
  };
  void Notifications.getLastNotificationResponseAsync().then(handle);
  const listener =
    Notifications.addNotificationResponseReceivedListener(handle);
  return () => listener.remove();
}
