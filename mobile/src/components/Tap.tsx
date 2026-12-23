import React, { useRef } from "react";
import {
  Animated,
  Pressable,
  PressableProps,
  StyleProp,
  ViewStyle,
} from "react-native";
import { nativeDriver, prefersReducedMotion, tick } from "../lib/motion";

const AnimatedPressable = Animated.createAnimatedComponent(Pressable);

/** Every touch target answers the finger: it sinks, dims and, on phones, ticks. */
export function Tap({
  style,
  sink = 0.96,
  onPress,
  ...props
}: Omit<PressableProps, "style" | "children"> & {
  children?: React.ReactNode;
  style?: StyleProp<ViewStyle>;
  sink?: number;
}) {
  const pressed = useRef(new Animated.Value(0)).current;
  const move = (toValue: number) =>
    Animated.timing(pressed, {
      toValue,
      duration: toValue ? 70 : 160,
      useNativeDriver: nativeDriver,
    }).start();
  const scale = prefersReducedMotion() ? 1 : sink;
  return (
    <AnimatedPressable
      {...props}
      onPressIn={() => move(1)}
      onPressOut={() => move(0)}
      onPress={(event) => {
        tick();
        onPress?.(event);
      }}
      style={[
        style,
        {
          transform: [
            {
              scale: pressed.interpolate({
                inputRange: [0, 1],
                outputRange: [1, scale],
              }),
            },
          ],
          opacity: props.disabled
            ? 0.6
            : pressed.interpolate({
                inputRange: [0, 1],
                outputRange: [1, 0.75],
              }),
        },
      ]}
    />
  );
}
