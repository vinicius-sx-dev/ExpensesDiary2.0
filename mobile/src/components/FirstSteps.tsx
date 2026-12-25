import React, { useState } from "react";
import { Text, View } from "react-native";
import { changePreferences } from "../lib/preferences";
import { Outlook, PlannedDraft } from "../lib/planning";
import { useFinance } from "../stores/finance";
import { BillForm } from "./BillForm";
import { Icon } from "./Icon";
import { Tap } from "./Tap";
import { Button, Card, ErrorBox, Progress, colors, styles } from "./ui";

/** Four steps that make the first screen useful. Each one is ticked by real data. */
export function FirstSteps({
  value,
  onLedger,
  onPlans,
}: {
  value: Outlook;
  onLedger: () => void;
  onPlans: () => void;
}) {
  const [form, setForm] = useState<PlannedDraft | null>(null);
  const [error, setError] = useState<string | null>(null);
  const steps = [
    {
      done: value.steps.entries,
      title: "Traga seus gastos",
      detail: "Importe um extrato, fotografe uma nota ou registre à mão.",
      go: onLedger,
    },
    {
      done: value.steps.income,
      title: "Diga quando você recebe",
      detail: "O valor por dia passa a ir até o próximo recebimento.",
      go: () => setForm({ kind: "income" }),
    },
    {
      done: value.steps.bills,
      title: "Cadastre uma conta fixa",
      detail: "Aluguel, internet ou uma parcela.",
      go: () => setForm({ kind: "expense" }),
    },
    {
      done: value.steps.goal,
      title: "Escolha um objetivo",
      detail: "O app mostra como chegar mais rápido.",
      go: onPlans,
    },
  ];
  const done = steps.filter((step) => step.done).length;
  return (
    <Card color={colors.meadow}>
      <Text accessibilityRole="header" style={styles.h2}>
        Primeiros passos
      </Text>
      <Text style={styles.muted}>
        {done} de {steps.length} prontos. Faça na ordem que quiser.
      </Text>
      <Progress
        value={(done / steps.length) * 100}
        label="Primeiros passos concluídos"
      />
      {steps.map((step) => (
        <Tap
          key={step.title}
          accessibilityRole="button"
          accessibilityLabel={`${step.title}${step.done ? ", pronto" : ""}`}
          accessibilityHint={step.detail}
          disabled={step.done}
          onPress={step.go}
          sink={0.985}
          style={{
            flexDirection: "row",
            alignItems: "center",
            gap: 12,
            minHeight: 56,
            padding: 12,
            borderRadius: 14,
            backgroundColor: colors.surface,
          }}
        >
          <Icon
            name={step.done ? "check" : "right"}
            size={20}
            color={colors.green}
          />
          <View style={{ flex: 1 }}>
            <Text style={[styles.body, { fontWeight: "700" }]}>
              {step.title}
            </Text>
            {step.done ? null : <Text style={styles.muted}>{step.detail}</Text>}
          </View>
        </Tap>
      ))}
      <ErrorBox message={error} />
      <Button
        label="Não mostrar mais"
        quiet
        onPress={() => {
          useFinance.setState({ outlook: { ...value, guide_hidden: true } });
          changePreferences({ guide_hidden: true }).catch((cause: Error) => {
            useFinance.setState({ outlook: value });
            setError(cause.message);
          });
        }}
      />
      {form ? <BillForm item={form} onClose={() => setForm(null)} /> : null}
    </Card>
  );
}
