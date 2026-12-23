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
