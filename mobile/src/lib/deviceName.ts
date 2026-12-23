import * as Device from "expo-device";

/** Shown in "Aparelhos conectados". Header values must be plain ASCII. */
export const deviceName = () =>
  [Device.manufacturer, Device.modelName]
    .filter(Boolean)
    .join(" ")
    .replace(/[^\x20-\x7e]/g, "")
    .slice(0, 60);
