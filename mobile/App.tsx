import React, { useEffect, useState } from "react";
import { ActivityIndicator, StatusBar, Text, View } from "react-native";
import { useFonts } from "expo-font";
import * as SplashScreen from "expo-splash-screen";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { Button, colors, styles } from "./src/components/ui";
import { Failure } from "./src/components/Failure";
import { watchFailures } from "./src/lib/crash";
import { useLock, useShield, watchLock } from "./src/lib/lock";
import { useLook } from "./src/lib/look";
import { Auth } from "./src/screens/Auth";
import { Dashboard } from "./src/screens/Dashboard";
import { Gate } from "./src/screens/Gate";
import { Locked } from "./src/screens/Locked";
import { useAuth } from "./src/stores/auth";
import { useGate } from "./src/stores/gate";

watchFailures();
void SplashScreen.preventAutoHideAsync().catch(() => {});

/** The saved session could not be read: offer to try again instead of logging out. */
function VaultBusy() {
  const hydrate = useAuth((s) => s.hydrate);
  const clear = useAuth((s) => s.clear);
  return (
    <View
      style={{
        flex: 1,
        justifyContent: "center",
        padding: 24,
        gap: 14,
        width: "100%",
        maxWidth: 520,
        alignSelf: "center",
      }}
    >
      <Text accessibilityRole="header" style={styles.title}>
        Sua sessão continua salva
      </Text>
      <Text style={styles.body}>
        O aparelho não liberou o acesso ao cofre de senhas agora. Isso costuma
        passar em alguns segundos.
      </Text>
      <Button
        label="Tentar de novo"
        icon="undo"
        onPress={() => void hydrate()}
      />
      <Button
        label="Entrar com e-mail e senha"
        secondary
        onPress={() => void clear().catch(() => {})}
      />
    </View>
  );
}

export default function App() {
  const ready = useAuth((s) => s.ready);
  const locked = useAuth((s) => s.locked);
  const signedIn = useAuth((s) => !!(s.access || s.refresh));
  const closed = useLock((s) => s.closed);
  const gated = useGate((s) => !!s.code);
  const loaded = useLook((s) => s.loaded);
  const dark = useLook((s) => s.dark);
  useLook((s) => s.epoch);
  const generation = useAuth((s) => s.generation);
  const [fonts, fontError] = useFonts({
    Gabarito: require("./assets/fonts/Gabarito-Bold.ttf"),
  });
  // The font is a detail: never hold the app for it.
  const [waited, setWaited] = useState(false);
  useEffect(() => {
    void useLook
      .getState()
      .load()
      .then(() => {
        // A new opening always asks. A sign-in with the e-mail code does not.
        if (useLook.getState().lock) useLock.getState().close();
        return useAuth.getState().hydrate();
      });
    const unwatch = watchLock();
    const timer = setTimeout(() => setWaited(true), 500);
    return () => {
      clearTimeout(timer);
      unwatch();
    };
  }, []);
  useShield();
  useEffect(() => {
    // Whoever signs in with the password and the code has already proved it.
    if (ready && !signedIn) useLock.getState().open();
  }, [ready, signedIn]);
  const opening = !loaded || !ready || !(fonts || fontError || waited);
  useEffect(() => {
    if (!opening) void SplashScreen.hideAsync().catch(() => {});
  }, [opening]);
  return (
    <SafeAreaProvider>
      <StatusBar barStyle={dark ? "light-content" : "dark-content"} />
      <View style={{ flex: 1, backgroundColor: colors.paper }}>
        {opening ? (
          <View style={{ flex: 1, justifyContent: "center" }}>
            <ActivityIndicator color={colors.green} />
          </View>
        ) : signedIn && closed ? (
          <Locked />
        ) : signedIn ? (
          <Failure key={generation}>{gated ? <Gate /> : <Dashboard />}</Failure>
        ) : locked ? (
          <VaultBusy />
        ) : (
          <Auth />
        )}
      </View>
    </SafeAreaProvider>
  );
}
