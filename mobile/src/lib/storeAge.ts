import { Platform } from "react-native";
import {
  requestAgeRangeAsync,
  requestAgeSignalsAccessAsync,
} from "expo-age-range";
import { stepOutside } from "./lock";

/**
 * The highest age that the app store knows for this person, or null when it does not know.
 * Only this number leaves the phone, and only while creating the account.
 */
export async function storeUpperAge(): Promise<number | null> {
  try {
    // Older iPhones answer "18 or more" for everybody: that is not information.
    if (Platform.OS === "ios" && parseInt(String(Platform.Version), 10) < 26)
      return null;
    return await stepOutside(async () => {
      if (
        Platform.OS === "android" &&
        (await requestAgeSignalsAccessAsync()) !== "SHARED"
      )
        return null;
      const range = await requestAgeRangeAsync({
        threshold1: 12,
        threshold2: 18,
      });
      return typeof range.upperBound === "number"
        ? Math.max(0, Math.min(130, Math.floor(range.upperBound)))
        : null;
    });
  } catch {
    return null; // Declined, offline or unsupported: the typed date decides.
  }
}
