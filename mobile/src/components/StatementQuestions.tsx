import React, { useState } from "react";
import { Text, View } from "react-native";
import { api } from "../lib/api";
import { cents, inputMoney, isoDate, localDate } from "../lib/types";
import { Button, Card, Choices, ErrorBox, Field, styles } from "./ui";

export type StatementQuestion = {
  id: string;
  type: "line" | "row" | "invert";
  text?: string;
  on_date?: string;
  amount_cents?: number;
  kind?: "income" | "expense";
};

function Question<T>({
  previewId,
  question,
  position,
  onAnswered,
}: {
  previewId: string;
  question: StatementQuestion;
  position: string;
  onAnswered: (preview: T) => void;
}) {
  const [date, setDate] = useState(question.on_date ?? "");
  const [amount, setAmount] = useState(
    question.amount_cents ? inputMoney(question.amount_cents) : "",
  );
  const [kind, setKind] = useState<string>(question.kind ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send(action: "accept" | "ignore") {
    setBusy(true);
    setError(null);
    try {
      const values =
        action === "accept" && question.type !== "invert"
          ? { on_date: isoDate(date), amount_cents: cents(amount), kind }
          : {};
      if ("kind" in values && !kind)
        throw new Error("Escolha se foi entrada ou saída.");
      onAnswered(
        await api<T>(`/imports/${previewId}/answers`, "POST", {
          question_id: question.id,
          action,
          ...values,
        }),
      );
    } catch (cause) {
      setError((cause as Error).message);
      setBusy(false);
    }
  }

  if (question.type === "invert")
    return (
      <Card>
        <Text style={styles.muted}>{position}</Text>
        <Text style={styles.body}>
          Este arquivo não mostra o que é entrada ou saída. Ele é uma lista de
          compras ou uma fatura de cartão?
        </Text>
        <ErrorBox message={error} />
        <Button
          label="Sim, são gastos"
          busy={busy}
          onPress={() => send("accept")}
        />
        <Button
          label="Não, são entradas"
          secondary
          busy={busy}
          onPress={() => send("ignore")}
        />
      </Card>
    );
  return (
    <Card>
      <Text style={styles.muted}>{position}</Text>
      <Text style={styles.body}>
        {question.type === "row"
          ? "As duas leituras não combinaram. Confira esta movimentação."
          : "Não conseguimos confirmar esta linha."}
      </Text>
      {question.text ? (
        <Text style={[styles.body, { fontWeight: "700" }]}>
          {question.text}
        </Text>
      ) : null}
      <Text style={styles.muted}>
        As reticências escondem nomes e documentos.
      </Text>
      <Field
        label="Data (AAAA-MM-DD)"
        value={date}
        onChangeText={setDate}
        maxLength={10}
        placeholder={localDate()}
      />
      <Field
        label="Valor (R$)"
        value={amount}
        onChangeText={setAmount}
        keyboardType="decimal-pad"
        placeholder="0,00"
      />
      <Choices
        items={[
          { id: "expense", label: "Saída" },
          { id: "income", label: "Entrada" },
        ]}
        value={kind}
        onChange={setKind}
      />
      <ErrorBox message={error} />
      <Button
        label="Salvar resposta"
        busy={busy}
        onPress={() => send("accept")}
      />
      <Button
        label="Não é uma movimentação"
        secondary
        busy={busy}
        onPress={() => send("ignore")}
      />
    </Card>
  );
}

export function StatementQuestions<T>({
  previewId,
  questions,
  onAnswered,
}: {
  previewId: string;
  questions: StatementQuestion[];
  onAnswered: (preview: T) => void;
}) {
  const current = questions[0];
  if (!current) return null;
  return (
    <View style={{ gap: 8 }}>
      <Text accessibilityRole="header" style={styles.h2}>
        {questions.length === 1
          ? "Falta uma resposta sua"
          : `Faltam ${questions.length} respostas suas`}
      </Text>
      <Question<T>
        key={current.id}
        previewId={previewId}
        question={current}
        position={questions.length > 1 ? "Uma por vez" : "Última dúvida"}
        onAnswered={onAnswered}
      />
    </View>
  );
}
