import React, { useEffect, useMemo, useState } from "react";
import { Linking, Switch, Text, View } from "react-native";
import { RecipeCatalog } from "../components/RecipeCatalog";
import { Page } from "../components/Page";
import { PhotoHeader } from "../components/Photo";
import { api } from "../lib/api";
import { useCached } from "../lib/cache";
import { cents, money } from "../lib/types";
import {
  clearLocalAlerts,
  registerPush,
  syncLocalAlerts,
  syncBillAlerts,
} from "../lib/notifications";
import { useMinor } from "../lib/family";
import { changePreferences, Preferences } from "../lib/preferences";
import { loadSuggestions } from "../lib/suggestions";
import { ProfilePreferences } from "../components/ProfilePreferences";
import {
  BudgetDiagnosis,
  CreditComparison,
  SuggestionList,
} from "../components/SuggestionList";
import { useFinance } from "../stores/finance";
import { Button, Choices, ErrorBox, Field, styles } from "../components/ui";

type Pattern = {
  confirmed?: boolean;
  strategy: string;
  occurrences: number;
  average_cents: number;
  weekday: number | null;
  hour: number | null;
  action: string;
};
type Analysis = {
  goal: {
    actual_monthly_cents: number;
    planned_monthly_cents: number;
    gap_cents: number;
    assumptions: string;
  };
  patterns: Pattern[];
  note: string;
};
type Result = {
  status: string;
  message?: string;
  monthly_savings_cents?: number;
  per_occurrence_cents?: number;
  completion_date?: string | null;
  days_earlier?: number | null;
  note?: string;
  alternative?: {
    name: string;
    portion_cents?: number;
    consumed_cents?: number;
    packages_cents?: number;
    steps?: string;
    allergens?: string;
    note?: string;
    ingredients?: {
      name: string;
      quantity: string | number;
      unit: string;
      consumed_cents: number;
      sources: {
        product: string;
        package_price_cents: number;
        package_quantity: string;
        unit: string;
        source_url: string;
        observed_at: string;
      }[];
    }[];
  };
};
const labels: Record<string, string> = {
  fast_food: "Alimentação fora",
  subscriptions: "Assinaturas",
  impulse: "Compras não planejadas",
  beauty: "Estética",
  games: "Jogos",
  events: "Festas e eventos",
  tattoo: "Tatuagem",
  travel: "Viagens não planejadas",
};

export const Advisor = React.memo(function Advisor() {
  const goals = useFinance((s) => s.goals).filter(
    (goal) => goal.target_cents && goal.deadline,
  );
  const minor = useMinor();
  const [pref, setPref] = useState<Preferences | null>(null);
  const [version, setVersion] = useState(0);
  const [simulating, setSimulating] = useState(false);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [strategy, setStrategy] = useState("");
  const [recipe, setRecipe] = useState("hamburguer-carne");
  const [frequency, setFrequency] = useState("1");
  const [cost, setCost] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [useAI, setUseAI] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const saved = useCached<Preferences>("/advisor/preferences");
  const catalog = useCached<{
    results?: { id: string; name: string; kind: string }[];
  }>("/advisor/recipes", 3_600_000);
  const recipes = useMemo(
    () =>
      (catalog.data?.results ?? [])
        .filter((item) => item.kind !== "drink")
        .map((item) => ({ id: item.id, label: item.name })),
    [catalog.data],
  );
  useEffect(() => {
    if (saved.data) setPref(saved.data);
  }, [saved.data]);
  async function run(fn: () => Promise<void>) {
    setError(null);
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Não foi possível concluir.");
    } finally {
      setBusy(false);
    }
  }
  async function saveNotifications(enabled: boolean) {
    if (enabled) {
      setPref(await changePreferences({ notifications_enabled: true }));
      try {
        const channel = await registerPush();
        const next = await loadSuggestions();
        // Local reminders cover the phone until remote delivery really works.
        await syncLocalAlerts({
          ...next,
          push_ready: next.push_ready && channel === "remote",
        });
        await syncBillAlerts();
      } catch (e) {
        setPref(await changePreferences({ notifications_enabled: false }));
        throw e;
      }
    } else {
      setPref(await changePreferences({ notifications_enabled: false }));
      await clearLocalAlerts();
      await api("/advisor/devices", "DELETE");
    }
  }
  return (
    <Page>
      <PhotoHeader
        name="produce"
        title="Dicas para você"
        detail="Trocas pequenas, baseadas no que você costuma gastar."
      />
      <SuggestionList key={version} />
      <ProfilePreferences onSaved={() => setVersion((v) => v + 1)} />
      <BudgetDiagnosis />
      {minor ? null : <CreditComparison />}
      <RecipeCatalog />
      <ErrorBox message={error ?? (pref ? null : saved.error)} />
      {pref && (
        <>
          <Text style={styles.h2}>Lembretes</Text>
          <Text style={styles.muted}>
            Avisamos antes do horário em que o hábito costuma acontecer, até
            duas vezes por semana, entre 9h e 20h. Sem horário no extrato, o
            aviso chega às 15h.
          </Text>
          <Button
            secondary
            busy={busy}
            label={
              pref.notifications_enabled
                ? "Desativar notificações"
                : "Ativar notificações"
            }
            onPress={() =>
              run(() => saveNotifications(!pref.notifications_enabled))
            }
          />
          {pref.notifications_enabled ? (
            <View style={styles.row}>
              <Text style={[styles.body, { flex: 1 }]}>
                Avisar quando um limite estiver perto do fim
              </Text>
              <Switch
                accessibilityLabel="Avisar sobre limites do orçamento"
                disabled={busy}
                value={pref.budget_alerts_enabled ?? true}
                onValueChange={(budget_alerts_enabled) =>
                  run(async () =>
                    setPref(await changePreferences({ budget_alerts_enabled })),
                  )
                }
              />
            </View>
          ) : null}
          {pref.notifications_enabled ? (
            <>
              <View style={styles.row}>
                <Text style={[styles.body, { flex: 1 }]}>
                  Avisar antes de uma conta vencer
                </Text>
                <Switch
                  accessibilityLabel="Avisar antes de uma conta vencer"
                  disabled={busy}
                  value={pref.bill_reminders_enabled ?? true}
                  onValueChange={(bill_reminders_enabled) =>
                    run(async () => {
                      setPref(
                        await changePreferences({ bill_reminders_enabled }),
                      );
                      await syncBillAlerts();
                    })
                  }
                />
              </View>
              {(pref.bill_reminders_enabled ?? true) ? (
                <Choices
                  items={[
                    { id: "0", label: "No dia" },
                    { id: "1", label: "1 dia antes" },
                    { id: "2", label: "2 dias antes" },
                    { id: "3", label: "3 dias antes" },
                  ]}
                  value={String(pref.bill_days_before ?? 1)}
                  onChange={(value) =>
                    void run(async () => {
                      setPref(
                        await changePreferences({
                          bill_days_before: Number(value),
                        }),
                      );
                      await syncBillAlerts();
                    })
                  }
                />
              ) : null}
            </>
          ) : null}
          {pref.notifications_enabled && pref.selected_goal_id ? (
            <View style={styles.row}>
              <Text style={[styles.body, { flex: 1 }]}>
                Lembrar no dia mensal de aporte
              </Text>
              <Switch
                accessibilityLabel="Lembrete no dia mensal de aporte"
                disabled={busy}
                value={pref.goal_reminders_enabled ?? false}
                onValueChange={(goal_reminders_enabled) =>
                  run(async () =>
                    setPref(
                      await changePreferences({ goal_reminders_enabled }),
                    ),
                  )
                }
              />
            </View>
          ) : null}
          <Button
            secondary
            label={
              simulating ? "Fechar simulação" : "Simular uma troca para a meta"
            }
            onPress={() => setSimulating(!simulating)}
          />
        </>
      )}
      {pref && simulating && (
        <>
          <Choices
            items={goals.map((g) => ({ id: String(g.id), label: g.title }))}
            value={String(pref.selected_goal_id || "")}
            onChange={(id) => {
              if (busy) return;
              setPref({ ...pref, selected_goal_id: Number(id) });
              setAnalysis(null);
              setResult(null);
            }}
          />
          {!goals.length && (
            <Text style={styles.muted}>
              Crie um objetivo em Planos para começar.
            </Text>
          )}
          <Button
            label="Analisar meu histórico"
            busy={busy}
            onPress={() =>
              run(async () => {
                if (!pref.selected_goal_id)
                  throw new Error("Selecione uma meta.");
                await changePreferences({
                  selected_goal_id: pref.selected_goal_id,
                });
                setAnalysis(
                  await api<Analysis>(
                    "/advisor/patterns?goal_id=" + pref.selected_goal_id,
                  ),
                );
                setResult(null);
                setStrategy("");
              })
            }
          />
        </>
      )}
      {simulating && analysis && (
        <>
          <Text style={styles.body}>
            Planejado: {money(analysis.goal.planned_monthly_cents)}/mês ·
            Registrado: {money(analysis.goal.actual_monthly_cents)}/mês ·
            Diferença: {money(analysis.goal.gap_cents)}
          </Text>
          <Text style={styles.muted}>{analysis.goal.assumptions}</Text>
          {!analysis.patterns.length && (
            <Text style={styles.body}>
              Ainda não há recorrência suficiente para sugerir uma mudança.
            </Text>
          )}
          <Choices
            items={analysis.patterns.map((p) => ({
              id: p.strategy,
              label: labels[p.strategy] || p.strategy,
            }))}
            value={strategy}
            onChange={(id) => {
              if (busy) return;
              setStrategy(id);
              setResult(null);
            }}
          />
          {strategy && (
            <>
              <Text style={styles.body}>
                {analysis.patterns.find((p) => p.strategy === strategy)?.action}
              </Text>
              {analysis.patterns.find((p) => p.strategy === strategy)
                ?.confirmed === false && (
                <Text style={styles.muted}>
                  Hábito detectado automaticamente. Se for essencial para você,
                  marque os lançamentos como essenciais no Diário.
                </Text>
              )}
              {strategy === "fast_food" ? (
                <Choices items={recipes} value={recipe} onChange={setRecipe} />
              ) : (
                <Field
                  label="Custo da alternativa/multa por ocorrência (R$; 0 se não houver)"
                  value={cost}
                  onChangeText={setCost}
                  keyboardType="decimal-pad"
                />
              )}
              <Field
                label="Ocorrências a substituir por mês"
                value={frequency}
                onChangeText={setFrequency}
                keyboardType="number-pad"
              />
              {minor ? null : (
                <View style={styles.row}>
                  <Text style={[styles.muted, { flex: 1 }]}>
                    Pedir uma mensagem à IA usando somente categoria e
                    resultados calculados
                  </Text>
                  <Switch
                    value={useAI}
                    onValueChange={setUseAI}
                    accessibilityLabel="Permitir mensagem da IA"
                  />
                </View>
              )}
              <Button
                busy={busy}
                label="Calcular alternativa"
                onPress={() =>
                  run(async () => {
                    if (!/^\d+$/.test(frequency))
                      throw new Error("Informe uma quantidade inteira.");
                    const response = await api<{
                      result: Result;
                      message?: string;
                    }>("/advisor/simulate", "POST", {
                      goal_id: pref?.selected_goal_id,
                      strategy,
                      recipe_id: recipe,
                      occurrences_per_month: Number(frequency),
                      replacement_cents:
                        strategy === "fast_food"
                          ? null
                          : cost.trim() === "0"
                            ? 0
                            : cents(cost),
                      humanize: useAI,
                    });
                    setResult(response.result);
                    setMessage(response.message || "");
                  })
                }
              />
            </>
          )}
        </>
      )}
      {simulating && result && (
        <View style={{ gap: 12 }}>
          <Text style={styles.h2}>
            {result.alternative?.name || "Resultado da simulação"}
          </Text>
          {result.message && <Text style={styles.body}>{result.message}</Text>}
          {result.status === "ready" && (
            <>
              {!!message && <Text style={styles.body}>{message}</Text>}
              <Text style={styles.body}>
                Economia: {money(result.per_occurrence_cents || 0)} por
                ocorrência · {money(result.monthly_savings_cents || 0)}/mês
              </Text>
              <Text style={styles.body}>
                Conclusão projetada: {result.completion_date || "sem previsão"}.{" "}
                {result.days_earlier == null
                  ? "Sem ritmo anterior suficiente para calcular antecipação."
                  : `${result.days_earlier} dias antes, sob as premissas da simulação.`}
              </Text>
              {result.alternative?.portion_cents != null && (
                <Text style={styles.body}>
                  Porção: {money(result.alternative.portion_cents)} · Receita:{" "}
                  {money(result.alternative.consumed_cents || 0)} · Compra média
                  das embalagens:{" "}
                  {money(result.alternative.packages_cents || 0)}
                </Text>
              )}
              {result.alternative?.ingredients?.map((i) => (
                <View key={i.name} style={{ gap: 6 }}>
                  <Text style={styles.body}>
                    {i.name}: {i.quantity} {i.unit} · {money(i.consumed_cents)}
                  </Text>
                  {i.sources.map((s, index) => (
                    <Text
                      key={index}
                      accessibilityRole="link"
                      style={styles.muted}
                      onPress={() => {
                        if (s.source_url.startsWith("https://"))
                          void Linking.openURL(s.source_url);
                      }}
                    >
                      {s.product} · {s.package_quantity} {s.unit} ·{" "}
                      {money(s.package_price_cents)} · ver fonte (
                      {s.observed_at.slice(0, 10)})
                    </Text>
                  ))}
                </View>
              ))}
              <Text style={styles.body}>{result.alternative?.steps}</Text>
              <Text style={styles.muted}>{result.alternative?.allergens}</Text>
              <Text style={styles.muted}>{result.alternative?.note}</Text>
              <Text style={styles.muted}>{result.note}</Text>
            </>
          )}
        </View>
      )}
    </Page>
  );
});
