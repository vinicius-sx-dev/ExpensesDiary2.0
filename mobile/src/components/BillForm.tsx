import React, { useState } from "react";
import { Text } from "react-native";
import * as Crypto from "expo-crypto";
import { api } from "../lib/api";
import {
  addDays,
  CADENCES,
  Cadence,
  nextMonthDay,
  PlannedDraft,
} from "../lib/planning";
import { cents, inputMoney, isoDate, localDate } from "../lib/types";
import { useFinance } from "../stores/finance";
import { CategoryPicker } from "./FinanceForms";
import { toast } from "./Toast";
import {
  Button,
  Choices,
  DateField,
  ErrorBox,
  Field,
  Reveal,
  Sheet,
  styles,
} from "./ui";

/** A bill or an expected receipt. Only name, amount, category and day are needed. */
export function BillForm({
  item,
  onClose,
  onRemove,
}: {
  item: PlannedDraft;
  onClose: () => void;
  onRemove?: () => void;
}) {
  const kind = item.kind ?? "expense";
  const income = kind === "income";
  const [requestId] = useState(item.request_id ?? Crypto.randomUUID());
  const [title, setTitle] = useState(item.title ?? (income ? "Salário" : ""));
  const [amount, setAmount] = useState(
    item.amount_cents ? inputMoney(item.amount_cents) : "",
  );
  const [category, setCategory] = useState(
    item.category ?? (income ? "salario" : ""),
  );
  const [cadence, setCadence] = useState<Cadence>(
    (item.cadence as Cadence | undefined) ?? "monthly",
  );
  const known = item.first_due;
  const [day, setDay] = useState(known ? String(Number(known.slice(8))) : "");
  const [date, setDate] = useState(known ?? localDate());
  const [parts, setParts] = useState(
    item.installments ? String(item.installments) : "",
  );
  const [part, setPart] = useState(String(item.installment_from ?? 1));
  const [split, setSplit] = useState(!!item.installments);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function firstDue() {
    if (cadence !== "monthly") return isoDate(date);
    const value = Number(day);
    if (!Number.isInteger(value) || value < 1 || value > 31)
      throw new Error("Informe um dia do mês entre 1 e 31.");
    // An unchanged day keeps the numbering of the installments.
    return known && Number(known.slice(8)) === value
      ? known
      : nextMonthDay(value);
  }
  async function save() {
    setBusy(true);
    setError(null);
    try {
      if (title.trim().length < 2) throw new Error("Dê um nome para a conta.");
      if (!category) throw new Error("Selecione uma categoria.");
      const total = split && cadence !== "once" ? Number(parts) : null;
      const from = total ? Number(part) : 1;
      if (
        total !== null &&
        !(Number.isInteger(total) && total >= 2 && total <= 480)
      )
        throw new Error("Informe o total de parcelas, entre 2 e 480.");
      if (total && !(Number.isInteger(from) && from >= 1 && from <= total))
        throw new Error("A próxima parcela deve estar entre 1 e o total.");
      await api(
        item.id ? `/planned/${item.id}` : "/planned",
        item.id ? "PUT" : "POST",
        {
          request_id: requestId,
          kind,
          title: title.trim(),
          category,
          amount_cents: cents(amount),
          cadence,
          first_due: firstDue(),
          installments: total,
          installment_from: from,
        },
      );
      toast(income ? "Recebimento salvo" : "Conta salva");
      void useFinance.getState().load("outlook");
      onClose();
    } catch (cause) {
      setError((cause as Error).message);
      setBusy(false);
    }
  }
  return (
    <Sheet
      title={
        item.id
          ? income
            ? "Editar recebimento"
            : "Editar conta"
          : income
            ? "Novo recebimento"
            : "Nova conta"
      }
      onClose={onClose}
    >
      <Text style={styles.muted}>
        {income
          ? "O que você espera receber. Só entra no saldo quando cair de verdade."
          : "O valor sai do que você pode gastar por dia até ser pago."}
      </Text>
      <Field
        label="Nome"
        value={title}
        onChangeText={setTitle}
        maxLength={80}
        placeholder={income ? "Salário" : "Aluguel, internet, cartão…"}
      />
      <Field
        label="Valor (R$)"
        value={amount}
        onChangeText={setAmount}
        keyboardType="decimal-pad"
        placeholder="0,00"
      />
      <Text style={styles.body}>
        {income ? "Quando você recebe?" : "Quando vence?"}
      </Text>
      <Choices items={CADENCES} value={cadence} onChange={setCadence} />
      {cadence === "monthly" ? (
        <Field
          label="Dia do mês"
          value={day}
          onChangeText={(text) => setDay(text.replace(/\D/g, ""))}
          keyboardType="number-pad"
          maxLength={2}
          placeholder="5"
        />
      ) : (
        <>
          {cadence === "once" ? null : (
            <Text style={styles.muted}>
              Informe a próxima data. As outras seguem o mesmo ritmo.
            </Text>
          )}
          <DateField label="Data" value={date} onChange={setDate} />
          <Choices
            items={[
              { id: localDate(), label: "Hoje" },
              { id: addDays(localDate(), 1), label: "Amanhã" },
              { id: addDays(localDate(), 7), label: "Em 7 dias" },
            ]}
            value={date}
            onChange={setDate}
          />
        </>
      )}
      <CategoryPicker kind={kind} value={category} onChange={setCategory} />
      {!income && cadence !== "once" ? (
        <Button
          label={split ? "Não é parcelado" : "É parcelado"}
          secondary
          onPress={() => setSplit(!split)}
        />
      ) : null}
      {split && cadence !== "once" ? (
        <Reveal>
          <Field
            label="Total de parcelas"
            value={parts}
            onChangeText={(text) => setParts(text.replace(/\D/g, ""))}
            keyboardType="number-pad"
            maxLength={3}
          />
          <Field
            label="Número da próxima parcela"
            value={part}
            onChangeText={(text) => setPart(text.replace(/\D/g, ""))}
            keyboardType="number-pad"
            maxLength={3}
          />
        </Reveal>
      ) : null}
      {!income ? (
        <Text style={styles.muted}>
          Se você registra cada compra no cartão, não cadastre a fatura: ela
          seria descontada duas vezes.
        </Text>
      ) : null}
      <ErrorBox message={error} />
      <Button
        label={income ? "Salvar recebimento" : "Salvar conta"}
        busy={busy}
        onPress={() => void save()}
      />
      {onRemove ? (
        <Button label="Excluir" quiet disabled={busy} onPress={onRemove} />
      ) : null}
    </Sheet>
  );
}
