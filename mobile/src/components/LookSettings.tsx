import React, { useState } from "react";
import { Switch, Text, View } from "react-native";
import { canLock, confirmOwner, lockSupported } from "../lib/lock";
import { Theme, useLook } from "../lib/look";
import { Choices, ErrorBox, styles } from "./ui";

function Toggle({
  label,
  detail,
  value,
  onChange,
}: {
  label: string;
  detail?: string;
  value: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <View style={[styles.row, { minHeight: 48 }]}>
      <View style={{ flex: 1 }}>
        <Text style={styles.body}>{label}</Text>
        {detail ? <Text style={styles.muted}>{detail}</Text> : null}
      </View>
      <Switch
        value={value}
        onValueChange={onChange}
        accessibilityLabel={label}
      />
    </View>
  );
}

export function LookSettings() {
  const look = useLook();
  const [error, setError] = useState<string | null>(null);
  const change = (value: Parameters<typeof look.change>[0]) => {
    setError(null);
    look
      .change(value)
      .catch(() =>
        setError("Não foi possível guardar esta escolha no aparelho."),
      );
  };
  async function lock(on: boolean) {
    setError(null);
    if (on && !(await canLock()))
      return setError(
        "Primeiro crie uma senha, digital ou rosto nas configurações do aparelho.",
      );
    // Turning it off also asks, so that someone holding the open phone cannot do it.
    if (await confirmOwner(on ? "Ativar o bloqueio" : "Desativar o bloqueio"))
      change(on ? { lock: true, shield: true } : { lock: false });
  }
  return (
    <>
      <Text accessibilityRole="header" style={styles.h2}>
        Aparência
      </Text>
      <Choices<Theme>
        items={[
          { id: "system", label: "Igual ao aparelho" },
          { id: "light", label: "Claro" },
          { id: "dark", label: "Escuro" },
        ]}
        value={look.theme}
        onChange={(theme) => change({ theme })}
      />
      <Text accessibilityRole="header" style={styles.h2}>
        Privacidade na tela
      </Text>
      <Toggle
        label="Esconder valores"
        detail="Também pelo olho na tela Hoje."
        value={look.hidden}
        onChange={(hidden) => change({ hidden })}
      />
      {lockSupported ? (
        <>
          <Toggle
            label="Pedir digital, rosto ou senha para abrir"
            value={look.lock}
            onChange={(on) => void lock(on)}
          />
          {look.lock ? (
            <Choices
              items={[
                { id: "0", label: "Ao sair do app" },
                { id: "60", label: "Depois de 1 minuto" },
                { id: "300", label: "Depois de 5 minutos" },
              ]}
              value={String(look.lockAfter)}
              onChange={(value) => change({ lockAfter: Number(value) })}
            />
          ) : null}
          <Toggle
            label="Proteger na lista de apps recentes"
            detail="No Android, também impede capturas de tela."
            value={look.shield}
            onChange={(shield) => change({ shield })}
          />
        </>
      ) : (
        <Text style={styles.muted}>
          O bloqueio por digital ou rosto funciona no aplicativo do celular.
        </Text>
      )}
      <ErrorBox message={error} />
    </>
  );
}
