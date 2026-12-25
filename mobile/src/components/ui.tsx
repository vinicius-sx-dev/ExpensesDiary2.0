import React, { ReactNode, useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Animated,
  Modal,
  ScrollView,
  Text,
  TextInput,
  TextInputProps,
  View,
  KeyboardAvoidingView,
  Platform,
  useWindowDimensions,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { monthTitle } from "../lib/days";
import { holdLook } from "../lib/look";
import { nativeDriver, useReducedMotion } from "../lib/motion";
import { Icon, IconName } from "./Icon";
import { Tap } from "./Tap";
import { colors, styles } from "./theme";
export { colors, display, styles } from "./theme";
export function Card({
  children,
  color,
}: {
  children: ReactNode;
  color?: string;
}) {
  return (
    <View style={[styles.card, color ? { backgroundColor: color } : {}]}>
      {children}
    </View>
  );
}
export function Button({
  label,
  onPress,
  secondary = false,
  busy = false,
  disabled = false,
  danger = false,
  quiet = false,
  icon,
}: {
  label: string;
  onPress: () => void;
  secondary?: boolean;
  busy?: boolean;
  disabled?: boolean;
  danger?: boolean;
  /** For the least important choice of a group. */
  quiet?: boolean;
  icon?: IconName;
}) {
  const color = quiet
    ? colors.greenDark
    : secondary
      ? colors.ink
      : colors.white;
  return (
    <Tap
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: disabled || busy, busy }}
      aria-disabled={disabled || busy}
      aria-busy={busy}
      disabled={disabled || busy}
      onPress={onPress}
      style={{
        minHeight: 48,
        borderRadius: 14,
        paddingHorizontal: 18,
        paddingVertical: 12,
        flexDirection: "row",
        gap: 9,
        alignItems: "center",
        justifyContent: "center",
        backgroundColor: quiet
          ? "transparent"
          : danger
            ? colors.dangerFill
            : secondary
              ? colors.lime
              : colors.accent,
      }}
    >
      {busy ? (
        <ActivityIndicator size="small" color={color} />
      ) : icon ? (
        <Icon name={icon} size={19} color={color} />
      ) : null}
      <Text
        style={{
          flexShrink: 1,
          textAlign: "center",
          fontSize: 15,
          fontWeight: "700",
          color,
        }}
      >
        {label}
      </Text>
    </Tap>
  );
}
export function Field({ label, ...props }: TextInputProps & { label: string }) {
  const [focused, setFocused] = useState(false);
  return (
    <View style={{ gap: 7 }}>
      <Text style={[styles.body, { fontWeight: "600" }]}>{label}</Text>
      <TextInput
        accessibilityLabel={label}
        placeholderTextColor={colors.muted}
        {...props}
        onFocus={(event) => {
          setFocused(true);
          props.onFocus?.(event);
        }}
        onBlur={(event) => {
          setFocused(false);
          props.onBlur?.(event);
        }}
        style={[
          styles.input,
          focused ? { borderColor: colors.green } : null,
          props.style,
        ]}
      />
    </View>
  );
}
const shownDate = (value: string) =>
  /^\d{4}-\d{2}-\d{2}$/.test(value)
    ? value.split("-").reverse().join("/")
    : value;
/** Reads and writes DD/MM/AAAA; the rest of the app keeps receiving AAAA-MM-DD. */
export function DateField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <Field
      label={label}
      value={shownDate(value)}
      keyboardType="number-pad"
      placeholder="DD/MM/AAAA"
      maxLength={10}
      onChangeText={(text) => {
        const digits = text.replace(/\D/g, "").slice(0, 8);
        const parts = [digits.slice(0, 2), digits.slice(2, 4), digits.slice(4)];
        onChange(
          digits.length === 8
            ? parts.reverse().join("-")
            : parts.filter(Boolean).join("/"),
        );
      }}
    />
  );
}
/** One touch per month, without typing. */
export function MonthStepper({
  value,
  busy = false,
  onChange,
}: {
  value: string;
  busy?: boolean;
  onChange: (value: string) => void;
}) {
  const move = (step: number) => {
    const [year, month] = value.split("-").map(Number);
    onChange(
      new Date(Date.UTC(year!, month! - 1 + step, 1)).toISOString().slice(0, 7),
    );
  };
  const arrow = (step: number, label: string) => (
    <Tap
      accessibilityRole="button"
      accessibilityLabel={label}
      disabled={busy}
      onPress={() => move(step)}
      style={{
        width: 48,
        height: 48,
        alignItems: "center",
        justifyContent: "center",
        borderRadius: 14,
        backgroundColor: colors.lime,
      }}
    >
      <Icon name={step < 0 ? "left" : "right"} />
    </Tap>
  );
  return (
    <View style={styles.row}>
      {arrow(-1, "Mês anterior")}
      <Text
        accessibilityLiveRegion="polite"
        style={[styles.h2, { flex: 1, textAlign: "center" }]}
      >
        {monthTitle(value)}
      </Text>
      {arrow(1, "Próximo mês")}
    </View>
  );
}
export function ErrorBox({ message }: { message: string | null }) {
  return message ? (
    <View
      accessibilityRole="alert"
      style={{ padding: 14, borderRadius: 14, backgroundColor: colors.alert }}
    >
      <Text style={{ color: colors.danger, lineHeight: 21 }}>{message}</Text>
    </View>
  ) : null;
}
export function Empty({ title, detail }: { title: string; detail: string }) {
  return (
    <Card>
      <Text style={styles.h2}>{title}</Text>
      <Text style={styles.muted}>{detail}</Text>
    </Card>
  );
}
/** Bar that grows from the left when it appears or changes. */
export function Fill({
  percent,
  color,
  height,
}: {
  percent: number;
  color: string;
  height: number;
}) {
  const still = useReducedMotion();
  const value = useRef(new Animated.Value(still ? percent : 0)).current;
  useEffect(() => {
    Animated.timing(value, {
      toValue: percent,
      duration: still ? 0 : 420,
      useNativeDriver: nativeDriver,
    }).start();
  }, [percent, still, value]);
  return (
    <Animated.View
      style={{
        height,
        width: "100%",
        backgroundColor: color,
        transformOrigin: "left",
        transform: [
          {
            scaleX: value.interpolate({
              inputRange: [0, 100],
              outputRange: [0, 1],
            }),
          },
        ],
      }}
    />
  );
}
export function Progress({ value, label }: { value: number; label: string }) {
  const percent = Math.max(0, Math.min(100, value));
  return (
    <View
      accessibilityRole="progressbar"
      accessibilityLabel={label}
      accessibilityValue={{ min: 0, max: 100, now: percent }}
      aria-valuenow={Math.round(percent)}
      aria-valuemin={0}
      aria-valuemax={100}
      style={{
        height: 10,
        borderRadius: 8,
        backgroundColor: colors.track,
        overflow: "hidden",
      }}
    >
      <Fill
        percent={percent}
        height={10}
        color={value > 100 ? colors.danger : colors.green}
      />
    </View>
  );
}
/** Opens a part of the screen in place, only when the person asks for it. */
export function Reveal({ children }: { children: ReactNode }) {
  const still = useReducedMotion();
  const value = useRef(new Animated.Value(still ? 1 : 0)).current;
  useEffect(() => {
    Animated.timing(value, {
      toValue: 1,
      duration: 200,
      useNativeDriver: nativeDriver,
    }).start();
  }, [value]);
  return (
    <Animated.View
      style={{
        gap: 12,
        opacity: value,
        transform: [
          {
            translateY: value.interpolate({
              inputRange: [0, 1],
              outputRange: [-10, 0],
            }),
          },
        ],
      }}
    >
      {children}
    </Animated.View>
  );
}
/** Keeps the place of what is loading, so the screen does not jump. */
export function Placeholder({ lines = 3 }: { lines?: number }) {
  return (
    <View accessible accessibilityLabel="Carregando" style={{ gap: 12 }}>
      {Array.from({ length: lines }, (_, i) => (
        <View
          key={i}
          style={{
            height: i ? 74 : 150,
            borderRadius: 18,
            backgroundColor: colors.soft,
          }}
        />
      ))}
    </View>
  );
}
export function Choices<T extends string>({
  items,
  value,
  onChange,
}: {
  items: { id: T; label: string }[];
  value: T;
  onChange: (id: T) => void;
}) {
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
      {items.map((item) => (
        <Tap
          key={item.id}
          accessibilityRole="button"
          accessibilityState={{ selected: value === item.id }}
          aria-selected={value === item.id}
          onPress={() => onChange(item.id)}
          style={{
            minHeight: 44,
            paddingHorizontal: 15,
            paddingVertical: 12,
            borderRadius: 24,
            backgroundColor: value === item.id ? colors.accent : colors.soft,
          }}
        >
          <Text
            style={{
              color: value === item.id ? colors.white : colors.ink,
              fontWeight: "600",
            }}
          >
            {item.label}
          </Text>
        </Tap>
      ))}
    </View>
  );
}
export function Sheet({
  title,
  children,
  onClose,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
}) {
  const { width } = useWindowDimensions();
  const still = useReducedMotion();
  useEffect(holdLook, []);
  return (
    <Modal animationType={still ? "none" : "slide"} onRequestClose={onClose}>
      <SafeAreaView style={{ flex: 1, backgroundColor: colors.paper }}>
        <KeyboardAvoidingView
          style={{ flex: 1 }}
          behavior={Platform.OS === "ios" ? "padding" : "height"}
        >
          <ScrollView
            keyboardShouldPersistTaps="handled"
            contentContainerStyle={{
              padding: 24,
              gap: 20,
              width: "100%",
              maxWidth: 680,
              alignSelf: "center",
              paddingBottom: 48,
            }}
          >
            <View style={styles.row}>
              <Text
                accessibilityRole="header"
                style={[
                  styles.title,
                  { flex: 1, fontSize: width < 360 ? 25 : 30 },
                ]}
              >
                {title}
              </Text>
              <Tap
                accessibilityRole="button"
                accessibilityLabel="Fechar formulário"
                onPress={onClose}
                style={{
                  width: 48,
                  height: 48,
                  borderRadius: 24,
                  alignItems: "center",
                  justifyContent: "center",
                  backgroundColor: colors.soft,
                }}
              >
                <Icon name="close" />
              </Tap>
            </View>
            {children}
          </ScrollView>
        </KeyboardAvoidingView>
      </SafeAreaView>
    </Modal>
  );
}
export function Confirm({
  title = "Excluir registro?",
  action = "Excluir",
  keep = "Manter registro",
  message,
  onConfirm,
  onClose,
}: {
  message: string;
  title?: string;
  action?: string;
  keep?: string;
  onConfirm: () => Promise<void>;
  onClose: () => void;
}) {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  return (
    <Sheet title={title} onClose={onClose}>
      <Text style={styles.body}>{message}</Text>
      <ErrorBox message={error} />
      <Button
        label={action}
        danger
        busy={busy}
        onPress={() => {
          setBusy(true);
          onConfirm()
            .then(onClose)
            .catch((e) => setError(e.message))
            .finally(() => setBusy(false));
        }}
      />
      <Button label={keep} secondary onPress={onClose} />
    </Sheet>
  );
}
