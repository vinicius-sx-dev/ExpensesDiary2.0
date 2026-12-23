import Constants from "expo-constants";
import * as Device from "expo-device";
import * as Notifications from "expo-notifications";
import { Platform } from "react-native";
import { api } from "./api";
import { alertPlan } from "./alerts";
import { loadPreferences } from "./preferences";
import type { Suggestions } from "./suggestions";

const PREFIX = "habit:";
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

export async function clearLocalAlerts() {
  if (Platform.OS === "web") return;
  const scheduled = await Notifications.getAllScheduledNotificationsAsync();
  await Promise.all(
    scheduled
      .filter((n) => n.identifier.startsWith(PREFIX))
      .map((n) => Notifications.cancelScheduledNotificationAsync(n.identifier)),
  );
}

/** Rebuilds the next reminders from current data. Skipped when the server sends them. */
export async function syncLocalAlerts(suggestions: Suggestions) {
  if (Platform.OS === "web") return;
  await clearLocalAlerts();
  const preferences = await loadPreferences();
  if (!preferences.notifications_enabled || suggestions.push_ready) return;
  const permission = await Notifications.getPermissionsAsync();
  if (permission.status !== "granted") return;
  for (const alert of alertPlan(
    suggestions.results,
    preferences.max_per_week ?? 2,
    preferences.discreet_notifications ?? false,
    new Date(),
  ))
    await Notifications.scheduleNotificationAsync({
      identifier: PREFIX + alert.key,
      content: {
        title: alert.title,
        body: alert.body,
        data: { screen: "advisor" },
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
