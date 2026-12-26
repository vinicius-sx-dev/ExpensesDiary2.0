import { useSyncExternalStore } from "react";
import { AccessibilityInfo, Platform } from "react-native";
import * as Haptics from "expo-haptics";

/** Animations run on the native thread where one exists. */
export const nativeDriver = Platform.OS !== "web";

let reduced = false;
const listeners = new Set<() => void>();
function update(value: boolean) {
  if (value === reduced) return;
  reduced = value;
  for (const listener of listeners) listener();
}
void AccessibilityInfo.isReduceMotionEnabled()
  .then(update)
  .catch(() => {});
AccessibilityInfo.addEventListener("reduceMotionChanged", update);

export const prefersReducedMotion = () => reduced;
export const useReducedMotion = () =>
  useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => reduced,
    () => false,
  );

/** Short vibration on phones. Devices without a motor ignore it. */
export function tick(kind: "tap" | "success" = "tap") {
  if (Platform.OS === "web") return;
  void (
    kind === "success"
      ? Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success)
      : Haptics.selectionAsync()
  ).catch(() => {});
}
