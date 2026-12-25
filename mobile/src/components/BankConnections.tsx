import React, { useCallback, useEffect, useRef, useState } from "react";
import { Platform, Switch, Text, View } from "react-native";
import { api } from "../lib/api";
import { useCached } from "../lib/cache";
import { money } from "../lib/types";
import { useFinance } from "../stores/finance";
import { PluggyWidget } from "./PluggyWidget";
import { Button, Card, Choices, Confirm, ErrorBox, Sheet, styles } from "./ui";

type Connection = {
  id: string;
  bank: string;
  state: "ok" | "syncing" | "error" | "reconnect" | "action" | "choose_account";
  synced_at: number | null;
  reviews: number;
  loans: {
    name: string;
    payroll: boolean;
    monthly_percent: number | null;
    cet_percent: number | null;
    balance_cents: number | null;
    remaining_installments: number | null;
  }[];
  accounts: {
    id: string;
    type: "BANK" | "CREDIT";
    balance_cents: number;
    account_id: number | null;
  }[];
};
type Review = {
  id: string;
  reason: string;
  on_date: string;
  amount_cents: number;
  kind: "income" | "expense";
  merchant: string | null;
  account: string | null;
  actions: string[];
  candidate: { on_date: string; category: string; description: string } | null;
};

const states: Record<Connection["state"], string> = {
  ok: "Atualizada",
  syncing: "Buscando movimentações…",
  error: "Não atualizou. Vamos tentar de novo.",
  reconnect: "Precisa ser autorizada novamente",
  action: "O banco espera uma ação sua",
  choose_account: "Escolha a conta do diário",
};
const reasons: Record<string, string> = {
  duplicate: "Parece ser algo que você já registrou.",
  own_transfer: "Parece uma transferência entre contas suas.",
  card_payment:
    "Parece pagamento de fatura de um cartão que não está conectado.",
  changed: "O banco mudou esta movimentação.",
  removed: "O banco removeu esta movimentação.",
};
const actions: Record<string, string> = {
  same: "É a mesma",
  separate: "É outra, registrar",
  transfer: "Sim, é entre minhas contas",
  regular: "Não, registrar normalmente",
  ignore: "Já registro as compras do cartão",
  accept: "Entendi",
  keep: "Manter no diário",
  delete: "Remover do diário",
};

export function BankConnections() {
  const [connections, setConnections] = useState<Connection[]>([]);
  const [reviews, setReviews] = useState<Review[]>([]);
  const [consent, setConsent] = useState<{ item?: string } | null>(null);
  const [accepted, setAccepted] = useState(false);
  const [widget, setWidget] = useState<{
    token: string;
    sandbox: boolean;
    item?: string;
  } | null>(null);
  const [remove, setRemove] = useState<Connection | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const accounts = useFinance((s) => s.accounts);
  const alive = useRef(true);

  const status = useCached<{ enabled: boolean; allowed: boolean }>(
    "/openfinance/status",
    3_600_000,
  );
  const enabled = !!status.data?.enabled && status.data.allowed !== false;
  const load = useCallback(async () => {
    const items = await api<Connection[]>("/openfinance/items");
    if (!alive.current || !Array.isArray(items)) return [];
    setConnections(items);
    setReviews(
      items.some((i) => i.reviews)
        ? await api<Review[]>("/openfinance/reviews")
        : [],
    );
    return items;
  }, []);

  useEffect(() => {
    alive.current = true;
    load().catch(() => {});
    return () => {
      alive.current = false;
    };
  }, [load]);

  const syncing = connections.some((c) => c.state === "syncing");
  useEffect(() => {
    if (!syncing) return;
    const timer = setInterval(() => {
      load()
        .then((items) => {
          if (items.length && !items.some((i) => i.state === "syncing"))
            void useFinance.getState().load();
        })
        .catch(() => {});
    }, 5000);
    return () => clearInterval(timer);
  }, [syncing, load]);

  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (!enabled && !connections.length)
    return (
      <Card>
        <Text accessibilityRole="header" style={styles.h2}>
          Bancos conectados
        </Text>
        <Text style={styles.body}>
          {status.data?.allowed === false
            ? "Seu responsável precisa liberar a conexão com banco. Enquanto isso, registre à mão ou importe um extrato."
            : status.data
              ? "A conexão automática com bancos ainda não está ativa. Enquanto isso, importe o extrato em “Importar extrato ou nota”."
              : (status.error ?? "Verificando se a conexão está disponível…")}
        </Text>
      </Card>
    );
  return (
    <Card>
      <Text accessibilityRole="header" style={styles.h2}>
        Bancos conectados
      </Text>
      <Text style={styles.muted}>
        Suas contas e cartões entram no diário sozinhos, pelo Open Finance.
      </Text>
      <ErrorBox message={error} />
      {connections.map((c) => (
        <View key={c.id} style={{ gap: 8 }}>
          <Text style={[styles.body, { fontWeight: "700" }]}>{c.bank}</Text>
          <Text accessibilityLiveRegion="polite" style={styles.muted}>
            {states[c.state]}
            {c.synced_at
              ? ` · ${new Date(c.synced_at * 1000).toLocaleString("pt-BR")}`
              : ""}
          </Text>
          {c.accounts.map((a) => (
            <View key={a.id} style={{ gap: 6 }}>
              <Text style={styles.body}>
                {a.type === "CREDIT" ? "Cartão" : "Conta"} · saldo no banco:{" "}
                {money(a.balance_cents)}
              </Text>
              {a.account_id === null && c.state === "choose_account" ? (
                <>
                  <Text style={styles.body}>
                    Onde registrar? Continue uma conta que você já usa ou crie
                    outra.
                  </Text>
                  <Choices
                    items={[
                      { id: "new", label: "Criar nova" },
                      ...accounts
                        .filter((x) => x.id != null && !x.archived)
                        .map((x) => ({ id: String(x.id), label: x.label })),
                    ]}
                    value=""
                    onChange={(id) =>
                      run(async () => {
                        await api(`/openfinance/accounts/${a.id}`, "PUT", {
                          account_id: id === "new" ? null : Number(id),
                        });
                        await load();
                      })
                    }
                  />
                </>
              ) : null}
            </View>
          ))}
          {c.loans.map((loan, i) => (
            <Text key={i} style={styles.body}>
              {loan.name}
              {loan.balance_cents != null
                ? ` · falta ${money(loan.balance_cents)}`
                : ""}
              {loan.monthly_percent != null
                ? ` · ${loan.monthly_percent.toFixed(2).replace(".", ",")}% ao mês`
                : ""}
              {loan.payroll ? " · consignado" : ""}
            </Text>
          ))}
          <Button
            label={
              c.state === "reconnect" || c.state === "action"
                ? "Autorizar novamente"
                : "Atualizar agora"
            }
            secondary
            busy={busy}
            onPress={() =>
              c.state === "reconnect" || c.state === "action"
                ? setConsent({ item: c.id })
                : run(async () => {
                    await api(`/openfinance/items/${c.id}/sync`, "POST");
                    await load();
                  })
            }
          />
          <Button
            label={`Desconectar ${c.bank}`}
            secondary
            disabled={busy}
            onPress={() => setRemove(c)}
          />
        </View>
      ))}
      {reviews[0] ? (
        <View style={{ gap: 8 }}>
          <Text accessibilityRole="header" style={styles.h2}>
            {reviews.length === 1
              ? "Uma dúvida para você"
              : `${reviews.length} dúvidas para você`}
          </Text>
          <Text style={styles.body}>
            {reviews[0].on_date.split("-").reverse().join("/")} ·{" "}
            {reviews[0].kind === "income" ? "Entrada" : "Saída"} de{" "}
            {money(reviews[0].amount_cents)}
            {reviews[0].merchant ? ` · ${reviews[0].merchant}` : ""}
            {reviews[0].account ? ` · ${reviews[0].account}` : ""}
          </Text>
          <Text style={styles.body}>
            {reasons[reviews[0].reason]}
            {reviews[0].candidate
              ? ` Registro parecido: ${reviews[0].candidate.on_date.split("-").reverse().join("/")}${reviews[0].candidate.description ? `, ${reviews[0].candidate.description}` : ""}.`
              : ""}
          </Text>
          {reviews[0].actions.map((action) => (
            <Button
              key={action}
              label={actions[action] ?? action}
              secondary
              busy={busy}
              onPress={() =>
                run(async () => {
                  await api(`/openfinance/reviews/${reviews[0]!.id}`, "POST", {
                    action,
                  });
                  await load();
                  await useFinance.getState().load();
                })
              }
            />
          ))}
        </View>
      ) : null}
      {enabled ? (
        <Button
          label="Conectar um banco"
          icon="bank"
          busy={busy}
          onPress={() => setConsent({})}
        />
      ) : null}
      {consent ? (
        <Sheet
          title="Antes de conectar"
          onClose={() => {
            setConsent(null);
            setAccepted(false);
          }}
        >
          <Text style={styles.body}>
            Vamos ler contas, cartões, movimentações e empréstimos para montar
            seu diário e suas dicas. A conexão é feita pela Pluggy, na página do
            seu banco. Não vemos sua senha e não movimentamos dinheiro.
          </Text>
          <Text style={styles.body}>
            Nomes de pessoas em transferências, CPF e número da conta não são
            guardados. Você pode desconectar quando quiser.
          </Text>
          <View style={styles.row}>
            <Text style={[styles.body, { flex: 1 }]}>
              Autorizo a leitura desses dados
            </Text>
            <Switch
              accessibilityLabel="Autorizo a leitura desses dados"
              value={accepted}
              onValueChange={setAccepted}
            />
          </View>
          <Button
            label="Continuar para o banco"
            disabled={!accepted}
            busy={busy}
            onPress={() =>
              run(async () => {
                const item = consent.item;
                const value = await api<{ token: string; sandbox: boolean }>(
                  "/openfinance/connect-token",
                  "POST",
                  {
                    accepted: true,
                    return_to: Platform.OS === "web" ? "web" : "app",
                    ...(item ? { item_id: item } : {}),
                  },
                );
                setConsent(null);
                setAccepted(false);
                setWidget({ ...value, ...(item ? { item } : {}) });
              })
            }
          />
          <ErrorBox message={error} />
        </Sheet>
      ) : null}
      {widget ? (
        <PluggyWidget
          token={widget.token}
          sandbox={widget.sandbox}
          {...(widget.item ? { updateItem: widget.item } : {})}
          onClose={() => {
            setWidget(null);
            // The bank may have finished even if the last page was closed early.
            void load().catch(() => {});
          }}
          onError={(message) => {
            setWidget(null);
            setError(message);
          }}
          onSuccess={(item_id) => {
            setWidget(null);
            void run(async () => {
              await api("/openfinance/items", "POST", { item_id });
              await load();
            });
          }}
        />
      ) : null}
      {remove ? (
        <Confirm
          title={`Desconectar ${remove.bank}?`}
          action="Desconectar"
          message="A leitura do banco será encerrada. O que já está no diário continua."
          onClose={() => setRemove(null)}
          onConfirm={async () => {
            await api(`/openfinance/items/${remove.id}`, "DELETE");
            setRemove(null);
            await load();
          }}
        />
      ) : null}
    </Card>
  );
}
