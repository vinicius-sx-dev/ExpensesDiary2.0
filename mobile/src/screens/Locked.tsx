import React, { useCallback, useEffect, useState } from "react";
import { Text, View } from "react-native";
import { Icon } from "../components/Icon";
import { Button, ErrorBox, colors, styles } from "../components/ui";
import { canLock, confirmOwner, useLock } from "../lib/lock";
import { useAuth } from "../stores/auth";

/** Nothing of the account is drawn, or loaded, while this screen is open. */
export function Locked() {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const ask = useCallback(async () => {
    setBusy(true);
    setError(null);
    if (await confirmOwner("Abrir o ExpensesDiary")) useLock.getState().open();
    else
      setError(
        (await canLock().catch(() => true))
          ? "Não foi possível confirmar que é você. Tente de novo."
          : "Este aparelho está sem senha, digital ou rosto. Entre com e-mail e senha.",
      );
    setBusy(false);
  }, []);
  useEffect(() => {
    void ask();
  }, [ask]);
  return (
    <View
      style={{
        flex: 1,
        justifyContent: "center",
        padding: 24,
        gap: 16,
        width: "100%",
        maxWidth: 520,
        alignSelf: "center",
      }}
    >
      <Icon name="lock" size={40} color={colors.green} />
      <Text accessibilityRole="header" style={styles.title}>
        App bloqueado
      </Text>
      <Text style={styles.body}>
        Use sua digital, seu rosto ou a senha do aparelho para continuar.
      </Text>
      <ErrorBox message={error} />
      <Button
        label="Desbloquear"
        icon="lock"
        busy={busy}
        onPress={() => void ask()}
      />
      <Button
        label="Entrar com e-mail e senha"
        secondary
        onPress={() => {
          void useAuth
            .getState()
            .clear()
            .catch(() => {})
            .finally(() => useLock.getState().open());
        }}
      />
    </View>
  );
}
