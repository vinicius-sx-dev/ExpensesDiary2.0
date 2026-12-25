type Habit = {
  strategy: string;
  title: string;
  body: string;
  discreet_body: string;
  alert_at: string | null;
};
export type LocalAlert = {
  key: string;
  title: string;
  body: string;
  date: Date;
};

/** Next four weeks, best savings first, one per day and at most `perWeek` habits. */
export function alertPlan(
  habits: Habit[],
  perWeek: number,
  discreet: boolean,
  now: Date,
): LocalAlert[] {
  const days = new Set<string>();
  const chosen: { habit: Habit; first: Date }[] = [];
  for (const habit of habits) {
    if (!habit.alert_at || chosen.length >= perWeek) continue;
    const first = new Date(habit.alert_at);
    if (Number.isNaN(first.getTime()) || days.has(first.toDateString()))
      continue;
    days.add(first.toDateString());
    chosen.push({ habit, first });
  }
  return chosen.flatMap(({ habit, first }) =>
    [0, 1, 2, 3].flatMap((week) => {
      const date = new Date(first.getTime() + week * 7 * 86_400_000);
      return date > now
        ? [
            {
              key: `${habit.strategy}:${date.toISOString().slice(0, 10)}`,
              title: discreet ? "Uma ideia para hoje" : habit.title,
              body: discreet ? habit.discreet_body : habit.body,
              date,
            },
          ]
        : [];
    }),
  );
}

type Bill = {
  title: string;
  kind: string;
  status: string;
  due_on: string;
  amount_cents: number;
};
/** One reminder per due date, at the first allowed hour, `before` days earlier. */
export function billPlan(
  bills: Bill[],
  before: number,
  hour: number,
  discreet: boolean,
  now: Date,
  money: (cents: number) => string,
): LocalAlert[] {
  const days = new Map<string, Bill[]>();
  for (const bill of bills)
    if (bill.kind === "expense" && bill.status === "open")
      days.set(bill.due_on, [...(days.get(bill.due_on) ?? []), bill]);
  const when =
    before === 0 ? "hoje" : before === 1 ? "amanhã" : `em ${before} dias`;
  return [...days].sort().flatMap(([due, list]) => {
    // Brazil has had no daylight saving time since 2019: Brasília is always UTC-3.
    const date = new Date(
      `${due}T${String(hour).padStart(2, "0")}:00:00-03:00`,
    );
    date.setTime(date.getTime() - before * 86_400_000);
    if (date <= now) return [];
    const total = money(list.reduce((sum, b) => sum + b.amount_cents, 0));
    const names = list.map((b) => b.title);
    return [
      {
        key: due,
        title:
          list.length === 1
            ? discreet
              ? `Uma conta vence ${when}`
              : `${names[0]} vence ${when}`
            : `${list.length} contas vencem ${when}`,
        body: discreet
          ? "Abra o app para ver."
          : list.length === 1
            ? total
            : `${names.slice(0, 3).join(", ")}${names.length > 3 ? " e outras" : ""}. Total de ${total}.`,
        date,
      },
    ];
  });
}
