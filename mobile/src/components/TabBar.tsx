import React, { useEffect, useRef, useState } from "react";
import { Animated, Text, View } from "react-native";
import { nativeDriver, useReducedMotion } from "../lib/motion";
import { Icon, IconName } from "./Icon";
import { Tap } from "./Tap";
import { colors } from "./theme";

export const tabs = [
  { id: "home", label: "Hoje" },
  { id: "ledger", label: "Diário" },
  { id: "plans", label: "Planos" },
  { id: "reports", label: "Semana" },
  { id: "advisor", label: "Dicas" },
] as const satisfies readonly { id: IconName; label: string }[];
export type Tab = (typeof tabs)[number]["id"];

/** The green marker slides to the chosen tab, showing where the person went. */
export const TabBar = React.memo(function TabBar({
  tab,
  onChange,
}: {
  tab: Tab;
  onChange: (tab: Tab) => void;
}) {
  const index = tabs.findIndex((item) => item.id === tab);
  const still = useReducedMotion();
  const position = useRef(new Animated.Value(index)).current;
  const [width, setWidth] = useState(0);
  const step = width / tabs.length;
  useEffect(() => {
    if (still) position.setValue(index);
    else
      Animated.spring(position, {
        toValue: index,
        speed: 22,
        bounciness: 4,
        useNativeDriver: nativeDriver,
      }).start();
  }, [index, position, still]);
  return (
    <View
      style={{
        borderTopWidth: 1,
        borderColor: colors.line,
        backgroundColor: colors.surface,
        paddingHorizontal: 8,
        paddingVertical: 8,
      }}
    >
      <View
        accessibilityRole="tablist"
        onLayout={(event) => setWidth(event.nativeEvent.layout.width)}
        style={{
          flexDirection: "row",
          width: "100%",
          maxWidth: 640,
          alignSelf: "center",
        }}
      >
        {width ? (
          <Animated.View
            style={{
              position: "absolute",
              top: 0,
              bottom: 0,
              left: 3,
              width: step - 6,
              borderRadius: 16,
              backgroundColor: colors.lime,
              transform: [
                {
                  translateX: position.interpolate({
                    inputRange: [0, tabs.length - 1],
                    outputRange: [0, step * (tabs.length - 1)],
                  }),
                },
              ],
            }}
          />
        ) : null}
        {tabs.map((item) => {
          const selected = item.id === tab;
          return (
            <Tap
              key={item.id}
              accessibilityRole="tab"
              accessibilityState={{ selected }}
              aria-selected={selected}
              onPress={() => onChange(item.id)}
              sink={0.9}
              style={{
                flex: 1,
                minHeight: 54,
                gap: 3,
                paddingVertical: 7,
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <Icon
                name={item.id}
                size={22}
                color={selected ? colors.greenDark : colors.muted}
              />
              <Text
                numberOfLines={1}
                style={{
                  fontSize: 12,
                  fontWeight: "700",
                  color: selected ? colors.greenDark : colors.muted,
                }}
              >
                {item.label}
              </Text>
            </Tap>
          );
        })}
      </View>
    </View>
  );
});
