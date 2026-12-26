import React, { useCallback, useEffect, useState } from "react";
import { Linking, Text, View } from "react-native";
import { api } from "../lib/api";
import { syncLocalAlerts } from "../lib/notifications";
import { changePreferences, loadPreferences } from "../lib/preferences";
import { useCached } from "../lib/cache";
import { Suggestion, Suggestions } from "../lib/suggestions";
import { monthTitle } from "../lib/days";
import { cents, money, veil } from "../lib/types";
import { Photo, PhotoName } from "./Photo";
import {
  Button,
  Card,
  Choices,
  Empty,
  ErrorBox,
  Field,
  Reveal,
  styles,
} from "./ui";

const photos: Record<string, PhotoName> = {
  fast_food: "snack",
  games: "games",
  travel: "beach",
};

function SuggestionCard({
  item,
  onMute,
}: {
  item: Suggestion;
  onMute: () => void;
}) {
  const [open, setOpen] = useState(false);
  const plan = item.alternative;
  const photo = photos[item.strategy];
  return (
    <Card>
      {photo ? (
        <View style={{ margin: -16, marginBottom: 2 }}>
          <Photo name={photo} height={132} radius={17} />
        </View>
      ) : null}
      <Text accessibilityRole="header" style={styles.h2}>
        {veil(item.title)}
      </Text>
      <Text style={styles.body}>{veil(item.body)}</Text>
      <Text style={styles.body}>
        Trocando {item.times_per_month}{" "}
        {item.times_per_month === 1 ? "vez" : "vezes"} por mês: cerca de{" "}
        {money(item.monthly_saving_cents)} a mais no mês
        {item.days_earlier
          ? `, e sua meta chega uns ${item.days_earlier} dias antes`
          : ""}
        .
      </Text>
      <Button
        label={open ? "Fechar passo a passo" : "Ver como fazer"}
        icon={open ? "close" : "down"}
        secondary
        onPress={() => setOpen(!open)}
      />
      {open ? (
        <Reveal>
          <Text style={[styles.body, { fontWeight: "700" }]}>
            {plan.name}
            {plan.portions ? ` · ${plan.portions} porções` : ""}
            {plan.minutes ? ` · ${plan.minutes} min` : ""}
          </Text>
          {plan.ingredients?.map((i) => (
            <Text key={i.name} style={styles.body}>
              • {String(i.quantity)} {i.unit} de {i.name} · cerca de{" "}
              {money(i.consumed_cents)}
            </Text>
          ))}
          <Text style={styles.body}>{plan.steps}</Text>
          {plan.allergens ? (
            <Text style={styles.muted}>Alérgenos: {plan.allergens}</Text>
          ) : null}
          {plan.low_cents != null && plan.high_cents != null ? (
            <Text style={styles.muted}>
              Faixa estimada: {money(plan.low_cents)} a {money(plan.high_cents)}
              . {veil(plan.note ?? "")}
            </Text>
          ) : (
            <Text style={styles.muted}>{veil(plan.note ?? "")}</Text>
          )}
          {plan.ingredients ? (
            <Button
              label="Procurar mercados perto de mim"
              secondary
              onPress={() =>
                void Linking.openURL(
                  "https://www.google.com/maps/search/?api=1&query=supermercado",
                )
              }
            />
          ) : null}
        </Reveal>
      ) : null}
      <Button label="Não quero dicas sobre isso" quiet onPress={onMute} />
    </Card>
  );
}

export function SuggestionList({
  limit,
  onMore,
}: {
  limit?: number;
  onMore?: () => void;
}) {
  // Habits change slowly: ten minutes old is still fresh.
  const {
    data,
    error: failed,
    reload,
  } = useCached<Suggestions>("/advisor/suggestions", 600_000);
  const [muteError, setMuteError] = useState<string | null>(null);
  const error = muteError ?? (data ? null : failed);
  const load = useCallback(async () => {
    setMuteError(null);
    await reload();
  }, [reload]);
  useEffect(() => {
    if (data?.results) void syncLocalAlerts(data).catch(() => {});
  }, [data]);

  if (error)
    return limit ? null : (
      <>
        <ErrorBox message={error} />
        <Button label="Tentar carregar dicas" secondary onPress={load} />
      </>
    );
  if (!data?.results)
    return limit ? null : (
      <Text accessibilityRole="alert" style={styles.muted}>
        Procurando dicas nos seus hábitos…
      </Text>
    );
  const shown = data.results.slice(0, limit);
  if (!shown.length)
    return limit ? null : (
      <Empty
        title="Ainda estamos conhecendo seus hábitos"
        detail="As dicas aparecem depois de três semanas com o mesmo tipo de gasto. Importar extratos ou conectar o banco acelera isso."
      />
    );
  return (
    <View style={{ gap: 12 }}>
      {shown.map((item) => (
        <SuggestionCard
          key={item.strategy}
          item={item}
          onMute={async () => {
            try {
              const current = await loadPreferences();
              await changePreferences({
                muted: [
                  ...new Set([...(current.muted ?? []), item.strategy]),
                ] as typeof current.muted,
              });
              await load();
            } catch (cause) {
              setMuteError((cause as Error).message);
            }
          }}
        />
      ))}
      {onMore && data.results.length > shown.length ? (
        <Button
          label="Ver todas as dicas"
          icon="advisor"
          secondary
          onPress={onMore}
        />
      ) : null}
      <Text style={styles.muted}>
        Valores são estimativas para orientar (
        {monthTitle(data.estimate_reference)}), não cotações.
      </Text>
    </View>
  );
}

type Diagnosis = {
  findings: {
    code: string;
    severity: "high" | "medium" | "low" | "info";
    title: string;
    detail: string;
    action: string;
    amount_cents: number | null;
  }[];
};
const levels = {
  high: "Prioridade alta",
  medium: "Atenção",
  low: "Dá para melhorar",
  info: "Informação",
};

export function BudgetDiagnosis() {
  const [data, setData] = useState<Diagnosis | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <Card>
      <Text accessibilityRole="header" style={styles.h2}>
        Diagnóstico do orçamento
      </Text>
      <Text style={styles.muted}>
        Compara os últimos 30 dias com os dois meses anteriores.
      </Text>
      <Button
        label={data ? "Atualizar diagnóstico" : "Analisar meu orçamento"}
        busy={busy}
        onPress={async () => {
          setBusy(true);
          setError(null);
          try {
            setData(await api<Diagnosis>("/advisor/diagnosis"));
          } catch (cause) {
            setError((cause as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      />
      <ErrorBox message={error} />
      {data?.findings?.length === 0 ? (
        <Text style={styles.body}>
          Nenhum problema apareceu nos dados registrados.
        </Text>
      ) : null}
      {data?.findings?.map((f, i) => (
        <View key={f.code + i} style={{ gap: 4 }}>
          <Text style={styles.muted}>{levels[f.severity]}</Text>
          <Text style={[styles.body, { fontWeight: "700" }]}>
            {veil(f.title)}
            {f.amount_cents ? ` · ${money(f.amount_cents)}` : ""}
          </Text>
          <Text style={styles.body}>{veil(`${f.detail} ${f.action}`)}</Text>
        </View>
      ))}
    </Card>
  );
}

type Comparison = {
  current_installment_cents: number;
  eligible_payroll: boolean;
  reference: string;
  source: string;
  notice: string;
  options: {
    modality: string;
    label: string;
    average_monthly_percent: number;
    installment_cents: number;
    total_difference_cents: number;
    cheaper: boolean;
  }[];
};

export function CreditComparison() {
  const [open, setOpen] = useState(false);
  const [balance, setBalance] = useState("");
  const [rate, setRate] = useState("");
  const [months, setMonths] = useState("12");
  const [result, setResult] = useState<Comparison | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!open)
    return (
      <Button
        label="Comparar um empréstimo"
        secondary
        onPress={() => setOpen(true)}
      />
    );
  return (
    <Card>
      <Text accessibilityRole="header" style={styles.h2}>
        Comparar um empréstimo
      </Text>
      <Field
        label="Quanto falta pagar hoje (R$)"
        value={balance}
        onChangeText={setBalance}
        keyboardType="decimal-pad"
      />
      <Field
        label="Juros por mês (%)"
        value={rate}
        onChangeText={setRate}
        keyboardType="decimal-pad"
        placeholder="6,5"
      />
      <Text style={styles.body}>Parcelas restantes</Text>
      <Choices
        items={["6", "12", "24", "36", "48", "60", "72"].map((n) => ({
          id: n,
          label: n,
        }))}
        value={months}
        onChange={setMonths}
      />
      <ErrorBox message={error} />
      <Button
        label="Comparar"
        busy={busy}
        onPress={async () => {
          setBusy(true);
          setError(null);
          try {
            const percent = Number(rate.trim().replace(",", "."));
            if (!rate.trim() || !Number.isFinite(percent))
              throw new Error("Informe os juros por mês, como 6,5.");
            setResult(
              await api<Comparison>("/advisor/credit/compare", "POST", {
                balance_cents: cents(balance),
                monthly_percent: percent,
                months: Number(months),
              }),
            );
          } catch (cause) {
            setError((cause as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      />
      {result ? (
        <>
          <Text style={styles.body}>
            Hoje, a parcela estimada é {money(result.current_installment_cents)}
            .
          </Text>
          {result.options.map((o) => (
            <Text key={o.modality} style={styles.body}>
              {o.label}, média de{" "}
              {String(o.average_monthly_percent).replace(".", ",")}% ao mês:
              parcela de {money(o.installment_cents)}.{" "}
              {o.cheaper
                ? `Diferença total estimada: ${money(o.total_difference_cents)} a menos.`
                : "Não seria mais barato que o atual."}
            </Text>
          ))}
          {!result.eligible_payroll ? (
            <Text style={styles.muted}>
              Informe seu vínculo de trabalho em “Personalizar minhas dicas”
              para comparar com o consignado.
            </Text>
          ) : null}
          <Text style={styles.muted}>
            {result.source}, {result.reference}. {result.notice}
          </Text>
        </>
      ) : null}
      <Button label="Fechar" secondary onPress={() => setOpen(false)} />
    </Card>
  );
}
