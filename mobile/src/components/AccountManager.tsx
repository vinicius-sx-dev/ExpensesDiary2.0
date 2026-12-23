import React, { useState } from "react";
import { Switch, Text, View } from "react-native";
import * as Crypto from "expo-crypto";
import { api } from "../lib/api";
import {
  Account,
  cents,
  inputMoney,
  isoDate,
  localDate,
  money,
} from "../lib/types";
import { MOVEMENT, useFinance } from "../stores/finance";
import { toast } from "./Toast";
import { Button, Card, Choices, DateField, Field, styles } from "./ui";

export function AccountManager({
  quickTransfer,
  onComplete,
}: {
  quickTransfer?: boolean;
  onComplete?: () => void;
}) {
  const accounts = useFinance((s) => s.accounts);
  const [edited, setEdited] = useState<Account | null>(null);
  const [archived, setArchived] = useState(false);
  const [mode, setMode] = useState(quickTransfer ? "transfer" : ""),
    [label, setLabel] = useState("");
  const [value, setValue] = useState(""),
    [date, setDate] = useState(localDate());
  const [source, setSource] = useState(""),
    [destination, setDestination] = useState("");
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [requestId, setRequestId] = useState(() => Crypto.randomUUID());
  const options = accounts
    .filter((account) => !account.archived)
    .map((a) => ({ id: String(a.id ?? ""), label: a.label }));
  async function save() {
    setBusy(true);
    setError("");
    try {
      const day = isoDate(date);
      if (mode === "new" || mode === "edit") {
        const amount = value.trim();
        const opening =
          !amount || /^0(?:[,.]0{1,2})?$/.test(amount)
            ? 0
            : amount.startsWith("-")
              ? -cents(amount.slice(1))
              : cents(amount);
        const data = {
          request_id: requestId,
          label: label.trim(),
          opening_date: day,
          opening_cents: opening,
        };
        if (mode === "edit" && edited?.id) {
          await api(`/accounts/${edited.id}`, "PATCH", {
            ...data,
            archived,
            version: edited.version ?? 0,
          });
        } else {
          await api("/accounts", "POST", data);
        }
      } else {
        await api("/accounts/transfers", "POST", {
          request_id: requestId,
          source_id: source ? Number(source) : null,
          destination_id: destination ? Number(destination) : null,
          on_date: day,
          amount_cents: cents(value),
        });
      }
      setMode("");
      setValue("");
      setLabel("");
      toast(mode === "transfer" ? "Transferência registrada" : "Conta salva");
      void useFinance.getState().load(...MOVEMENT);
      if (mode === "transfer") onComplete?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Falha ao salvar.");
    } finally {
      setBusy(false);
    }
  }
  function open(next: string) {
    setMode(next);
    setError("");
    setValue("");
    setLabel("");
    setDate(localDate());
    setSource("");
    setDestination("");
    setEdited(null);
    setArchived(false);
    setRequestId(Crypto.randomUUID());
  }
  return (
    <Card>
      <Text style={styles.h2}>Contas</Text>
      {accounts.map((a) => (
        <View key={String(a.id)} style={[styles.row, { flexWrap: "wrap" }]}>
          <Text style={[styles.body, { flex: 1 }]}>
            {a.label} · {money(a.available_cents)}
            {a.archived ? " · Arquivada" : ""}
          </Text>
          {!mode && a.id ? (
            <Button
              label={`Editar ${a.label}`}
              secondary
              onPress={() => {
                open("edit");
                setEdited(a);
                setLabel(a.label);
                setDate(a.opening_date ?? localDate());
                const opening = a.opening_cents ?? 0;
                setValue(
                  opening < 0
                    ? "-" + inputMoney(Math.abs(opening))
                    : inputMoney(opening),
                );
                setArchived(a.archived ?? false);
              }}
            />
          ) : null}
        </View>
      ))}
      {!mode ? (
        <View style={{ gap: 10 }}>
          <Button
            label="Adicionar conta"
            secondary
            onPress={() => open("new")}
          />
          {options.length > 1 && (
            <Button
              label="Transferir entre contas"
              secondary
              onPress={() => open("transfer")}
            />
          )}
        </View>
      ) : (
        <>
          {mode !== "transfer" ? (
            <Field
              label="Nome da conta"
              value={label}
              onChangeText={setLabel}
            />
          ) : (
            <>
              <Text style={styles.body}>Conta de origem</Text>
              <Choices value={source} onChange={setSource} items={options} />
              <Text style={styles.body}>Conta de destino</Text>
              <Choices
                value={destination}
                onChange={setDestination}
                items={options}
              />
            </>
          )}
          {mode === "transfer" && options.length < 2 ? (
            <Button
              label="Adicionar conta para transferir"
              secondary
              onPress={() => open("new")}
            />
          ) : null}
          <Field
            label={
              mode === "transfer"
                ? "Valor da transferência (R$)"
                : "Saldo inicial (R$)"
            }
            value={value}
            onChangeText={setValue}
          />
          <DateField label="Data" value={date} onChange={setDate} />
          {mode === "edit" ? (
            <View style={styles.row}>
              <Text style={styles.body}>Conta arquivada</Text>
              <Switch
                accessibilityLabel="Conta arquivada"
                disabled={busy}
                value={archived}
                onValueChange={setArchived}
              />
            </View>
          ) : null}
          {!!error && (
            <Text accessibilityRole="alert" style={styles.body}>
              {error}
            </Text>
          )}
          <Button
            label="Salvar"
            busy={busy}
            disabled={
              mode === "transfer" ? source === destination : !label.trim()
            }
            onPress={save}
          />
          <Button
            label="Cancelar"
            secondary
            disabled={busy}
            onPress={() => open("")}
          />
        </>
      )}
    </Card>
  );
}
