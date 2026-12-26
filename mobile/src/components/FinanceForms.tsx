import React, { useState } from "react";
import { Text, View, Switch } from "react-native";
import * as Crypto from "expo-crypto";
import { api } from "../lib/api";
import {
  Budget,
  Entry,
  Goal,
  cents,
  inputMoney,
  isoDate,
  localDate,
  month,
  money,
} from "../lib/types";
import { MOVEMENT, Part, useFinance } from "../stores/finance";
import { toast } from "./Toast";
import {
  Button,
  Choices,
  ErrorBox,
  DateField,
  Field,
  MonthStepper,
  Sheet,
  styles,
} from "./ui";
/** Closes as soon as the server accepts, then updates only what changed. */
function useSubmit(onClose: () => void, parts: Part[], done: string) {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState<string | null>(null);
  return {
    busy,
    error,
    run: async (fn: () => Promise<unknown>) => {
      setBusy(true);
      setError(null);
      try {
        await fn();
        toast(done);
        void useFinance.getState().load(...parts);
        onClose();
      } catch (e) {
        setError(e instanceof Error ? e.message : "Não foi possível salvar");
        setBusy(false);
      }
    },
  };
}
export function CategoryPicker({
  value,
  kind,
  onChange,
  total = false,
}: {
  value: string;
  kind: "expense" | "income";
  onChange: (id: string) => void;
  total?: boolean;
}) {
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState(false);
  const categories = useFinance((s) => s.categories);
  const options = [
    ...(total
      ? [
          {
            id: "total",
            label: "Todos os gastos",
            group: "Limite geral",
            kind: "expense",
          },
        ]
      : []),
    ...categories,
  ].filter(
    (c) =>
      c.kind === kind &&
      `${c.label} ${c.group}`.toLowerCase().includes(search.toLowerCase()),
  );
  const selected = categories.find((c) => c.id === value);
  return (
    <View style={{ gap: 10 }}>
      <Text style={styles.body}>
        Categoria:{" "}
        {value === "total" ? "Todos os gastos" : selected?.label || "selecione"}
      </Text>
      <Field
        label="Buscar categoria"
        value={search}
        onChangeText={setSearch}
        placeholder="Mercado, saúde, gasolina…"
      />
      <Choices
        items={(expanded || search ? options : options.slice(0, 8)).map(
          (c) => ({ id: c.id, label: c.label }),
        )}
        value={value}
        onChange={onChange}
      />
      {!search && !expanded && options.length > 8 ? (
        <Choices
          items={options
            .filter((option) => option.id.endsWith("_a_classificar"))
            .map((option) => ({ id: option.id, label: option.label }))}
          value={value}
          onChange={onChange}
        />
      ) : null}
      {!search && options.length > 8 ? (
        <Button
          secondary
          label={
            expanded ? "Mostrar menos categorias" : "Ver todas as categorias"
          }
          onPress={() => setExpanded(!expanded)}
        />
      ) : null}
      {options.length === 0 ? (
        <Text style={styles.muted}>Nenhuma categoria encontrada.</Text>
      ) : null}
    </View>
  );
}
function daysAgo(days: number) {
  const [year, month, day] = localDate().split("-").map(Number);
  return new Date(Date.UTC(year!, month! - 1, day! - days))
    .toISOString()
    .slice(0, 10);
}
export function EntryForm({
  entry,
  initialKind = "expense",
  onClose,
}: {
  entry?: Entry;
  initialKind?: "expense" | "income";
  onClose: () => void;
}) {
  const accounts = useFinance((s) => s.accounts).filter(
    (account) => !account.archived || account.id === entry?.account_id,
  );
  const [accountId, setAccountId] = useState(String(entry?.account_id ?? ""));
  const [kind, setKind] = useState<"expense" | "income">(
      entry?.kind || initialKind,
    ),
    [category, setCategory] = useState(entry?.category || ""),
    [amount, setAmount] = useState(entry ? inputMoney(entry.amount_cents) : ""),
    [date, setDate] = useState(entry?.on_date || localDate()),
    [description, setDescription] = useState(entry?.description || ""),
    [essential, setEssential] = useState(
      entry?.essential ? "yes" : entry?.essential_reviewed ? "no" : "",
    ),
    [merchant, setMerchant] = useState(entry?.context?.merchant || ""),
    [address, setAddress] = useState(entry?.context?.address || ""),
    [clock, setClock] = useState(
      entry?.context?.occurred_at
        ? new Intl.DateTimeFormat("en-GB", {
            timeZone: "America/Sao_Paulo",
            hour: "2-digit",
            minute: "2-digit",
          }).format(new Date(entry.context.occurred_at))
        : "",
    ),
    [niche, setNiche] = useState(entry?.context?.niche || ""),
    [unplanned, setUnplanned] = useState(entry?.context?.unplanned || false),
    [payment, setPayment] = useState(entry?.payment_method || "pix"),
    [requestId] = useState(entry?.request_id || Crypto.randomUUID()),
    [details, setDetails] = useState(!!entry);
  const { busy, error, run } = useSubmit(
    onClose,
    MOVEMENT,
    entry ? "Lançamento atualizado" : "Lançamento salvo",
  );
  return (
    <Sheet
      title={entry ? "Editar lançamento" : "Novo lançamento"}
      onClose={onClose}
    >
      <Choices
        items={[
          { id: "expense", label: "Despesa" },
          { id: "income", label: "Receita" },
        ]}
        value={kind}
        onChange={(k) => {
          setKind(k);
          setCategory("");
        }}
      />
      <Field
        label="Valor (R$)"
        value={amount}
        onChangeText={setAmount}
        keyboardType="decimal-pad"
        placeholder="0,00"
      />
      <CategoryPicker kind={kind} value={category} onChange={setCategory} />
      <Text style={styles.body}>Quando foi?</Text>
      <Choices
        items={[
          { id: localDate(), label: "Hoje" },
          { id: daysAgo(1), label: "Ontem" },
          { id: daysAgo(2), label: "Anteontem" },
        ]}
        value={date}
        onChange={setDate}
      />
      <Button
        secondary
        label={details ? "Menos detalhes" : "Mais detalhes · opcional"}
        onPress={() => setDetails(!details)}
      />
      {details ? (
        <>
          <DateField label="Data" value={date} onChange={setDate} />
          <Field
            label="Descrição · opcional"
            value={description}
            onChangeText={setDescription}
            maxLength={240}
          />
          <Field
            label="Estabelecimento · opcional"
            value={merchant}
            onChangeText={setMerchant}
            maxLength={120}
          />
          <Field
            label="Endereço do estabelecimento · opcional"
            value={address}
            onChangeText={setAddress}
            maxLength={200}
          />
          <Field
            label="Horário em Brasília (HH:MM) · opcional"
            value={clock}
            onChangeText={setClock}
            maxLength={5}
          />
          <Text style={styles.body}>Contexto do gasto · opcional</Text>
          <Choices
            items={[
              { id: "", label: "Não informado" },
              { id: "fast_food", label: "Lanches / fast-food" },
              { id: "subscriptions", label: "Assinaturas" },
              { id: "impulse", label: "Compra por impulso" },
              { id: "beauty", label: "Estética" },
              { id: "tattoo", label: "Tatuagem" },
              { id: "travel", label: "Viagem" },
            ]}
            value={niche}
            onChange={setNiche}
          />
          <View style={styles.row}>
            <Text style={styles.body}>Gasto não planejado por mim</Text>
            <Switch
              value={unplanned}
              onValueChange={setUnplanned}
              accessibilityLabel="Gasto não planejado"
            />
          </View>
          <Text style={styles.body}>Forma de pagamento</Text>
          <Choices
            items={[
              { id: "pix", label: "Pix" },
              { id: "debit", label: "Débito" },
              { id: "credit", label: "Crédito" },
              { id: "cash", label: "Dinheiro" },
              { id: "transfer", label: "Transferência" },
              { id: "other", label: "Outra" },
            ]}
            value={payment}
            onChange={setPayment}
          />
          {kind === "expense" ? (
            <View style={styles.row}>
              <Text style={[styles.body, { flex: 1 }]}>Essencial para mim</Text>
              <Choices
                value={essential}
                onChange={setEssential}
                items={[
                  { id: "", label: "A definir" },
                  { id: "yes", label: "Sim" },
                  { id: "no", label: "Não" },
                ]}
              />
            </View>
          ) : null}
          <Text style={styles.muted}>
            No cartão, registre a compra uma vez. Não registre a fatura
            novamente como despesa.
          </Text>
          {accounts.length > 1 && (
            <>
              <Text style={styles.body}>Conta do lançamento</Text>
              <Choices
                value={accountId}
                onChange={setAccountId}
                items={accounts.map((a) => ({
                  id: String(a.id ?? ""),
                  label: a.label,
                }))}
              />
            </>
          )}
        </>
      ) : null}
      <ErrorBox message={error} />
      <Button
        busy={busy}
        label="Salvar lançamento"
        onPress={() =>
          run(() => {
            if (!category) throw new Error("Selecione uma categoria.");
            const on_date = isoDate(date);
            if (on_date > localDate())
              throw new Error("Registre apenas lançamentos já realizados.");
            return api(
              entry ? `/entries/${entry.id}` : "/entries",
              entry ? "PUT" : "POST",
              {
                request_id: requestId,
                account_id: accountId ? Number(accountId) : null,
                kind,
                category,
                amount_cents: cents(amount),
                on_date,
                description,
                essential: kind === "expense" && essential === "yes",
                essential_reviewed: kind === "expense" && !!essential,
                payment_method: payment,
                context: {
                  merchant: merchant || null,
                  address: address || null,
                  niche: niche || null,
                  unplanned,
                  local_time: clock || null,
                },
              },
            );
          })
        }
      />
    </Sheet>
  );
}
export function BudgetForm({
  budget,
  initialMonth,
  onClose,
}: {
  budget?: Budget;
  initialMonth?: string;
  onClose: () => void;
}) {
  const [category, setCategory] = useState(budget?.category || "total"),
    [amount, setAmount] = useState(
      budget ? inputMoney(budget.limit_cents) : "",
    ),
    [period, setPeriod] = useState(
      (budget?.month || initialMonth || month()).slice(0, 7),
    );
  const { busy, error, run } = useSubmit(
    onClose,
    ["budgets", "report"],
    "Limite salvo",
  );
  return (
    <Sheet
      title={budget ? "Editar orçamento" : "Defina um limite"}
      onClose={onClose}
    >
      <Text style={styles.body}>
        Quanto você quer gastar no mês? O limite geral e os limites por
        categoria são comparados separadamente.
      </Text>
      <MonthStepper value={period} onChange={setPeriod} />
      <Field
        label="Limite (R$)"
        value={amount}
        onChangeText={setAmount}
        keyboardType="decimal-pad"
      />
      <CategoryPicker
        kind="expense"
        value={category}
        onChange={setCategory}
        total
      />
      <ErrorBox message={error} />
      <Button
        label="Salvar orçamento"
        busy={busy}
        onPress={() =>
          run(() =>
            api(
              budget ? `/budgets/${budget.id}` : "/budgets",
              budget ? "PUT" : "POST",
              {
                month: isoDate(period + "-01"),
                category,
                limit_cents: cents(amount),
              },
            ),
          )
        }
      />
    </Sheet>
  );
}
const goalIdeas = [
  "Reserva de emergência",
  "Viagem",
  "Compra",
  "Estudos",
  "Quitar obrigação",
];

export function GoalForm({
  goal,
  onClose,
}: {
  goal?: Goal;
  onClose: () => void;
}) {
  const [title, setTitle] = useState(goal?.title ?? "");
  const [motivation, setMotivation] = useState(goal?.motivation ?? "");
  const [amount, setAmount] = useState(
    goal?.target_cents ? inputMoney(goal.target_cents) : "",
  );
  const [deadline, setDeadline] = useState(goal?.deadline ?? "");
  const [planned, setPlanned] = useState(
    goal?.planned_monthly_cents ? inputMoney(goal.planned_monthly_cents) : "",
  );
  const [contributionDay, setContributionDay] = useState(
    String(goal?.contribution_day ?? 1),
  );
  const [step, setStep] = useState(1);
  const [review, setReview] = useState<ReturnType<typeof plan> | null>(null);
  const [stepError, setStepError] = useState<string | null>(null);
  const { busy, error, run } = useSubmit(
    onClose,
    ["goals", "report"],
    "Objetivo salvo",
  );

  function plan() {
    if (title.trim().length < 2) throw new Error("Dê um nome ao objetivo.");
    const due = deadline.trim() ? isoDate(deadline.trim()) : null;
    if (due && due !== goal?.deadline && due < localDate())
      throw new Error("Escolha um prazo atual ou futuro.");
    const day = Number(contributionDay);
    if (!Number.isInteger(day) || day < 1 || day > 28)
      throw new Error("Escolha um dia de aporte de 1 a 28.");
    return {
      title: title.trim(),
      motivation,
      target_cents: amount.trim() ? cents(amount) : null,
      deadline: due,
      planned_monthly_cents:
        planned.trim() && !/^0(?:[.,]00)?$/.test(planned.trim())
          ? cents(planned)
          : 0,
      contribution_day: day,
    };
  }

  function next() {
    setStepError(null);
    try {
      if (title.trim().length < 2) throw new Error("Dê um nome ao objetivo.");
      if (step === 2) setReview(plan());
      setStep(step + 1);
    } catch (cause) {
      setStepError((cause as Error).message);
    }
  }

  return (
    <Sheet
      title={goal ? "Editar objetivo" : "Criar objetivo"}
      onClose={onClose}
    >
      <Text style={styles.muted}>Etapa {step} de 3</Text>
      {step === 1 ? (
        <>
          <Choices
            items={goalIdeas.map((idea) => ({ id: idea, label: idea }))}
            value={title}
            onChange={setTitle}
          />
          <Field
            label="O que você quer conquistar?"
            value={title}
            onChangeText={setTitle}
            maxLength={100}
          />
          <Field
            label="Por que isso importa? · opcional"
            value={motivation}
            onChangeText={setMotivation}
            maxLength={240}
            multiline
          />
        </>
      ) : null}
      {step === 2 ? (
        <>
          <Text style={styles.body}>
            Você pode salvar em planejamento e definir o valor e o prazo depois.
          </Text>
          <Field
            label="Meta de valor (R$) · opcional"
            value={amount}
            onChangeText={setAmount}
            keyboardType="decimal-pad"
          />
          <DateField
            label="Prazo · opcional"
            value={deadline}
            onChange={setDeadline}
          />
          <Field
            label="Aporte mensal planejado (R$) · opcional"
            value={planned}
            onChangeText={setPlanned}
            keyboardType="decimal-pad"
          />
          <Field
            label="Dia mensal do aporte (1 a 28)"
            value={contributionDay}
            onChangeText={setContributionDay}
            keyboardType="number-pad"
          />
        </>
      ) : null}
      {step === 3 && review ? (
        <>
          <Text style={styles.h2}>{review.title}</Text>
          <Text style={styles.body}>
            Meta{" "}
            {review.target_cents ? money(review.target_cents) : "a definir"} ·
            prazo {review.deadline ?? "a definir"}
          </Text>
          <Text style={styles.body}>
            {review.planned_monthly_cents
              ? `${money(review.planned_monthly_cents)} no dia ${review.contribution_day} de cada mês`
              : "Aporte mensal a definir"}
          </Text>
          <Text style={styles.muted}>
            Você registra os aportes quando reservar dinheiro.
          </Text>
        </>
      ) : null}
      <ErrorBox message={stepError || error} />
      {step < 3 ? (
        <Button
          label={step === 1 ? "Continuar" : "Revisar objetivo"}
          onPress={next}
        />
      ) : (
        <Button
          label="Salvar objetivo"
          busy={busy}
          onPress={() =>
            run(() =>
              api(
                goal ? `/goals/${goal.id}` : "/goals",
                goal ? "PUT" : "POST",
                review,
              ),
            )
          }
        />
      )}
      {step > 1 ? (
        <Button
          label="Voltar etapa"
          secondary
          disabled={busy}
          onPress={() => {
            setStepError(null);
            setStep(step - 1);
          }}
        />
      ) : null}
    </Sheet>
  );
}
export function ContributionForm({
  goal,
  onClose,
  withdrawal = false,
}: {
  goal: Goal;
  onClose: () => void;
  withdrawal?: boolean;
}) {
  const accounts = useFinance((s) => s.accounts).filter(
    (a) => withdrawal || !a.archived,
  );
  const [accountId, setAccountId] = useState("");
  const [amount, setAmount] = useState(""),
    [date, setDate] = useState(localDate()),
    [requestId] = useState(Crypto.randomUUID());
  const { busy, error, run } = useSubmit(
    onClose,
    [...MOVEMENT, "goals"],
    withdrawal ? "Resgate registrado" : "Aporte registrado",
  );
  return (
    <Sheet
      title={withdrawal ? "Registrar um resgate" : "Registrar uma reserva"}
      onClose={onClose}
    >
      <Text style={styles.h2}>{goal.title}</Text>
      <Text style={styles.body}>
        {withdrawal
          ? "O resgate reduz a reserva da meta e libera o valor na conta de origem. Nenhuma receita é criada."
          : "O aporte reduz o disponível e fica reservado neste objetivo. O app não movimenta sua conta bancária."}
      </Text>
      {accounts.length > 1 && (
        <>
          <Text style={styles.body}>Conta da reserva</Text>
          <Choices
            value={accountId}
            onChange={setAccountId}
            items={accounts.map((a) => ({
              id: String(a.id ?? ""),
              label: a.label,
            }))}
          />
        </>
      )}
      <Field
        label="Valor (R$)"
        value={amount}
        onChangeText={setAmount}
        keyboardType="decimal-pad"
      />
      <DateField label="Data" value={date} onChange={setDate} />
      <ErrorBox message={error} />
      <Button
        label={withdrawal ? "Confirmar resgate" : "Registrar aporte"}
        busy={busy}
        onPress={() =>
          run(() =>
            api(
              `/goals/${goal.id}/${withdrawal ? "withdrawals" : "contributions"}`,
              "POST",
              {
                request_id: requestId,
                account_id: accountId ? Number(accountId) : null,
                amount_cents: cents(amount),
                on_date: isoDate(date),
              },
            ),
          )
        }
      />
    </Sheet>
  );
}
