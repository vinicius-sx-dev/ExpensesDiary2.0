import { Appearance, Platform } from "react-native";
import { create } from "zustand";
import { paint } from "../components/theme";
import { patiently, vault } from "./session";
import { setVeiled } from "./types";

export type Theme = "system" | "light" | "dark";
type Saved = {
  theme: Theme;
  hidden: boolean;
  lock: boolean;
  /** Seconds away from the app before it asks again. */
  lockAfter: number;
  shield: boolean;
};
type State = Saved & {
  /** Changes when every screen must be drawn again. */
  epoch: number;
  dark: boolean;
  loaded: boolean;
  change: (value: Partial<Saved>) => Promise<void>;
  load: () => Promise<void>;
};
const initial: Saved = {
  theme: "system",
  hidden: false,
  lock: false,
  lockAfter: 60,
  shield: false,
};
// Comfort choices only. In a browser there is no safe place, but these are not secrets.
const store = {
  get: async () => {
    if (Platform.OS !== "web") return patiently(() => vault.get("look"));
    try {
      return localStorage.getItem("look");
    } catch {
      return null;
    }
  },
  set: async (value: string) => {
    if (Platform.OS !== "web") return patiently(() => vault.set("look", value));
    try {
      localStorage.setItem("look", value);
    } catch {
      /* The choice lasts until the page is closed. */
    }
  },
};
const systemDark = () => Appearance.getColorScheme() === "dark";
let forms = 0;
let waiting = false;

export const useLook = create<State>((set, get) => {
  const apply = (value: Partial<Saved>) => {
    const next = { ...get(), ...value };
    const dark =
      next.theme === "dark" || (next.theme === "system" && systemDark());
    const redraw = dark !== get().dark || next.hidden !== get().hidden;
    paint(dark ? "dark" : "light");
    setVeiled(next.hidden);
    set({ ...value, dark, epoch: get().epoch + (redraw ? 1 : 0) });
  };
  return {
    ...initial,
    epoch: 0,
    dark: false,
    loaded: false,
    change: async (value) => {
      apply(value);
      const { theme, hidden, lock, lockAfter, shield } = get();
      await store.set(
        JSON.stringify({ theme, hidden, lock, lockAfter, shield }),
      );
    },
    load: async () => {
      let saved: Partial<Saved> = {};
      try {
        saved = JSON.parse((await store.get()) ?? "{}") as Partial<Saved>;
      } catch {
        saved = {}; // Without the vault there is no saved session to protect either.
      }
      apply({ ...initial, ...saved });
      set({ loaded: true });
    },
  };
});

/** The phone may turn dark at sunset: a form being typed is never redrawn. */
function follow() {
  waiting = forms > 0;
  const { theme, dark, change } = useLook.getState();
  if (!waiting && theme === "system" && dark !== systemDark())
    void change({}).catch(() => {});
}
Appearance.addChangeListener(follow);
export function holdLook() {
  forms += 1;
  return () => {
    forms -= 1;
    if (!forms && waiting) follow();
  };
}
