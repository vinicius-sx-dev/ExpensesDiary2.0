import React, { useState } from "react";
import { Text, View, useWindowDimensions } from "react-native";
import { dayMonth, Outlook } from "../lib/planning";
import { isVeiled, money } from "../lib/types";
import { Button, Card, Reveal, colors, display, styles } from "./ui";

function Line({
  label,
  value,
  strong = false,
}: {
  label: string;
  value: string;
  strong?: boolean;
}) {
  const weight = strong ? ({ fontWeight: "700" } as const) : null;
  return (
    <View
      accessible
      accessibilityLabel={`${label}: ${value}`}
      style={styles.row}
    >
      <Text style={[styles.body, { flex: 1 }, weight]}>{label}</Text>
      <Text style={[styles.body, weight]}>{value}</Text>
    </View>
  );
}

/** The number of the day, over the green block of the first screen. */
export function DailyAmount({ value }: { value: Outlook }) {
  const { width } = useWindowDimensions();
  const over = value.today_left_cents < 0;
  const short = value.short_cents > 0;
  const amount = short ? value.short_cents : Math.abs(value.today_left_cents);
  const label = short
    ? `Falta para as contas até ${dayMonth(value.until)}`
    : over
      ? "Hoje você passou do valor em"
      : "Você pode gastar hoje";
  const soft = { color: colors.onAccent, fontSize: 15, lineHeight: 22 };
  return (
    <View accessible accessibilityRole="summary" style={{ gap: 4 }}>
      <Text style={soft}>{label}</Text>
      <Text
        adjustsFontSizeToFit
        numberOfLines={1}
        style={{
          fontFamily: display,
          color: colors.white,
          fontSize: width < 360 ? 38 : 48,
          lineHeight: 56,
        }}
      >
        {money(amount)}
      </Text>
      <Text style={soft}>
        {short
          ? "Seu saldo registrado não cobre tudo o que vence no período."
          : value.tomorrow_cents === null
            ? `Vale só para hoje${value.basis === "income" ? ", véspera do seu recebimento" : ", último dia do mês"}.`
            : `${over ? "A partir de amanhã" : "Nos outros dias"}, ${money(value.tomorrow_cents)} por dia até ${dayMonth(value.until)}.`}
      </Text>
    </View>
  );
}

/** Where the number came from, what is expected and how the rhythm is going. */
export function DailyDetails({
  value,
  onBills,
}: {
  value: Outlook;
  onBills: () => void;
}) {
  const [open, setOpen] = useState(false);
  const { after_income: after, income, pace } = value;
  return (
    <Card>
      {income && after ? (
        <Text style={styles.body}>
          {income.late
            ? `${income.title} de ${money(after.amount_cents)} era esperado em ${dayMonth(income.due_on)}. Quando cair, serão ${money(after.daily_cents)} por dia até ${dayMonth(after.until)}.`
            : `Contando ${income.title.toLowerCase()} de ${money(after.amount_cents)} previsto para ${dayMonth(income.due_on)}: ${money(after.daily_cents)} por dia até ${dayMonth(after.until)}.`}
        </Text>
      ) : (
        <Text style={styles.body}>
          Informe quando você recebe para o cálculo ir até o próximo
          recebimento. Por enquanto, ele vai até o fim do mês.
        </Text>
      )}
      {value.expected_daily_cents !== null ? (
        <Text style={styles.body}>
          Se também entrarem os outros {money(value.expected_cents)} previstos,
          ficam {money(value.expected_daily_cents)} por dia.
        </Text>
      ) : null}
      {pace ? (
        <Text style={styles.body}>
          {pace.runs_out_on
            ? `No seu ritmo de ${money(pace.daily_cents)} por dia, o dinheiro acaba em ${dayMonth(pace.runs_out_on)}.`
            : `No seu ritmo de ${money(pace.daily_cents)} por dia, sobram ${money(Math.max(0, pace.ends_cents))} em ${dayMonth(value.until)}.`}
        </Text>
      ) : null}
      {!income ? (
        <Button
          label="Informar quando recebo"
          icon="income"
          secondary
          onPress={onBills}
        />
      ) : null}
      <Button
        label={open ? "Fechar a conta" : "Como chegamos nesse valor"}
        icon={open ? "close" : "down"}
        quiet
        onPress={() => setOpen(!open)}
      />
      {open ? (
        <Reveal>
          <Line
            label="Saldo no começo do dia"
            value={money(value.available_cents + value.spent_today_cents)}
          />
          <Line
            label={`Contas até ${dayMonth(value.until)} (${value.bills_count})`}
            value={"− " + money(value.bills_cents)}
          />
          <Line
            label="Aportes prometidos aos objetivos"
            value={"− " + money(value.goals_cents)}
          />
          <Line
            label="Dias, contando hoje"
            value={"÷ " + (isVeiled() ? "•" : String(value.days))}
          />
          <Line label="Valor por dia" value={money(value.daily_cents)} strong />
          <Line
            label="Gastos de hoje"
            value={"− " + money(value.spent_today_cents)}
          />
          <Text style={styles.muted}>
            O dinheiro guardado para objetivos já está fora do saldo. Mercado,
            transporte e lazer saem deste valor. Contas que você não cadastrou
            não foram descontadas.
          </Text>
          <Button label="Ver minhas contas" secondary onPress={onBills} />
        </Reveal>
      ) : null}
    </Card>
  );
}
