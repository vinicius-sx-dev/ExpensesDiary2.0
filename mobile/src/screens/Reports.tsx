import React, { useEffect, useRef, useState } from "react";
import { ScrollView, Text, View } from "react-native";
import {
  Button,
  Card,
  colors,
  ErrorBox,
  DateField,
  Progress,
  styles,
} from "../components/ui";
import { Page } from "../components/Page";
import { PhotoHeader } from "../components/Photo";
import { useFinance } from "../stores/finance";
import { useMinor } from "../lib/family";
import { api } from "../lib/api";
import { monthTitle, shortDate } from "../lib/days";
import { Report, Insight, isoDate, localDate, money } from "../lib/types";
import { FinanceCharts } from "../components/FinanceCharts";
import { exportPng } from "../lib/reportImage";
import { exportPeriodPdf, exportReportPdf } from "../lib/reportPdf";

type PeriodTotals = {
  income_cents: number;
  expense_cents: number;
  net_cents: number;
};
type PeriodAnalysis = PeriodTotals & {
  start: string;
  end: string;
  days: number;
  categories: { kind: string; category: string; amount_cents: number }[];
  previous: PeriodTotals & { start: string; end: string };
};

function monthRange(offset: number) {
  const [year, month] = localDate().split("-").map(Number);
  const day = (value: number) => new Date(value).toISOString().slice(0, 10);
  const last = day(Date.UTC(year!, month! + offset, 0));
  return {
    start: day(Date.UTC(year!, month! - 1 + offset, 1)),
    end: last > localDate() ? localDate() : last,
  };
}

function PeriodAnalysisCard() {
  const categories = useFinance((s) => s.categories);
  const image = useRef<React.ComponentRef<typeof View>>(null);
  const today = localDate();
  const [start, setStart] = useState(today.slice(0, 7) + "-01");
  const [end, setEnd] = useState(today);
  const [result, setResult] = useState<PeriodAnalysis | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load(range = { start, end }) {
    setStart(range.start);
    setEnd(range.end);
    setBusy(true);
    setError(null);
    try {
      setResult(
        await api<PeriodAnalysis>(
          `/reports/period?start=${isoDate(range.start)}&end=${isoDate(range.end)}`,
        ),
      );
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function save(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <Text style={styles.h2}>Relatório mensal ou por período</Text>
      <Button
        label="Este mês"
        busy={busy}
        onPress={() => load(monthRange(0))}
      />
      <Button
        label="Mês passado"
        secondary
        busy={busy}
        onPress={() => load(monthRange(-1))}
      />
      <DateField label="De" value={start} onChange={setStart} />
      <DateField label="Até" value={end} onChange={setEnd} />
      <Button
        label="Comparar períodos"
        secondary
        busy={busy}
        onPress={() => load()}
      />
      <ErrorBox message={error} />
      {result ? (
        <>
          <View
            ref={image}
            collapsable={false}
            style={{ gap: 12, backgroundColor: colors.surface, padding: 8 }}
          >
            <Text style={styles.body}>
              {shortDate(result.start)} a {shortDate(result.end)} ·{" "}
              {result.days} dias
            </Text>
            <Text style={styles.muted}>
              Período anterior de igual duração:{" "}
              {shortDate(result.previous.start)} a{" "}
              {shortDate(result.previous.end)}
            </Text>
            <Text style={styles.body}>
              Receitas {money(result.income_cents)} · antes{" "}
              {money(result.previous.income_cents)}
            </Text>
            <Text style={styles.body}>
              Consumo líquido {money(result.expense_cents)} · antes{" "}
              {money(result.previous.expense_cents)}
            </Text>
            <Text style={styles.body}>
              Fluxo líquido {money(result.net_cents)} · antes{" "}
              {money(result.previous.net_cents)}
            </Text>
            <Text style={styles.muted}>
              Os valores refletem os movimentos registrados. Estornos podem
              gerar consumo líquido negativo.
            </Text>
            {result.categories
              .filter((c) => c.kind === "expense" && c.amount_cents > 0)
              .sort((a, b) => b.amount_cents - a.amount_cents)
              .slice(0, 8)
              .map((c) => (
                <View key={c.category} style={{ gap: 4 }}>
                  <Text style={styles.body}>
                    {categories.find((x) => x.id === c.category)?.label ??
                      c.category}{" "}
                    · {money(c.amount_cents)}
                  </Text>
                  <Progress
                    value={(c.amount_cents / result.expense_cents) * 100}
                    label={`Parte dos gastos em ${c.category}`}
                  />
                </View>
              ))}
          </View>
          <Button
            label="Exportar PDF"
            secondary
            busy={busy}
            onPress={() => save(() => exportPeriodPdf(result, categories))}
          />
          <Button
            label="Exportar imagem PNG"
            secondary
            busy={busy}
            onPress={() =>
              save(() =>
                exportPng(image, `caderneta-${result.start}-${result.end}`),
              )
            }
          />
        </>
      ) : null}
    </Card>
  );
}

type Recurrence = {
  merchant: string;
  last_date: string;
  cadence: "weekly" | "fortnightly" | "monthly";
  occurrences: number;
  median_cents: number;
  min_cents: number;
  max_cents: number;
};
const cadenceNames = {
  weekly: "semanal",
  fortnightly: "quinzenal",
  monthly: "mensal",
};

function RecurrenceOverview() {
  const [result, setResult] = useState<{
    start: string;
    end: string;
    results: Recurrence[];
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function load() {
    setBusy(true);
    setError(null);
    try {
      setResult(await api("/advisor/recurrences"));
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card>
      <Text style={styles.h2}>Recorrências observadas</Text>
      <Button label="Ver recorrências" secondary busy={busy} onPress={load} />
      <ErrorBox message={error} />
      {result ? (
        <Text style={styles.muted}>
          De {shortDate(result.start)} a {shortDate(result.end)}. A frequência
          observada ajuda a planejar. Compras futuras continuam fora dos totais.
        </Text>
      ) : null}
      {result?.results.length === 0 ? (
        <Text style={styles.body}>
          Sem evidência suficiente de recorrência no período.
        </Text>
      ) : null}
      {result?.results.map((item, index) => (
        <Text key={index} style={styles.body}>
          {item.merchant} · {cadenceNames[item.cadence]} · {item.occurrences}{" "}
          datas · mediana {money(item.median_cents)} · faixa{" "}
          {money(item.min_cents)} a {money(item.max_cents)}
        </Text>
      ))}
    </Card>
  );
}

export const Reports = React.memo(function Reports() {
  const minor = useMinor();
  const page = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const onOpenSaved = () => page.current?.scrollTo({ y: 0, animated: true });
  const current = useFinance((s) => s.report),
    categories = useFinance((s) => s.categories);
  const [date, setDate] = useState(current?.week_start || ""),
    [report, setReport] = useState<Report | null>(null),
    [historyCursor, setHistoryCursor] = useState<string | null>(null),
    [history, setHistory] = useState<Report[]>([]),
    [busy, setBusy] = useState(false),
    [error, setError] = useState<string | null>(null),
    [message, setMessage] = useState("");
  const charts = useRef<React.ComponentRef<typeof View>>(null);
  const r = report || current;
  const insight = r?.insight;
  useEffect(() => {
    if (!date && current) setDate(current.week_start);
  }, [current, date]);
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    setMessage("");
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Page ref={page}>
      <PhotoHeader
        name="beach"
        title="Uma pausa para olhar"
        detail="Números calculados pelo app, comparados com o que você planejou."
      />
      <PeriodAnalysisCard />
      <RecurrenceOverview />
      <DateField
        label="Início da semana · segunda-feira"
        value={date}
        onChange={setDate}
      />
      <Button
        label="Consultar semana"
        busy={busy}
        onPress={() =>
          run(async () => {
            setReport(
              await api<Report>("/reports/weekly?week_start=" + isoDate(date)),
            );
          })
        }
      />
      <ErrorBox message={error} />
      {message ? (
        <Text accessibilityRole="alert" style={styles.body}>
          {message}
        </Text>
      ) : null}
      {r ? (
        <>
          <Button
            label="Exportar PDF do relatório exibido"
            secondary
            busy={busy}
            onPress={() =>
              run(async () => {
                await exportReportPdf(r, categories, insight);
                setMessage("PDF exportado ou encaminhado ao compartilhamento.");
              })
            }
          />
          <Button
            label="Exportar gráficos em PNG"
            secondary
            busy={busy}
            onPress={() =>
              run(() => exportPng(charts, `caderneta-graficos-${r.week_start}`))
            }
          />
          <View
            ref={charts}
            collapsable={false}
            style={{ gap: 16, backgroundColor: colors.paper }}
          >
            <FinanceCharts report={r} categories={categories} />
          </View>
          <Card color={colors.meadow}>
            <Text style={styles.h2}>
              {r.week_start.split("-").reverse().join("/")} —{" "}
              {r.week_end.split("-").reverse().join("/")}
            </Text>
            <Text style={styles.muted}>
              {r.partial ? "Semana em andamento" : "Semana encerrada"}
            </Text>
            {[
              ["Receitas registradas", r.income_cents],
              ["Despesas registradas", r.expense_cents],
              ["Fluxo líquido", r.net_cents],
              [
                "Aportes na semana",
                r.contributed_week_cents ?? r.reserved_cents,
              ],
              ...(r.withdrawn_cents
                ? [["Resgates na semana", r.withdrawn_cents]]
                : []),
              ...(r.net_reserved_week_cents != null
                ? [
                    ["Variação da reserva", r.net_reserved_week_cents],
                    ["Reserva acumulada", r.reserved_total_cents ?? 0],
                  ]
                : []),
              ["Fluxo após aportes e resgates", r.unreserved_flow_cents],
              ...(r.available_cents !== undefined
                ? [["Saldo disponível até esta data", r.available_cents]]
                : []),
            ].map(([label, value]) => (
              <View key={label} style={styles.row}>
                <Text style={[styles.body, { flex: 1 }]}>{label}</Text>
                <Text style={[styles.body, { fontWeight: "700" }]}>
                  {money(Number(value))}
                </Text>
              </View>
            ))}
          </Card>
          <Text style={styles.h2}>Onde seu dinheiro passou</Text>
          {r.categories.map((c) => (
            <Card key={c.category}>
              <View style={styles.row}>
                <Text style={[styles.body, { flex: 1 }]}>
                  {categories.find((x) => x.id === c.category)?.label ||
                    c.category}
                </Text>
                <Text style={styles.h2}>{money(c.amount_cents)}</Text>
              </View>
              {(c.essential_cents || 0) > 0 ? (
                <Text style={styles.muted}>
                  {money(c.essential_cents || 0)} marcados por você como
                  essenciais
                </Text>
              ) : null}
              {r.expense_cents > 0 &&
              r.categories.every((category) => category.amount_cents >= 0) ? (
                <Progress
                  label="Participação nas despesas"
                  value={(c.amount_cents / r.expense_cents) * 100}
                />
              ) : null}
            </Card>
          ))}
          {!r.categories.length ? (
            <Text style={styles.body}>
              Sem despesas registradas nesta semana.
            </Text>
          ) : null}
          <Text style={styles.h2}>Seus limites, no contexto do mês</Text>
          {r.budgets.map((b) => (
            <Card key={b.id}>
              <Text style={styles.h2}>
                {b.category === "total"
                  ? "Todos os gastos"
                  : categories.find((c) => c.id === b.category)?.label}{" "}
                · {monthTitle(b.month)}
              </Text>
              <Text style={styles.body}>
                {money(b.spent_cents)} de {money(b.limit_cents)}
              </Text>
              <Text style={styles.body}>
                {b.remaining_cents < 0
                  ? `Acima do limite em ${money(-b.remaining_cents)}`
                  : `Dentro do limite · restam ${money(b.remaining_cents)}`}
              </Text>
            </Card>
          ))}
          {!r.budgets.length ? (
            <Text style={styles.muted}>
              Sem orçamento definido para este período. Isso não significa estar
              dentro do orçamento.
            </Text>
          ) : null}
          <Card color={colors.peach}>
            <Text style={styles.h2}>O próximo passo dos objetivos</Text>
            <Text style={styles.body}>
              Reserva semanal estimada: {money(r.required_weekly_cents)}
            </Text>
            {r.goals.map((g) => (
              <Text key={g.id} style={styles.body}>
                {g.title}: {money(g.saved_cents)} de {money(g.target_cents)} ·{" "}
                {g.status === "completed"
                  ? "Concluído"
                  : g.status === "overdue"
                    ? "Prazo vencido"
                    : `${money(g.required_weekly_cents)} por semana`}
              </Text>
            ))}
            <Text style={styles.muted}>{r.note}</Text>
          </Card>
          <Button
            label="Salvar retrato e exportar PDF"
            secondary
            busy={busy}
            onPress={() =>
              run(async () => {
                const saved = await api<Report>(
                  "/reports/weekly?week_start=" + r.week_start,
                  "POST",
                );
                setReport(saved);
                setHistory((rows) => [
                  saved,
                  ...rows.filter((row) => row.week_start !== saved.week_start),
                ]);
                setMessage("Retrato semanal salvo.");
                try {
                  await exportReportPdf(saved, categories, saved.insight);
                  setMessage(
                    "Retrato salvo. Exportação de PDF concluída ou encaminhada ao compartilhamento.",
                  );
                } catch {
                  throw new Error(
                    "Retrato salvo, mas não foi possível exportar o PDF. Use Exportar PDF para tentar novamente. Confira se as dependências nativas estão instaladas.",
                  );
                }
              })
            }
          />
          {minor ? null : (
            <Card>
              <Text style={styles.h2}>Uma segunda perspectiva</Text>
              <Text style={styles.muted}>
                Ao solicitar, você envia totais por categoria, limites e
                progresso de metas para o Google Gemini (ou para a Groq, se ele
                falhar). Nomes, e-mail e descrições não são enviados. Os
                comentários podem conter erros e serão salvos no retrato desta
                semana.
              </Text>
              <Button
                label="Enviar totais e pedir comentários à IA"
                busy={busy}
                onPress={() =>
                  run(async () => {
                    await api<Insight>(
                      "/reports/weekly/insights?week_start=" + r.week_start,
                      "POST",
                    );
                    setReport(
                      await api<Report>(
                        "/reports/weekly?week_start=" + r.week_start,
                      ),
                    );
                  })
                }
              />
              {insight ? (
                <>
                  <Text style={styles.body}>{insight.summary}</Text>
                  {insight.suggestions.map((s, i) => (
                    <Text key={i} style={styles.body}>
                      • {s}
                    </Text>
                  ))}
                </>
              ) : null}
            </Card>
          )}
        </>
      ) : null}
      <Button
        label="Ver últimos retratos salvos"
        secondary
        busy={busy}
        onPress={() =>
          run(async () => {
            const { items: rows, next_cursor } = await api<{
              items: Report[];
              next_cursor: string | null;
            }>("/reports/history/page");
            setHistoryCursor(next_cursor);
            setHistory(rows);
            if (!rows.length) setMessage("Nenhum retrato salvo ainda.");
          })
        }
      />
      {historyCursor && (
        <Button
          label="Carregar retratos anteriores"
          busy={busy}
          secondary
          onPress={() =>
            run(async () => {
              const page = await api<{
                items: Report[];
                next_cursor: string | null;
              }>(
                "/reports/history/page?cursor=" +
                  encodeURIComponent(historyCursor),
              );
              setHistory((rows) => [...rows, ...page.items]);
              setHistoryCursor(page.next_cursor);
            })
          }
        />
      )}
      {history.map((h) => (
        <Button
          key={h.week_start}
          label={`Abrir semana de ${shortDate(h.week_start)}`}
          secondary
          busy={busy}
          onPress={() =>
            run(async () => {
              setReport(h);
              setDate(h.week_start);
              setMessage(
                "Exibindo retrato salvo; consulte a semana para recalcular os dados atuais.",
              );
              onOpenSaved();
              await exportReportPdf(h, categories, h.insight);
            })
          }
        />
      ))}
    </Page>
  );
});
