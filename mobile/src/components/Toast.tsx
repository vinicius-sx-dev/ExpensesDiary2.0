import React, { useEffect, useRef } from "react";
import { AccessibilityInfo, Animated, Platform, Text } from "react-native";
import { create } from "zustand";
import { nativeDriver, prefersReducedMotion, tick } from "../lib/motion";
import { Icon } from "./Icon";
import { colors } from "./theme";

const useToast = create<{ id: number; text: string }>(() => ({
  id: 0,
  text: "",
}));

/** Confirms what just happened, without asking for another touch. */
export function toast(text: string) {
  tick("success");
  useToast.setState({ id: useToast.getState().id + 1, text });
  if (Platform.OS === "ios") AccessibilityInfo.announceForAccessibility(text);
}

export function ToastHost() {
  const { id, text } = useToast();
  const value = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    if (!text) return;
    Animated.timing(value, {
      toValue: 1,
      duration: prefersReducedMotion() ? 0 : 180,
      useNativeDriver: nativeDriver,
    }).start();
    const timer = setTimeout(() => {
      Animated.timing(value, {
        toValue: 0,
        duration: prefersReducedMotion() ? 0 : 180,
        useNativeDriver: nativeDriver,
      }).start(() => {
        if (useToast.getState().id === id) useToast.setState({ text: "" });
      });
    }, 3500);
    return () => clearTimeout(timer);
  }, [id, text, value]);
  return (
    <Animated.View
      pointerEvents="none"
      accessibilityLiveRegion="polite"
      role="status"
      style={{
        position: "absolute",
        left: 20,
        right: 20,
        bottom: 156,
        alignItems: "center",
        opacity: value,
        transform: [
          {
            translateY: value.interpolate({
              inputRange: [0, 1],
              outputRange: [16, 0],
            }),
          },
        ],
      }}
    >
      {text ? (
        <Animated.View
          style={{
            flexDirection: "row",
            alignItems: "center",
            gap: 10,
            backgroundColor: colors.toast,
            borderRadius: 14,
            paddingHorizontal: 16,
            paddingVertical: 12,
            maxWidth: 460,
          }}
        >
          <Icon name="check" size={18} color={colors.onAccent} />
          <Text style={{ color: colors.white, fontSize: 15, flexShrink: 1 }}>
            {text}
          </Text>
        </Animated.View>
      ) : null}
    </Animated.View>
  );
}
