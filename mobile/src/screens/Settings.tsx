import React, { useEffect, useState } from "react";
import { Platform, Text, View } from "react-native";
import * as Crypto from "expo-crypto";
import { Directory, File, Paths } from "expo-file-system";
import * as Sharing from "expo-sharing";
import { Icon } from "../components/Icon";
import { toast } from "../components/Toast";
import {
  Button,
  Card,
  ErrorBox,
  DateField,
  Field,
  Sheet,
  colors,
  styles,
} from "../components/ui";
import { clearLocalAlerts } from "../lib/notifications";
import { api } from "../lib/api";
import { useLook } from "../lib/look";
import { stepOutside } from "../lib/lock";
import { LegalLinks } from "../components/LegalLinks";
import { LookSettings } from "../components/LookSettings";
import { isoDate } from "../lib/types";
import { useAuth } from "../stores/auth";

type ExportFile = { filename: string; mime: string; content: string };
type Session = {
  id: string;
  expires_at: number;
  current: boolean;
  device: string;
  last_used_at: number;
};
type Profile = { name: string; email: string };

async function saveExport(data: ExportFile) {
  if (Platform.OS === "web") {
    const url = URL.createObjectURL(
      new Blob([data.content], { type: data.mime }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = data.filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    return;
  }
  if (!(await Sharing.isAvailableAsync()))
    throw new Error("Compartilhamento indisponível neste aparelho.");
  const folder = new Directory(Paths.cache, "exports-" + Crypto.randomUUID());
  folder.create();
  try {
    const file = new File(folder, data.filename);
    file.create();
    file.write(data.content);
    await stepOutside(() =>
      Sharing.shareAsync(file.uri, { mimeType: data.mime }),
    );
  } finally {
    folder.delete();
  }
}

export function Settings({ onClose }: { onClose: () => void }) {
  useLook((s) => s.epoch);
  const [password, setPassword] = useState("");
  const [email, setEmail] = useState("");
  const [otp, setOtp] = useState("");
  const [action, setAction] = useState<{
    purpose: "email" | "erase";
    challenge_id: string;
  } | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [name, setName] = useState("");
  const [sessions, setSessions] = useState<Session[]>([]);
  const [busy, setBusy] = useState(false);
  const [stuck, setStuck] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  useEffect(() => {
    let mounted = true;
    Promise.all([api<Profile>("/auth/me"), api<Session[]>("/auth/sessions")])
      .then(([user, devices]) => {
        if (mounted) {
          setProfile(user);
          setName(user.name);
          setSessions(devices);
        }
      })
      .catch((cause) => {
        if (mounted) setError((cause as Error).message);
      });
    return () => {
      mounted = false;
    };
  }, []);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    setMessage("");
    try {
      await action();
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function requestAction(purpose: "email" | "erase") {
    return run(async () => {
      const response = await api<{ challenge_id: string }>(
        "/privacy/challenge",
        "POST",
        {
          purpose,
          password,
          ...(purpose === "email" ? { new_email: email.trim() } : {}),
        },
      );
      setPassword("");
      setOtp("");
      setAction({ purpose, challenge_id: response.challenge_id });
    });
  }

  async function exportArchive() {
    const data: Record<string, unknown[]> = {};
    let cursor: string | null = null;
    do {
      const page: {
        section: string;
        items: unknown[];
        next_cursor: string | null;
      } = await api(
        "/privacy/archive" +
          (cursor ? "?cursor=" + encodeURIComponent(cursor) : ""),
      );
      (data[page.section] ??= []).push(...page.items);
      cursor = page.next_cursor;
    } while (cursor);
    await saveExport({
      filename: "expenses-diary-archive.json",
      mime: "application/json",
      content: JSON.stringify(data),
    });
    setMessage("Arquivo pessoal preparado.");
  }

  async function exportData(format: "csv" | "json") {
    const filters = new URLSearchParams({ format });
    if (start.trim()) filters.set("start", isoDate(start.trim()));
    if (end.trim()) filters.set("end", isoDate(end.trim()));
    await saveExport(
      await api<ExportFile>("/privacy/export?" + filters.toString()),
    );
    setMessage("Arquivo preparado.");
  }

  async function leave(onlyHere = false) {
    setBusy(true);
    setError(null);
    try {
      if (!onlyHere) await api("/auth/logout", "POST");
      await clearLocalAlerts().catch(() => {});
      await useAuth.getState().clear();
    } catch {
      setStuck(true);
      setError(
        onlyHere
          ? "Não foi possível remover a sessão do armazenamento do aparelho."
          : "Sem conexão com o servidor para encerrar a sessão. Tente de novo, ou saia só deste aparelho: a sessão no servidor continua válida até expirar.",
      );
      setBusy(false);
    }
  }

  return (
    <Sheet title="Configurações" onClose={onClose}>
      <ErrorBox message={error} />
      {stuck ? (
        <Button
          label="Sair somente deste aparelho"
          secondary
          onPress={() => void leave(true)}
        />
      ) : null}
      {message ? (
        <Text accessibilityRole="alert" style={styles.body}>
          {message}
        </Text>
      ) : null}
      {profile ? (
        <>
          <Text style={styles.muted}>{profile.email}</Text>
          <Field
            label="Nome do perfil"
            value={name}
            onChangeText={setName}
            maxLength={120}
          />
          <Button
            label="Salvar nome"
            busy={busy}
            onPress={() =>
              run(async () => {
                await api("/auth/me", "PATCH", { name: name.trim() });
                setMessage("Nome atualizado.");
              })
            }
          />
        </>
      ) : null}
      <LookSettings />
      <Text style={styles.h2}>Exportar dados financeiros</Text>
      <DateField label="Início · opcional" value={start} onChange={setStart} />
      <DateField label="Fim · opcional" value={end} onChange={setEnd} />
      <Button
        label="Exportar CSV"
        secondary
        busy={busy}
        onPress={() => run(() => exportData("csv"))}
      />
      <Button
        label="Exportar JSON"
        secondary
        busy={busy}
        onPress={() => run(() => exportData("json"))}
      />
      <Button
        label="Exportar arquivo pessoal completo"
        secondary
        busy={busy}
        onPress={() => run(exportArchive)}
      />
      <Text accessibilityRole="header" style={styles.h2}>
        Aparelhos conectados
      </Text>
      <Text style={styles.muted}>
        Você continua conectado enquanto usar o app. Depois de 30 dias sem
        abrir, ou a cada 6 meses, pedimos um novo código por e-mail.
      </Text>
      {sessions.map((session) => (
        <Card key={session.id}>
          <View style={styles.row}>
            <Icon name="phone" color={colors.green} />
            <View style={{ flex: 1 }}>
              <Text style={[styles.body, { fontWeight: "700" }]}>
                {session.device || "Aparelho sem nome"}
              </Text>
              <Text style={styles.muted}>
                {session.current
                  ? "Este aparelho"
                  : `Usado por último em ${new Date(session.last_used_at * 1000).toLocaleDateString("pt-BR")}`}
              </Text>
            </View>
          </View>
          {!session.current ? (
            <Button
              label={`Desconectar ${session.device || "aparelho"}`}
              secondary
              busy={busy}
              onPress={() =>
                run(async () => {
                  await api(`/auth/sessions/${session.id}`, "DELETE");
                  setSessions((all) =>
                    all.filter((item) => item.id !== session.id),
                  );
                  toast("Aparelho desconectado");
                })
              }
            />
          ) : null}
        </Card>
      ))}
      <Button
        label="Sair deste aparelho"
        icon="logout"
        secondary
        busy={busy}
        onPress={() => void leave()}
      />
      <Button
        label="Sair de todos os dispositivos"
        secondary
        busy={busy}
        onPress={() =>
          run(async () => {
            await api("/auth/logout-all", "POST");
            await clearLocalAlerts().catch(() => {});
            await useAuth.getState().clear();
          })
        }
      />
      <Text style={styles.h2}>Privacidade e acesso</Text>
      <LegalLinks />
      {!action ? (
        <>
          <Field
            label="Senha atual"
            secureTextEntry
            value={password}
            onChangeText={setPassword}
            maxLength={128}
          />
          <Field
            label="Novo e-mail"
            autoCapitalize="none"
            value={email}
            onChangeText={setEmail}
            keyboardType="email-address"
          />
          <Button
            label="Verificar novo e-mail"
            disabled={!password || !email.trim()}
            busy={busy}
            onPress={() => requestAction("email")}
          />
          <Text style={styles.muted}>
            A exclusão é permanente. Exporte seus dados antes de confirmar.
          </Text>
          <Button
            label="Solicitar exclusão da conta"
            danger
            disabled={!password}
            busy={busy}
            onPress={() => requestAction("erase")}
          />
        </>
      ) : (
        <>
          <Text style={styles.body}>
            {action.purpose === "erase"
              ? "O código enviado ao seu e-mail autoriza apagar todos os dados da conta."
              : "Enviamos um código ao novo e-mail. A confirmação encerra todas as sessões."}
          </Text>
          <Field
            label="Código de privacidade"
            value={otp}
            onChangeText={setOtp}
            keyboardType="number-pad"
            maxLength={6}
          />
          <Button
            label={
              action.purpose === "erase"
                ? "Excluir definitivamente"
                : "Confirmar troca de e-mail"
            }
            busy={busy}
            disabled={otp.length !== 6}
            danger={action.purpose === "erase"}
            onPress={() =>
              run(async () => {
                await api("/privacy/confirm", "POST", {
                  challenge_id: action.challenge_id,
                  code: otp,
                });
                await useAuth.getState().clear();
              })
            }
          />
          <Button
            label="Cancelar"
            secondary
            disabled={busy}
            onPress={() => {
              setOtp("");
              setAction(null);
            }}
          />
        </>
      )}
    </Sheet>
  );
}
