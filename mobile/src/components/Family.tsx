import React, { useCallback, useEffect, useState } from "react";
import { Switch, Text, View } from "react-native";
import { api } from "../lib/api";
import {
  Guardian,
  Invitation,
  Minor,
  actions,
  day,
  useFamily,
} from "../lib/family";
import { ArchivePage, saveArchive } from "../lib/saveFile";
import { maskCpf, money } from "../lib/types";
import { toast } from "./Toast";
import {
  Button,
  Card,
  Choices,
  Confirm,
  ErrorBox,
  Field,
  Progress,
  Sheet,
  styles,
} from "./ui";

function List({ title, items }: { title: string; items: string[] }) {
  return (
    <View style={{ gap: 4 }}>
      <Text style={[styles.body, { fontWeight: "700" }]}>{title}</Text>
      {items.map((item) => (
        <Text key={item} style={styles.body}>
          • {item}
        </Text>
      ))}
    </View>
  );
}
function Toggle({
  label,
  detail,
  value,
  disabled = false,
  onChange,
}: {
  label: string;
  detail?: string;
  value: boolean;
  disabled?: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <View style={styles.row}>
      <View style={{ flex: 1 }}>
        <Text style={styles.body}>{label}</Text>
        {detail ? <Text style={styles.muted}>{detail}</Text> : null}
      </View>
      <Switch
        accessibilityLabel={label}
        accessibilityHint={detail}
        value={value}
        disabled={disabled}
        onValueChange={onChange}
      />
    </View>
  );
}

/** What the teenager sees: who follows the account, what is visible and what was done. */
function Watched({ guardian }: { guardian: Guardian }) {
  return (
    <Card>
      <Text style={[styles.body, { fontWeight: "700" }]}>
        {guardian.name} acompanha sua conta
      </Text>
      <Text style={styles.muted}>Desde {day(guardian.since)}</Text>
      <List title="Essa pessoa vê" items={guardian.sees} />
      <Text style={styles.body}>
        Ela não vê cada compra na tela, mas pode baixar uma cópia completa dos
        seus dados. Quando isso acontece, aparece na lista abaixo.
      </Text>
      <List title="Só depois dos 18 anos" items={guardian.blocked} />
      <Text style={styles.body}>
        Conexão com banco: {guardian.bank_allowed ? "liberada" : "não liberada"}
        .
      </Text>
      <View style={{ gap: 4 }}>
        <Text style={[styles.body, { fontWeight: "700" }]}>O que já fez</Text>
        {guardian.events.map((event, index) => (
          <Text key={index} style={styles.body}>
            {day(event.at)}: {actions[event.action] ?? event.action}
          </Text>
        ))}
      </View>
    </Card>
  );
}

const relations = [
  { id: "mae", label: "Mãe" },
  { id: "pai", label: "Pai" },
  { id: "tutor", label: "Tutela" },
  { id: "guarda", label: "Guarda" },
] as const;
type Relation = (typeof relations)[number]["id"];

function Accept({
  invitation,
  onClose,
  onDone,
}: {
  invitation: Invitation;
  onClose: () => void;
  onDone: () => void;
}) {
  const [name, setName] = useState("");
  const [cpf, setCpf] = useState("");
  const [password, setPassword] = useState("");
  const [relation, setRelation] = useState<Relation | "">("");
  const [guardian, setGuardian] = useState(false);
  const [data, setData] = useState(false);
  const [bank, setBank] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ready =
    name.trim().length >= 5 &&
    cpf.length === 14 &&
    password &&
    relation &&
    guardian &&
    data;
  return (
    <Sheet title={`Autorizar ${invitation.name}`} onClose={onClose}>
      <Text style={styles.body}>
        {invitation.name} tem {invitation.age} anos e quer usar a Caderneta para
        registrar gastos, criar objetivos e aprender sobre dinheiro. Guardamos o
        que for registrado, criptografado, até você ou a pessoa apagar. Não
        vendemos dados e não mostramos anúncios.
      </Text>
      <List title="Você vai ver" items={invitation.sees} />
      <List title="Fica bloqueado até os 18 anos" items={invitation.blocked} />
      <Text style={styles.body}>
        Você pode pausar, baixar uma cópia, apagar a conta ou retirar a
        autorização quando quiser. {invitation.name} é avisado dentro do app.
      </Text>
      <Field
        label="Seu nome completo, como no CPF"
        value={name}
        onChangeText={setName}
        maxLength={120}
        autoComplete="name"
      />
      <Field
        label="Seu CPF"
        value={cpf}
        onChangeText={(text) => setCpf(maskCpf(text))}
        keyboardType="number-pad"
        maxLength={14}
        autoComplete="off"
      />
      <Text style={styles.muted}>
        Conferimos CPF, nome e nascimento no registro oficial da Receita
        Federal, pelo Serpro. O número não fica guardado.
      </Text>
      <Text style={[styles.body, { fontWeight: "600" }]}>
        Qual é sua relação com {invitation.name}?
      </Text>
      <Choices
        items={[...relations]}
        value={relation as Relation}
        onChange={setRelation}
      />
      <Toggle
        label={`Declaro que sou responsável legal por ${invitation.name}`}
        value={guardian}
        onChange={setGuardian}
      />
      <Toggle
        label="Autorizo o uso dos dados como explicado acima"
        value={data}
        onChange={setData}
      />
      <Toggle
        label="Liberar também a conexão com banco"
        detail="Opcional. Você pode mudar depois."
        value={bank}
        onChange={setBank}
      />
      <Field
        label="Sua senha da Caderneta"
        value={password}
        onChangeText={setPassword}
        secureTextEntry
        maxLength={128}
        autoComplete="current-password"
      />
      <ErrorBox message={error} />
      <Button
        label="Autorizar conta"
        busy={busy}
        disabled={!ready}
        onPress={async () => {
          setBusy(true);
          setError(null);
          try {
            await api(
              `/family/invitations/${invitation.minor_id}/accept`,
              "POST",
              {
                password,
                legal_name: name.trim(),
                cpf,
                relationship: relation,
                is_guardian: true,
                accepts_data_use: true,
                version: invitation.version,
                bank_allowed: bank,
              },
            );
            toast("Conta autorizada");
            onDone();
          } catch (cause) {
            setError((cause as Error).message);
            setBusy(false);
          }
        }}
      />
    </Sheet>
  );
}

/** Copying and erasing show or destroy everything, so they ask for the password first. */
function Danger({
  minor,
  onClose,
  onDone,
}: {
  minor: Minor;
  onClose: () => void;
  onDone: () => void;
}) {
  const [password, setPassword] = useState("");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Sheet title={`Dados de ${minor.name}`} onClose={onClose}>
      {challenge ? (
        <>
          <Text style={styles.body}>
            Enviamos um código ao seu e-mail. Ao confirmar, a conta de{" "}
            {minor.name} e todos os registros são apagados para sempre.
          </Text>
          <Field
            label="Código de privacidade"
            value={code}
            onChangeText={setCode}
            keyboardType="number-pad"
            maxLength={6}
          />
          <Button
            label="Apagar definitivamente"
            danger
            busy={busy}
            disabled={code.length !== 6}
            onPress={() =>
              void run(async () => {
                await api("/privacy/confirm", "POST", {
                  challenge_id: challenge,
                  code,
                });
                toast("Conta apagada");
                onDone();
              })
            }
          />
        </>
      ) : (
        <>
          <Field
            label="Sua senha da Caderneta"
            value={password}
            onChangeText={setPassword}
            secureTextEntry
            maxLength={128}
            autoComplete="current-password"
          />
          <Text style={styles.body}>
            A cópia inclui cada compra registrada. {minor.name} vai ver que você
            baixou.
          </Text>
          <Button
            label="Baixar cópia dos dados"
            secondary
            busy={busy}
            disabled={!password}
            onPress={() =>
              void run(() =>
                saveArchive(
                  (cursor) =>
                    api<ArchivePage>(
                      `/family/minors/${minor.minor_id}/export` +
                        (cursor ? "?cursor=" + encodeURIComponent(cursor) : ""),
                      "POST",
                      { password },
                    ),
                  "caderneta-copia-familia.json",
                ),
              )
            }
          />
          <Text style={styles.body}>
            Apagar é definitivo. Baixe uma cópia antes, se quiser guardar algo.
          </Text>
          <Button
            label={`Apagar a conta de ${minor.name}`}
            danger
            busy={busy}
            disabled={!password}
            onPress={() =>
              void run(async () => {
                const { challenge_id } = await api<{ challenge_id: string }>(
                  "/privacy/challenge",
                  "POST",
                  {
                    purpose: "minor_erase",
                    password,
                    minor_id: minor.minor_id,
                  },
                );
                setPassword("");
                setChallenge(challenge_id);
              })
            }
          />
        </>
      )}
      <ErrorBox message={error} />
    </Sheet>
  );
}

function MinorCard({
  minor,
  reload,
}: {
  minor: Minor;
  reload: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState(false);
  const [withdraw, setWithdraw] = useState(false);
  const { summary } = minor;
  const change = async (value: {
    paused?: boolean;
    bank_allowed?: boolean;
  }) => {
    setBusy(true);
    setError(null);
    try {
      await api(`/family/minors/${minor.minor_id}`, "PATCH", value);
      await reload();
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card>
      <Text style={[styles.body, { fontWeight: "700" }]}>{minor.name}</Text>
      <Text style={styles.body}>
        Neste mês, entrou {money(summary.income_cents)} e saiu{" "}
        {money(summary.expense_cents)}. Saldo registrado:{" "}
        {money(summary.available_cents)}.
      </Text>
      {summary.goals.map((goal, index) => (
        <View key={index} style={{ gap: 6 }}>
          <Text style={styles.body}>
            {goal.title}: {money(goal.saved_cents)}
            {goal.target_cents ? ` de ${money(goal.target_cents)}` : ""}
          </Text>
          {goal.target_cents ? (
            <Progress
              value={(goal.saved_cents / goal.target_cents) * 100}
              label={`Progresso de ${goal.title}`}
            />
          ) : null}
        </View>
      ))}
      <Toggle
        label={`Pausar a conta de ${minor.name}`}
        detail="Os registros continuam guardados."
        value={minor.paused}
        disabled={busy}
        onChange={(paused) => void change({ paused })}
      />
      <Toggle
        label="Permitir conexão com banco"
        detail="Ao desligar, as conexões atuais são encerradas."
        value={minor.bank_allowed}
        disabled={busy}
        onChange={(bank_allowed) => void change({ bank_allowed })}
      />
      <ErrorBox message={error} />
      <Button
        label="Baixar ou apagar dados"
        secondary
        onPress={() => setData(true)}
      />
      <Button
        label="Retirar autorização"
        quiet
        onPress={() => setWithdraw(true)}
      />
      {data ? (
        <Danger
          minor={minor}
          onClose={() => setData(false)}
          onDone={() => {
            setData(false);
            void reload().catch(() => {});
          }}
        />
      ) : null}
      {withdraw ? (
        <Confirm
          title={`Retirar a autorização de ${minor.name}?`}
          action="Retirar autorização"
          keep="Manter autorização"
          message="A conta para de funcionar agora e é apagada em 30 dias, se nenhum responsável autorizar de novo."
          onClose={() => setWithdraw(false)}
          onConfirm={async () => {
            await api(
              `/family/minors/${minor.minor_id}/authorization`,
              "DELETE",
            );
            await reload();
          }}
        />
      ) : null}
    </Card>
  );
}

export function Family() {
  const { data: me } = useFamily();
  const [minors, setMinors] = useState<Minor[]>([]);
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [accepting, setAccepting] = useState<Invitation | null>(null);
  const [declining, setDeclining] = useState<Invitation | null>(null);
  const [error, setError] = useState<string | null>(null);
  const adult = !!me && !me.minor;
  const load = useCallback(async () => {
    const [list, waiting] = await Promise.all([
      api<Minor[]>("/family/minors"),
      api<Invitation[]>("/family/invitations"),
    ]);
    setMinors(list);
    setInvitations(waiting);
  }, []);
  useEffect(() => {
    if (adult) load().catch((cause: Error) => setError(cause.message));
  }, [adult, load]);
  if (!me) return null;
  if (
    !me.minor &&
    !me.minors_available &&
    !minors.length &&
    !invitations.length
  )
    return null;
  return (
    <View style={{ gap: 14 }}>
      <Text accessibilityRole="header" style={styles.h2}>
        Família
      </Text>
      <ErrorBox message={error} />
      {me.guardian ? <Watched guardian={me.guardian} /> : null}
      {adult && !minors.length && !invitations.length ? (
        <Text style={styles.muted}>
          Quando alguém de 12 a 17 anos informar seu e-mail como responsável, o
          pedido de autorização aparece aqui.
        </Text>
      ) : null}
      {invitations.map((item) => (
        <Card key={item.minor_id}>
          <Text style={styles.body}>
            {item.name}, {item.age} anos, pede sua autorização para usar a
            Caderneta.
          </Text>
          <Button label="Analisar pedido" onPress={() => setAccepting(item)} />
          <Button
            label="Recusar pedido"
            quiet
            onPress={() => setDeclining(item)}
          />
        </Card>
      ))}
      {minors.map((minor) => (
        <MinorCard key={minor.minor_id} minor={minor} reload={load} />
      ))}
      {accepting ? (
        <Accept
          invitation={accepting}
          onClose={() => setAccepting(null)}
          onDone={() => {
            setAccepting(null);
            void load().catch(() => {});
          }}
        />
      ) : null}
      {declining ? (
        <Confirm
          title={`Recusar o pedido de ${declining.name}?`}
          action="Recusar pedido"
          keep="Voltar"
          message="A conta não vai funcionar e será apagada, se outro responsável não autorizar."
          onClose={() => setDeclining(null)}
          onConfirm={async () => {
            await api(
              `/family/invitations/${declining.minor_id}/decline`,
              "POST",
            );
            await load();
          }}
        />
      ) : null}
    </View>
  );
}
