import React, { useEffect, useState } from "react";
import { ActivityIndicator, StatusBar, Text, View } from "react-native";
import { useFonts } from "expo-font";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { Button, colors, styles } from "./src/components/ui";
import { Auth } from "./src/screens/Auth";
import { Dashboard } from "./src/screens/Dashboard";
import { useAuth } from "./src/stores/auth";

/** The saved session could not be read: offer to try again instead of logging out. */
function Locked() {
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
  const generation = useAuth((s) => s.generation);
  const [fonts, fontError] = useFonts({
    Gabarito: require("./assets/fonts/Gabarito-Bold.ttf"),
  });
  // The font is a detail: never hold the app for it.
  const [waited, setWaited] = useState(false);
  useEffect(() => {
    void useAuth.getState().hydrate();
    const timer = setTimeout(() => setWaited(true), 500);
    return () => clearTimeout(timer);
  }, []);
  return (
    <SafeAreaProvider>
      <StatusBar barStyle="dark-content" />
      <View style={{ flex: 1, backgroundColor: colors.paper }}>
        {!ready || !(fonts || fontError || waited) ? (
          <View style={{ flex: 1, justifyContent: "center" }}>
            <ActivityIndicator color={colors.green} />
          </View>
        ) : signedIn ? (
          <Dashboard key={generation} />
        ) : locked ? (
          <Locked />
        ) : (
          <Auth />
        )}
      </View>
    </SafeAreaProvider>
  );
}
