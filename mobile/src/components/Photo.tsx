import React from "react";
import { Image, StyleSheet, Text, View } from "react-native";
import { colors, styles } from "./theme";

// CC0 photos stored in the app: no request, no tracking. Credits in assets/CREDITS.md.
const photos = {
  market: require("../../assets/photos/feira.webp"),
  snack: require("../../assets/photos/lanche.webp"),
  games: require("../../assets/photos/jogos.webp"),
  rio: require("../../assets/photos/rio.webp"),
  beach: require("../../assets/photos/praia.webp"),
  produce: require("../../assets/photos/ingredientes.webp"),
  plants: require("../../assets/photos/plantas.webp"),
};
export type PhotoName = keyof typeof photos;

/** Decorative: the text next to it says everything, so screen readers skip it. */
export const Photo = React.memo(function Photo({
  name,
  height,
  radius = 0,
}: {
  name: PhotoName;
  height: number;
  radius?: number;
}) {
  return (
    <Image
      source={photos[name]}
      resizeMode="cover"
      accessible={false}
      aria-hidden
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
      fadeDuration={150}
      style={{
        width: "100%",
        height,
        borderRadius: radius,
        backgroundColor: colors.shade,
      }}
    />
  );
});

/** Screen title over a photo. The dark layer keeps the text above 4.5:1. */
export const PhotoHeader = React.memo(function PhotoHeader({
  name,
  title,
  detail,
  height = 168,
  children,
}: {
  name: PhotoName;
  title: string;
  detail?: string;
  height?: number;
  children?: React.ReactNode;
}) {
  return (
    <View
      style={{
        height,
        borderRadius: 26,
        overflow: "hidden",
        backgroundColor: colors.shade,
      }}
    >
      <Photo name={name} height={height} />
      <View
        style={[
          StyleSheet.absoluteFill,
          { backgroundColor: "rgba(12, 30, 20, 0.58)" },
        ]}
      />
      <View
        style={[
          StyleSheet.absoluteFill,
          { padding: 20, justifyContent: "flex-end", gap: 4 },
        ]}
      >
        <Text
          accessibilityRole="header"
          style={[styles.title, { color: colors.white }]}
        >
          {title}
        </Text>
        {detail ? (
          <Text
            style={{ color: colors.onAccent, fontSize: 15, lineHeight: 21 }}
          >
            {detail}
          </Text>
        ) : null}
        {children}
      </View>
    </View>
  );
});
