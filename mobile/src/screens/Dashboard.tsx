import React, {
  Activity,
  lazy,
  Suspense,
  useCallback,
  useDeferredValue,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { Animated, AppState, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { Tab, TabBar, tabs } from "../components/TabBar";
import { Tap } from "../components/Tap";
import { ToastHost } from "../components/Toast";
import { Icon } from "../components/Icon";
import {
  Button,
  ErrorBox,
  Placeholder,
  colors,
  styles,
} from "../components/ui";
import { visiting } from "../lib/crash";
import { useLook } from "../lib/look";
import { nativeDriver, prefersReducedMotion } from "../lib/motion";
import { observeAdviceNotification } from "../lib/notifications";
import { useFinance } from "../stores/finance";
import { Home } from "./Home";

// Loaded while the person reads the first screen, never before it.
const Ledger = lazy(() =>
  import("./Ledger").then((m) => ({ default: m.Ledger })),
);
const Plans = lazy(() => import("./Plans").then((m) => ({ default: m.Plans })));
const Reports = lazy(() =>
  import("./Reports").then((m) => ({ default: m.Reports })),
);
const Advisor = lazy(() =>
  import("./Advisor").then((m) => ({ default: m.Advisor })),
);
const Settings = lazy(() =>
  import("./Settings").then((m) => ({ default: m.Settings })),
);
const QuickAdd = lazy(() =>
  import("../components/QuickAdd").then((m) => ({ default: m.QuickAdd })),
);
const RESUME_AFTER = 2 * 60_000;

/** Slides the new screen in from the side of the chosen tab. */
function Stage({ tab, children }: { tab: Tab; children: React.ReactNode }) {
  const index = tabs.findIndex((item) => item.id === tab);
  const before = useRef(index);
  const value = useRef(new Animated.Value(0)).current;
  useLayoutEffect(() => {
    const side = Math.sign(index - before.current);
    before.current = index;
    if (!side || prefersReducedMotion()) return;
    value.setValue(side);
    const run = Animated.timing(value, {
      toValue: 0,
      duration: 210,
      useNativeDriver: nativeDriver,
    });
    run.start();
    return () => run.stop();
  }, [index, value]);
  return (
    <View style={{ flex: 1, overflow: "hidden" }}>
      <Animated.View
        style={{
          flex: 1,
          opacity: value.interpolate({
            inputRange: [-1, 0, 1],
            outputRange: [0, 1, 0],
          }),
          transform: [
            {
              translateX: value.interpolate({
                inputRange: [-1, 0, 1],
                outputRange: [-36, 0, 36],
              }),
            },
          ],
        }}
      >
        {children}
      </Animated.View>
    </View>
  );
}

export function Dashboard() {
  const look = useLook((s) => s.epoch);
  const [tab, setTab] = useState<Tab>("home");
  // The marker answers in the same frame; a heavy screen may take a few more.
  const shown = useDeferredValue(tab);
  const [opened, setOpened] = useState<ReadonlySet<Tab>>(new Set(["home"]));
  const [capture, setCapture] = useState(0);
  const [adding, setAdding] = useState(false);
  const [settings, setSettings] = useState(false);
  const error = useFinance((s) => s.error);
  const load = useFinance((s) => s.load);

  useEffect(() => {
    void load();
    // Prepare the other screens while idle, so that the first visit is instant.
    const timer = setTimeout(
      () => setOpened(new Set(tabs.map((item) => item.id))),
      1500,
    );
    const resume = AppState.addEventListener("change", (state) => {
      const { loadedAt } = useFinance.getState();
      if (
        state === "active" &&
        loadedAt &&
        Date.now() - loadedAt > RESUME_AFTER
      )
        void load();
    });
    return () => {
      clearTimeout(timer);
      resume.remove();
    };
  }, [load]);

  const navigate = useCallback((next: Tab) => {
    setOpened((old) => (old.has(next) ? old : new Set(old).add(next)));
    setTab(next);
    visiting(next);
  }, []);
  useEffect(() => observeAdviceNotification(navigate), [navigate]);
  const toLedger = useCallback(() => navigate("ledger"), [navigate]);
  const toPlans = useCallback(() => navigate("plans"), [navigate]);
  const toReport = useCallback(() => navigate("reports"), [navigate]);
  const toAdvisor = useCallback(() => navigate("advisor"), [navigate]);

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.paper }}>
      {/* The chosen tab stays; everything is drawn again with the new colors. */}
      <View key={look} style={{ flex: 1 }}>
        <View
          style={{
            paddingLeft: 20,
            paddingRight: 12,
            paddingVertical: 6,
            maxWidth: 800,
            width: "100%",
            alignSelf: "center",
            flexDirection: "row",
            alignItems: "center",
            justifyContent: "space-between",
          }}
        >
          <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
            <Icon name="leaf" size={22} color={colors.green} />
            <Text style={styles.h2}>ExpensesDiary</Text>
          </View>
          <Tap
            accessibilityRole="button"
            accessibilityLabel="Configurações"
            onPress={() => setSettings(true)}
            style={{
              width: 48,
              height: 48,
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <Icon name="settings" color={colors.muted} />
          </Tap>
        </View>
        {error ? (
          <View
            style={{
              paddingHorizontal: 20,
              paddingBottom: 10,
              gap: 8,
              maxWidth: 800,
              width: "100%",
              alignSelf: "center",
            }}
          >
            <ErrorBox message={error} />
            <Button
              label="Tentar atualizar"
              icon="undo"
              secondary
              onPress={() => void load()}
            />
          </View>
        ) : null}
        <Stage tab={shown}>
          {tabs
            .filter((item) => opened.has(item.id) || item.id === shown)
            .map((item) => (
              <Activity
                key={item.id}
                mode={item.id === shown ? "visible" : "hidden"}
              >
                <Suspense
                  fallback={
                    <View style={{ padding: 20 }}>
                      <Placeholder />
                    </View>
                  }
                >
                  {item.id === "home" ? (
                    <Home
                      onLedger={toLedger}
                      onPlans={toPlans}
                      onReport={toReport}
                      onAdvisor={toAdvisor}
                    />
                  ) : item.id === "ledger" ? (
                    <Ledger capture={capture} />
                  ) : item.id === "plans" ? (
                    <Plans />
                  ) : item.id === "reports" ? (
                    <Reports />
                  ) : (
                    <Advisor />
                  )}
                </Suspense>
              </Activity>
            ))}
        </Stage>
        <View
          pointerEvents="box-none"
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            bottom: 88,
            maxWidth: 800,
            width: "100%",
            marginHorizontal: "auto",
            paddingRight: 20,
            alignItems: "flex-end",
          }}
        >
          <Tap
            accessibilityRole="button"
            accessibilityLabel="Registrar lançamento"
            onPress={() => setAdding(true)}
            sink={0.92}
            style={{
              flexDirection: "row",
              alignItems: "center",
              gap: 8,
              minHeight: 54,
              paddingHorizontal: 20,
              borderRadius: 27,
              backgroundColor: colors.accent,
              boxShadow: "0 6px 16px rgba(24, 74, 50, 0.32)",
            }}
          >
            <Icon name="plus" color={colors.white} />
            <Text
              style={{ color: colors.white, fontSize: 16, fontWeight: "700" }}
            >
              Registrar
            </Text>
          </Tap>
        </View>
        <TabBar tab={tab} onChange={navigate} />
      </View>
      <ToastHost />
      {settings ? (
        <Suspense fallback={null}>
          <Settings onClose={() => setSettings(false)} />
        </Suspense>
      ) : null}
      {adding ? (
        <Suspense fallback={null}>
          <QuickAdd
            onClose={() => setAdding(false)}
            onPlans={toPlans}
            onPhotograph={() => {
              setCapture(Date.now());
              navigate("ledger");
            }}
          />
        </Suspense>
      ) : null}
    </SafeAreaView>
  );
}
