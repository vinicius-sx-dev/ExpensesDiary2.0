import React from "react";
import { RefreshControl, ScrollView, ViewStyle } from "react-native";
import { useFinance } from "../stores/finance";
import { colors } from "./theme";

/** Same width, spacing and room for the floating button in every screen. */
export const pageStyle: ViewStyle = {
  paddingHorizontal: 20,
  paddingTop: 8,
  paddingBottom: 104,
  gap: 18,
  maxWidth: 800,
  width: "100%",
  alignSelf: "center",
};

export function usePull() {
  const loading = useFinance((s) => s.loading);
  const load = useFinance((s) => s.load);
  return (
    <RefreshControl
      refreshing={loading}
      onRefresh={() => void load()}
      tintColor={colors.green}
      colors={[colors.green]}
    />
  );
}

export const Page = React.forwardRef<
  React.ComponentRef<typeof ScrollView>,
  { children: React.ReactNode }
>(function Page({ children }, ref) {
  const pull = usePull();
  return (
    <ScrollView
      ref={ref}
      contentContainerStyle={pageStyle}
      refreshControl={pull}
      keyboardShouldPersistTaps="handled"
    >
      {children}
    </ScrollView>
  );
});
