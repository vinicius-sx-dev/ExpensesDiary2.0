import React from "react";
import { Image, Text, View } from "react-native";
import { styles } from "./ui";

/** The same drawing of the phone's icon, so that the app is recognized. */
export function Brand() {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
      <Image
        source={require("../../assets/icon/brand.png")}
        aria-hidden
        accessibilityElementsHidden
        importantForAccessibility="no"
        style={{ width: 30, height: 30, borderRadius: 8 }}
      />
      <Text style={styles.h2}>Caderneta</Text>
    </View>
  );
}
