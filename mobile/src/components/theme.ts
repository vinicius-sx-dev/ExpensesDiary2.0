import { StyleSheet } from "react-native";

const light = {
  /** Text and icons */
  ink: "#18251C",
  muted: "#526358",
  green: "#236746",
  greenDark: "#184A32",
  danger: "#A52C35",
  /** Backgrounds */
  paper: "#F6F7F0",
  surface: "#FFFFFF",
  soft: "#E9ECDF",
  track: "#E3E7D7",
  lime: "#DDEDD4",
  pink: "#F6A9D0",
  peach: "#FCE7D2",
  meadow: "#EDF0D8",
  lilac: "#EFE6F3",
  alert: "#FFE8E9",
  line: "#DFE3D5",
  outline: "#7F8E7E",
  /** Strong fills, always with white text */
  accent: "#236746",
  dangerFill: "#A52C35",
  shade: "#184A32",
  toast: "#18251C",
  white: "#FFFFFF",
  /** Secondary text over the accent */
  onAccent: "#E5F0DC",
};
export type Colors = typeof light;
const dark: Colors = {
  ink: "#EAF1E6",
  muted: "#A9B8AB",
  green: "#86CFA4",
  greenDark: "#A6E0BD",
  danger: "#FF9CA3",
  paper: "#101713",
  surface: "#1A231D",
  soft: "#28332B",
  track: "#33403A",
  lime: "#26402F",
  pink: "#52293F",
  peach: "#4A3420",
  meadow: "#232D1D",
  lilac: "#322A38",
  alert: "#42201F",
  line: "#2E3A31",
  outline: "#75857A",
  accent: "#28704D",
  dangerFill: "#A93640",
  shade: "#12301F",
  toast: "#33433A",
  white: "#FFFFFF",
  onAccent: "#E5F0DC",
};
export const palettes = { light, dark };

/** One bold display file: titles and money. Never combine it with fontWeight. */
export const display = "Gabarito";

const sheet = (c: Colors) =>
  StyleSheet.create({
    title: {
      fontFamily: display,
      fontSize: 32,
      lineHeight: 36,
      color: c.ink,
      letterSpacing: -0.4,
    },
    h2: {
      fontFamily: display,
      fontSize: 21,
      lineHeight: 26,
      color: c.ink,
    },
    body: { fontSize: 15, lineHeight: 23, color: c.ink },
    muted: { fontSize: 13, lineHeight: 20, color: c.muted },
    card: {
      backgroundColor: c.surface,
      borderRadius: 18,
      padding: 16,
      borderWidth: 1,
      borderColor: c.line,
      gap: 12,
    },
    row: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      gap: 12,
    },
    input: {
      backgroundColor: c.surface,
      borderWidth: 1.5,
      borderColor: c.outline,
      borderRadius: 14,
      padding: 14,
      fontSize: 16,
      color: c.ink,
      minHeight: 50,
    },
    stack: { gap: 16 },
  });

// Read while drawing, so a change of theme only needs the screens to be drawn again.
export const colors: Colors = { ...light };
export const styles = { ...sheet(light) };
export function paint(theme: keyof typeof palettes) {
  Object.assign(colors, palettes[theme]);
  Object.assign(styles, sheet(palettes[theme]));
}
