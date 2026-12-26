import React from "react";
import { Linking, View } from "react-native";
import { Button } from "./ui";

const links = [
  ["Política de privacidade", process.env.EXPO_PUBLIC_PRIVACY_URL],
  ["Termos de uso", process.env.EXPO_PUBLIC_TERMS_URL],
] as const;

/** Appears when the published addresses are configured. The stores require both. */
export function LegalLinks() {
  const ready = links.filter(([, url]) => url?.startsWith("https://"));
  if (!ready.length) return null;
  return (
    <View style={{ gap: 4 }}>
      {ready.map(([label, url]) => (
        <Button
          key={label}
          label={label}
          quiet
          onPress={() => void Linking.openURL(url!)}
        />
      ))}
    </View>
  );
}
