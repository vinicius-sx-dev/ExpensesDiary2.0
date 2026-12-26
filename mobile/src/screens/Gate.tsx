import React, { useCallback, useEffect, useState } from "react";
import { ScrollView, Text } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { Birth, BirthFields, birthAnswer } from "../components/BirthFields";
import { Brand } from "../components/Brand";
import {
  Button,
  Card,
  ErrorBox,
  Field,
  Placeholder,
  colors,
  styles,
} from "../components/ui";
import { api } from "../lib/api";
import { Me, day } from "../lib/family";
import { useGate } from "../stores/gate";
import { Settings } from "./Settings";

/** The account exists, but the server still waits for something before showing any data. */
export function Gate() {
  const [me, setMe] = useState<Me | null>(null);
  const [birth, setBirth] = useState<Birth>({ date: "", guardian: "" });
  const [email, setEmail] = useState("");
  const [changing, setChanging] = useState(false);
  const [settings, setSettings] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    const value = await api<Me>("/family/me");
    if (value.state === "ok") useGate.setState({ code: null });
    else {
      useGate.setState({ code: value.state });
      setMe(value);
    }
    return value;
  }, []);
  const run = useCallback(async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    setMessage("");
    try {
      await work();
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }, []);
  useEffect(() => {
    void run(load);
  }, [run, load]);

  const again = (
    <Button
      label="Verificar de novo"
      icon="undo"
      secondary
      busy={busy}
      onPress={() =>
        void run(async () => {
          if ((await load()).state !== "ok")
            setMessage("Ainda não mudou. Tente mais tarde.");
        })
      }
    />
  );
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.paper }}>
      <ScrollView
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={{
          padding: 24,
          paddingBottom: 48,
          gap: 20,
          maxWidth: 520,
          width: "100%",
          alignSelf: "center",
        }}
      >
        <Brand />
        <ErrorBox message={error} />
        {!me ? (
          error ? (
            again
          ) : (
            <Placeholder lines={1} />
          )
        ) : me.state === "birth_required" ? (
          <>
            <Text accessibilityRole="header" style={styles.title}>
              Quando você nasceu?
            </Text>
            <Text style={styles.body}>
              Usamos sua idade para mostrar o app certo para você. A data fica
              criptografada e não pode ser trocada depois.
            </Text>
            <BirthFields value={birth} onChange={setBirth} />
            <Button
              label="Continuar"
              busy={busy}
              onPress={() =>
                void run(async () => {
                  await api("/family/birth", "POST", birthAnswer(birth));
                  await load();
                })
              }
            />
          </>
        ) : me.state === "guardian_required" ? (
          <>
            <Text accessibilityRole="header" style={styles.title}>
              Falta seu responsável autorizar
            </Text>
            {me.invite ? (
              <Text style={styles.body}>
                Enviamos o pedido para {me.invite.email}. Ele vale até{" "}
                {day(me.invite.expires_at)}.
              </Text>
            ) : (
              <Text style={styles.body}>
                Informe o e-mail do seu responsável para enviarmos o pedido.
              </Text>
            )}
            <Card>
              <Text accessibilityRole="header" style={styles.h2}>
                O que essa pessoa precisa fazer
              </Text>
              <Text style={styles.body}>
                1. Instalar a Caderneta.{"\n"}2. Entrar ou criar a conta com o
                e-mail que recebeu o pedido.{"\n"}3. Abrir Configurações e
                depois Família.
              </Text>
            </Card>
            <Text style={styles.muted}>
              Sem autorização, a conta é apagada sozinha. Nada do que você
              registrar fica guardado antes disso.
            </Text>
            {message ? (
              <Text accessibilityRole="alert" style={styles.body}>
                {message}
              </Text>
            ) : null}
            {again}
            {changing || !me.invite ? (
              <>
                <Field
                  label="E-mail do seu responsável"
                  value={email}
                  onChangeText={setEmail}
                  autoCapitalize="none"
                  keyboardType="email-address"
                  maxLength={320}
                />
                <Button
                  label="Enviar pedido"
                  busy={busy}
                  disabled={!email.trim()}
                  onPress={() =>
                    void run(async () => {
                      const { sent } = await api<{ sent: boolean }>(
                        "/family/invite",
                        "POST",
                        { guardian_email: email.trim() },
                      );
                      await load();
                      setChanging(false);
                      setMessage(
                        sent
                          ? "Pedido enviado."
                          : "O pedido foi criado, mas o e-mail não saiu. Peça para seu responsável abrir o app.",
                      );
                    })
                  }
                />
              </>
            ) : (
              <Button
                label="Reenviar ou trocar o e-mail"
                quiet
                onPress={() => setChanging(true)}
              />
            )}
          </>
        ) : (
          <>
            <Text accessibilityRole="header" style={styles.title}>
              Sua conta está em pausa
            </Text>
            <Text style={styles.body}>
              {me.guardian
                ? `${me.guardian.name} pausou sua conta. Seus registros continuam guardados. Converse com essa pessoa para voltar a usar.`
                : "Seu responsável pausou sua conta. Seus registros continuam guardados."}
            </Text>
            {message ? (
              <Text accessibilityRole="alert" style={styles.body}>
                {message}
              </Text>
            ) : null}
            {again}
          </>
        )}
        <Button
          label="Sair, copiar ou apagar meus dados"
          quiet
          onPress={() => setSettings(true)}
        />
      </ScrollView>
      {settings ? (
        <Settings limited onClose={() => setSettings(false)} />
      ) : null}
    </SafeAreaView>
  );
}
