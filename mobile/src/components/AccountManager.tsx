import React, { useState } from "react";
import { Text, View } from "react-native";
import * as Crypto from "expo-crypto";
import { api } from "../lib/api";
import { cents, isoDate, localDate, money } from "../lib/types";
import { useFinance } from "../stores/finance";
import { Button, Card, Choices, Field, styles } from "./ui";

export function AccountManager() {
  const accounts = useFinance(s => s.accounts);
  const [mode, setMode] = useState(""), [label, setLabel] = useState("");
  const [value, setValue] = useState(""), [date, setDate] = useState(localDate());
  const [source, setSource] = useState(""), [destination, setDestination] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const [requestId, setRequestId] = useState(() => Crypto.randomUUID());
  const options = accounts.map(a => ({id: String(a.id ?? ""), label: a.label}));
  async function save() {
    setBusy(true); setError("");
    try {
      const day = isoDate(date);
      if (mode === "new") {
        const amount = value.trim();
        const opening = !amount || /^0(?:[,.]0{1,2})?$/.test(amount) ? 0 :
          amount.startsWith("-") ? -cents(amount.slice(1)) : cents(amount);
        await api("/accounts", "POST", {request_id: requestId, label: label.trim(), opening_date: day, opening_cents: opening});
      } else {
        await api("/accounts/transfers", "POST", {request_id: requestId, source_id: source ? Number(source) : null,
          destination_id: destination ? Number(destination) : null, on_date: day, amount_cents: cents(value)});
      }
      setMode(""); setValue(""); setLabel("");
      await useFinance.getState().load();
    } catch (e) { setError(e instanceof Error ? e.message : "Falha ao salvar."); }
    finally { setBusy(false); }
  }
  function open(next: string) {
    setMode(next); setError(""); setValue(""); setRequestId(Crypto.randomUUID());
  }
  return <Card>
    <Text style={styles.h2}>Contas</Text>
    {accounts.map(a => <Text style={styles.body} key={String(a.id)}>{a.label} · {money(a.available_cents)}</Text>)}
    {!mode ? <View style={styles.row}>
      <Button label="Adicionar conta" secondary onPress={() => open("new")} />
      {accounts.length > 1 && <Button label="Transferir entre contas" secondary onPress={() => open("transfer")} />}
    </View> : <>
      {mode === "new" ? <Field label="Nome da conta" value={label} onChangeText={setLabel} /> : <>
        <Text style={styles.body}>Conta de origem</Text><Choices value={source} onChange={setSource} items={options} />
        <Text style={styles.body}>Conta de destino</Text><Choices value={destination} onChange={setDestination} items={options} />
      </>}
      <Field label={mode === "new" ? "Saldo inicial (R$)" : "Valor da transferência (R$)"} value={value} onChangeText={setValue} />
      <Field label="Data (AAAA-MM-DD)" value={date} onChangeText={setDate} />
      {!!error && <Text accessibilityRole="alert" style={styles.body}>{error}</Text>}
      <Button label="Salvar" busy={busy} disabled={mode === "new" ? !label.trim() : source === destination} onPress={save} />
      <Button label="Cancelar" secondary disabled={busy} onPress={() => open("")} />
    </>}
  </Card>;
}
