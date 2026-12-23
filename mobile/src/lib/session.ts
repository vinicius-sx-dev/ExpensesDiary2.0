import * as Crypto from "expo-crypto";
import * as SecureStore from "expo-secure-store";
import { Platform } from "react-native";

const web = Platform.OS === "web";
// Readable after the first unlock, so opening from a notification works; never leaves this phone.
const options: SecureStore.SecureStoreOptions = {
  keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY,
};
// In a browser the session lives only in memory: any script could read a saved token.
export const vault = {
  get: (key: string) =>
    web ? Promise.resolve(null) : SecureStore.getItemAsync(key, options),
  set: (key: string, value: string) =>
    web ? Promise.resolve() : SecureStore.setItemAsync(key, value, options),
  remove: (key: string) =>
    web ? Promise.resolve() : SecureStore.deleteItemAsync(key, options),
};

/** The keystore may be busy right after the phone starts. Try again before giving up. */
export async function patiently<T>(work: () => Promise<T>, wait = 250) {
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await work();
    } catch (cause) {
      if (attempt === 3) throw cause;
      await new Promise((done) => setTimeout(done, wait * 2 ** attempt));
    }
  }
}

const webDevice = web ? Crypto.randomUUID() : "";
let device: Promise<string> | undefined;
export function deviceId() {
  device ??= (async () => {
    if (web) return webDevice;
    let id = await patiently(() => vault.get("device"));
    if (!id) {
      id = Crypto.randomUUID();
      await vault.set("device", id);
    }
    return id;
  })().catch((cause) => {
    device = undefined; // A failure must not last until the app is closed.
    throw cause;
  });
  return device;
}
