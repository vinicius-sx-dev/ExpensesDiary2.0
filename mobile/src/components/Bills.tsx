import React, { useEffect, useState } from "react";
import { Text, View } from "react-native";
import * as Crypto from "expo-crypto";
import { api } from "../lib/api";
import { fetchCached, useCached } from "../lib/cache";
import { shortDate } from "../lib/days";
import { syncBillAlerts } from "../lib/notifications";
import {
  addDays,
  CADENCES,
  Calendar,
  dueTitle,
  monthGrid,
  Occurrence,
  Planned,
  PlannedDraft,
} from "../lib/planning";
import { cents, inputMoney, localDate, money } from "../lib/types";
import { MOVEMENT, useFinance } from "../stores/finance";
import { BillForm } from "./BillForm";
import { Icon } from "./Icon";
import { Tap } from "./Tap";
import { toast } from "./Toast";
import {
  Button,
  Card,
  Choices,
  Confirm,
  display,
  Empty,
  ErrorBox,
  Field,
  MonthStepper,
  Placeholder,
  Reveal,
  Sheet,
  colors,
  styles,
} from "./ui";

const settled = (item: Occurrence) =>
  item.status === "skipped"
    ? "Pulada"
    : `${item.kind === "income" ? "Recebido" : "Paga"}${item.paid_on ? ` em ${shortDate(item.paid_on)}` : ""}`;

function PaySheet({
  item,
  onClose,
}: {
  item: Occurrence;
  onClose: () => void;
}) {
  const income = item.kind === "income";
  const [requestId] = useState(Crypto.randomUUID());
  const [amount, setAmount] = useState(inputMoney(item.amount_cents));
  const [day, setDay] = useState(localDate());
  const accounts = useFinance((s) => s.accounts).filter((a) => !a.archived);
  const [account, setAccount] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function send(entry: boolean) {
    setBusy(true);
    setError(null);
    try {
      await api(`/planned/${item.item_id}/settle`, "POST", {
        due_on: item.due_on,
        status: "paid",
        entry: entry
          ? {
              request_id: requestId,
              amount_cents: cents(amount),
              on_date: day,
              account_id: account ? Number(account) : null,
            }
          : null,
      });
      toast(income ? "Recebimento registrado" : "Conta paga");
      void useFinance
        .getState()
        .load(...(entry ? MOVEMENT : ["outlook" as const]));
      onClose();
    } catch (cause) {
      setError((cause as Error).message);
      setBusy(false);
    }
  }
  return (
    <Sheet
      title={income ? `${item.title} caiu?` : `Pagar ${item.title}`}
      onClose={onClose}
    >
      <Field
        label={income ? "Valor recebido (R$)" : "Valor pago (R$)"}
        value={amount}
        onChangeText={setAmount}
        keyboardType="decimal-pad"
      />
      <Choices
        items={[
          { id: localDate(), label: "Hoje" },
          { id: addDays(localDate(), -1), label: "Ontem" },
          { id: addDays(localDate(), -2), label: "Anteontem" },
        ]}
        value={day}
        onChange={setDay}
      />
      {accounts.length > 1 ? (
        <>
          <Text style={styles.body}>Conta</Text>
          <Choices
            items={accounts.map((a) => ({
              id: String(a.id ?? ""),
              label: a.label,
            }))}
            value={account}
            onChange={setAccount}
          />
        </>
      ) : null}
      <ErrorBox message={error} />
      <Button
        label={income ? "Registrar entrada" : "Registrar pagamento"}
        icon="check"
        busy={busy}
        onPress={() => void send(true)}
      />
      <Button
        label="Já está no meu Diário"
        secondary
        disabled={busy}
        onPress={() => void send(false)}
      />
    </Sheet>
  );
}

function BillRow({
  item,
  today,
  onPay,
  onEdit,
  onChange,
}: {
  item: Occurrence;
  today: string;
  onPay: () => void;
  onEdit: () => void;
  onChange: (status: "open" | "skipped") => void;
}) {
  const [open, setOpen] = useState(false);
  const income = item.kind === "income";
  const done = item.status !== "open";
  const late = !done && item.due_on < today;
  const value = money(item.paid_cents ?? item.amount_cents);
  const when = done ? settled(item) : dueTitle(item.due_on, today);
  const part = item.installment
    ? ` · ${item.installment} de ${item.installments}`
    : "";
  return (
    <View
      style={{
        backgroundColor: colors.surface,
        borderWidth: 1,
        borderColor: open ? colors.green : late ? colors.danger : colors.line,
        borderRadius: 14,
      }}
    >
      <Tap
        accessibilityRole="button"
        accessibilityLabel={`${item.title}${part}, ${income ? "receber" : "pagar"} ${value}, ${when}`}
        accessibilityHint="Mostra as opções"
        accessibilityState={{ expanded: open }}
        aria-expanded={open}
        onPress={() => setOpen(!open)}
        sink={0.985}
        style={{
          flexDirection: "row",
          alignItems: "center",
          gap: 12,
          padding: 12,
          minHeight: 64,
        }}
      >
        <View
          style={{
            width: 38,
            height: 38,
            borderRadius: 19,
            alignItems: "center",
            justifyContent: "center",
            backgroundColor: done || income ? colors.lime : colors.peach,
          }}
        >
          <Icon
            name={done ? "check" : income ? "income" : "calendar"}
            size={19}
          />
        </View>
        <View style={{ flex: 1 }}>
          <Text numberOfLines={1} style={[styles.body, { fontWeight: "700" }]}>
            {item.title}
          </Text>
          <Text style={[styles.muted, late ? { color: colors.danger } : null]}>
            {when}
            {part}
          </Text>
        </View>
        <Text
          style={{
            fontFamily: display,
            fontSize: 17,
            color: done ? colors.muted : income ? colors.green : colors.ink,
          }}
        >
          {value}
        </Text>
      </Tap>
      {open ? (
        <Reveal>
          <View style={{ paddingHorizontal: 12, paddingBottom: 12, gap: 10 }}>
            {item.automatic ? (
              <Text style={styles.muted}>
                Encontramos um lançamento parecido no seu Diário.
              </Text>
            ) : null}
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 10 }}>
              {done ? (
                <Button
                  label={
                    item.status === "skipped"
                      ? "Voltar a contar"
                      : income
                        ? "Ainda não recebi"
                        : "Ainda não paguei"
                  }
                  secondary
                  onPress={() => onChange("open")}
                />
              ) : (
                <>
                  <Button
                    label={income ? "Recebi" : "Paguei"}
                    icon="check"
                    onPress={onPay}
                  />
                  <Button
                    label="Pular desta vez"
                    secondary
                    onPress={() => onChange("skipped")}
                  />
                </>
              )}
              <Button label="Editar" quiet onPress={onEdit} />
            </View>
          </View>
        </Reveal>
      ) : null}
    </View>
  );
}

function MonthCalendar({
  month,
  today,
  items,
  chosen,
  onChoose,
}: {
  month: string;
  today: string;
  items: Occurrence[];
  chosen: string | null;
  onChoose: (day: string | null) => void;
}) {
  const letters = ["D", "S", "T", "Q", "Q", "S", "S"];
  return (
    <View style={{ gap: 2 }}>
      <View style={{ flexDirection: "row" }} aria-hidden>
        {letters.map((letter, i) => (
          <Text
            key={i}
            style={[styles.muted, { flex: 1, textAlign: "center" }]}
          >
            {letter}
          </Text>
        ))}
      </View>
      {monthGrid(month).map((week, i) => (
        <View key={i} style={{ flexDirection: "row" }}>
          {week.map((day, j) => {
            const bills = items.filter((item) => item.due_on === day);
            if (!day || !bills.length)
              return (
                <View
                  key={j}
                  style={{
                    flex: 1,
                    height: 44,
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  {day ? (
                    <Text
                      style={[
                        styles.body,
                        { color: colors.muted },
                        day === today
                          ? { color: colors.ink, fontWeight: "700" }
                          : null,
                      ]}
                    >
                      {Number(day.slice(8))}
                    </Text>
                  ) : null}
                </View>
              );
            const active = chosen === day;
            const open = bills.filter((item) => item.status === "open");
            return (
              <Tap
                key={j}
                accessibilityRole="button"
                accessibilityLabel={`Dia ${Number(day.slice(8))}, ${bills.map((b) => b.title).join(", ")}`}
                accessibilityState={{ selected: active }}
                aria-pressed={active}
                onPress={() => onChoose(active ? null : day)}
                style={{
                  flex: 1,
                  height: 44,
                  borderRadius: 14,
                  alignItems: "center",
                  justifyContent: "center",
                  backgroundColor: active ? colors.accent : colors.soft,
                  borderWidth: day === today ? 1.5 : 0,
                  borderColor: colors.green,
                }}
              >
                <Text
                  style={{
                    fontSize: 15,
                    fontWeight: "700",
                    color: active ? colors.white : colors.ink,
                  }}
                >
                  {Number(day.slice(8))}
                </Text>
                <View style={{ flexDirection: "row", gap: 3, height: 6 }}>
                  {(open.length ? open : bills).slice(0, 3).map((b, k) => (
                    <View
                      key={k}
                      style={{
                        width: 6,
                        height: 6,
                        borderRadius: 3,
                        backgroundColor: active
                          ? colors.white
                          : b.status !== "open"
                            ? colors.outline
                            : b.kind === "income"
                              ? colors.green
                              : colors.danger,
                      }}
                    />
                  ))}
                </View>
              </Tap>
            );
          })}
        </View>
      ))}
    </View>
  );
}

type Suggested = { results: (PlannedDraft & { occurrences: number })[] };

export function Bills() {
  const now = localDate();
  const [month, setMonth] = useState(now.slice(0, 7));
  const current = month === now.slice(0, 7);
  const last = monthGrid(month).flat().filter(Boolean).at(-1)!;
  // The current month also shows what is late and the days that follow.
  const start = current ? addDays(now, -31) : month + "-01";
  const end = current && addDays(now, 14) > last ? addDays(now, 14) : last;
  const path = `/planned/calendar?start=${start}&end=${end}`;
  const { data, error, reload } = useCached<Calendar>(path);
  const items = useCached<Planned[]>("/planned");
  const suggested = useCached<Suggested>("/planned/suggestions", 600_000);
  const [chosen, setChosen] = useState<string | null>(null);
  const [form, setForm] = useState<PlannedDraft | null>(null);
  const [pay, setPay] = useState<Occurrence | null>(null);
  const [remove, setRemove] = useState<Planned | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [ignored, setIgnored] = useState<string[]>([]);
  const entries = useFinance((s) => s.entries);
  const outlook = useFinance((s) => s.outlook);
  const refresh = () => {
    void reload();
    void items.reload();
    void suggested.reload();
  };
  // A new movement may have paid a bill; a bill may have been created in Hoje.
  useEffect(() => {
    // Asks the server only when something was written since the last answer.
    void fetchCached(path, 60_000);
    void fetchCached("/planned", 60_000);
  }, [entries, outlook, path]);
  useEffect(() => {
    if (Array.isArray(data?.results)) void syncBillAlerts().catch(() => {});
  }, [data]);

  const all = Array.isArray(data?.results) ? data.results : [];
  const inMonth = all.filter((item) => item.due_on.startsWith(month));
  const shown = chosen
    ? all.filter((item) => item.due_on === chosen)
    : all.filter(
        (item) =>
          item.status === "open" ||
          (item.due_on.startsWith(month) && (!current || item.due_on >= now)),
      );
  const planned = Array.isArray(items.data) ? items.data : [];
  const ideas = (suggested.data?.results ?? []).filter(
    (item) => !ignored.includes(item.title ?? ""),
  );
  async function change(item: Occurrence, status: "open" | "skipped") {
    setFailure(null);
    try {
      await api(`/planned/${item.item_id}/settle`, "POST", {
        due_on: item.due_on,
        status,
      });
      toast(status === "open" ? "Voltou a contar" : "Pulada desta vez");
      void useFinance.getState().load("outlook");
      refresh();
    } catch (cause) {
      setFailure((cause as Error).message);
    }
  }
  return (
    <View style={{ gap: 14 }}>
      <View style={styles.row}>
        <Text accessibilityRole="header" style={[styles.h2, { flex: 1 }]}>
          Contas e recebimentos
        </Text>
        <Button
          label="Conta"
          icon="plus"
          secondary
          onPress={() => setForm({ kind: "expense" })}
        />
      </View>
      <ErrorBox message={failure ?? (data ? null : error)} />
      {!data && !error ? <Placeholder lines={2} /> : null}
      {data && !planned.length && !all.length ? (
        <Empty
          title="O que você paga todo mês?"
          detail="Cadastre aluguel, internet e parcelas. O app desconta do seu valor diário e avisa antes de vencer."
        />
      ) : null}
      {planned.length ? (
        <Card>
          <MonthStepper
            value={month}
            onChange={(value) => {
              setMonth(value);
              setChosen(null);
            }}
          />
          <MonthCalendar
            month={month}
            today={now}
            items={inMonth}
            chosen={chosen}
            onChoose={setChosen}
          />
        </Card>
      ) : null}
      {chosen ? (
        <Button
          label="Mostrar todas"
          icon="undo"
          quiet
          onPress={() => setChosen(null)}
        />
      ) : null}
      {shown.map((item) => (
        <BillRow
          key={item.item_id + item.due_on}
          item={item}
          today={now}
          onPay={() => setPay(item)}
          onEdit={() =>
            setForm(planned.find((p) => p.id === item.item_id) ?? null)
          }
          onChange={(status) => void change(item, status)}
        />
      ))}
      {planned.length && !shown.length ? (
        <Text style={styles.body}>Nada em aberto neste período.</Text>
      ) : null}
      {!planned.some((item) => item.kind === "income") && data ? (
        <Button
          label="Informar quando recebo"
          icon="income"
          secondary
          onPress={() => setForm({ kind: "income" })}
        />
      ) : planned.length ? (
        <Button
          label="Outro recebimento"
          icon="income"
          quiet
          onPress={() => setForm({ kind: "income" })}
        />
      ) : null}
      {ideas.length ? (
        <Card color={colors.meadow}>
          <Text accessibilityRole="header" style={styles.h2}>
            Isto se repete?
          </Text>
          <Text style={styles.muted}>
            Encontramos estes lançamentos no seu Diário. Só descontamos o que
            você confirmar.
          </Text>
          {ideas.slice(0, 4).map((item) => (
            <View key={item.title! + item.kind} style={{ gap: 8 }}>
              <Text style={styles.body}>
                {item.title}: {money(item.amount_cents ?? 0)},{" "}
                {CADENCES.find(
                  (c) => c.id === item.cadence,
                )?.label.toLowerCase()}
              </Text>
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 10 }}>
                <Button
                  label={`Adicionar ${item.title}`}
                  icon="plus"
                  secondary
                  onPress={() => setForm(item)}
                />
                <Button
                  label="Agora não"
                  quiet
                  onPress={() => setIgnored([...ignored, item.title ?? ""])}
                />
              </View>
            </View>
          ))}
        </Card>
      ) : null}
      {form ? (
        <BillForm
          item={form}
          onClose={() => {
            setForm(null);
            refresh();
          }}
          onRemove={
            form.id
              ? () => {
                  setRemove(form as Planned);
                  setForm(null);
                }
              : undefined
          }
        />
      ) : null}
      {pay ? (
        <PaySheet
          item={pay}
          onClose={() => {
            setPay(null);
            refresh();
          }}
        />
      ) : null}
      {remove ? (
        <Confirm
          title={`Excluir ${remove.title}?`}
          message="Ela sai de todos os meses. Os pagamentos já registrados continuam no seu Diário."
          onClose={() => setRemove(null)}
          onConfirm={async () => {
            await api(`/planned/${remove.id}`, "DELETE");
            toast("Excluída");
            void useFinance.getState().load("outlook");
            refresh();
          }}
        />
      ) : null}
    </View>
  );
}
