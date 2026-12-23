import { StyleSheet } from "react-native";

export const colors = {
  ink: "#18251C",
  muted: "#526358",
  paper: "#F6F7F0",
  white: "#FFFFFF",
  green: "#236746",
  greenDark: "#184A32",
  lime: "#DDEDD4",
  pink: "#F6A9D0",
  orange: "#F7AE64",
  line: "#DFE3D5",
  danger: "#A52C35",
};
/** One bold display file: titles and money. Never combine it with fontWeight. */
export const display = "Gabarito";

export const styles = StyleSheet.create({
  title: {
    fontFamily: display,
    fontSize: 32,
    lineHeight: 36,
    color: colors.ink,
    letterSpacing: -0.4,
  },
  h2: {
    fontFamily: display,
    fontSize: 21,
    lineHeight: 26,
    color: colors.ink,
  },
  body: { fontSize: 15, lineHeight: 23, color: colors.ink },
  muted: { fontSize: 13, lineHeight: 20, color: colors.muted },
  card: {
    backgroundColor: colors.white,
    borderRadius: 18,
    padding: 16,
    borderWidth: 1,
    borderColor: colors.line,
    gap: 12,
  },
  row: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 12,
  },
  input: {
    backgroundColor: colors.white,
    borderWidth: 1.5,
    borderColor: "#ABB8A8",
    borderRadius: 14,
    padding: 14,
    fontSize: 16,
    color: colors.ink,
    minHeight: 50,
  },
  stack: { gap: 16 },
});
