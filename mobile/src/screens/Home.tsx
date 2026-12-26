import React from "react";
import { Text, View, useWindowDimensions } from "react-native";
import { DailyAmount, DailyDetails } from "../components/DailyAmount";
import { FinanceCharts } from "../components/FinanceCharts";
import { FirstSteps } from "../components/FirstSteps";
import { Icon } from "../components/Icon";
import { DailyLesson, NewsEntry } from "../components/Learn";
import { Page } from "../components/Page";
import { Photo } from "../components/Photo";
import { Tap } from "../components/Tap";
import { toast } from "../components/Toast";
import { SuggestionList } from "../components/SuggestionList";
import {
  Button,
  Card,
  Empty,
  Placeholder,
  Progress,
  colors,
  display,
  styles,
} from "../components/ui";
import { useLook } from "../lib/look";
import { money } from "../lib/types";
import { useFinance } from "../stores/finance";

function greeting() {
  const now = new Date();
  const part = (options: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat("pt-BR", {
      timeZone: "America/Sao_Paulo",
      ...options,
    }).format(now);
  const hour = Number(part({ hour: "2-digit", hourCycle: "h23" }));
  return {
    hello:
      hour < 5 || hour >= 18
        ? "Boa noite"
        : hour < 12
          ? "Bom dia"
          : "Boa tarde",
    day: part({ weekday: "long", day: "numeric", month: "long" }),
  };
}

export const Home = React.memo(function Home({
  onLedger,
  onPlans,
  onReport,
  onAdvisor,
}: {
  onLedger: () => void;
  onPlans: () => void;
  onReport: () => void;
  onAdvisor: () => void;
}) {
  const report = useFinance((s) => s.report);
  const categories = useFinance((s) => s.categories);
  const outlook = useFinance((s) => s.outlook);
  const hidden = useLook((s) => s.hidden);
  const change = useLook((s) => s.change);
  // Without a movement there is no balance to divide yet.
  const daily = outlook?.steps.entries ? outlook : null;
  const steps = Object.values(outlook?.steps ?? {});
  const failed = useFinance((s) => !!s.error);
  const { width } = useWindowDimensions();
  const { hello, day } = greeting();
  const goals =
    report?.goals.filter((g) => g.status !== "completed").length ?? 0;
  return (
    <Page>
      <View
        style={{
          borderRadius: 26,
          overflow: "hidden",
          backgroundColor: colors.accent,
        }}
      >
        <View>
          <Photo name="market" height={width >= 600 ? 230 : 172} />
          <View
            style={{
              position: "absolute",
              left: 14,
              bottom: 14,
              backgroundColor: colors.paper,
              borderRadius: 14,
              paddingHorizontal: 14,
              paddingVertical: 8,
            }}
          >
            <Text
              accessibilityRole="header"
              style={[styles.title, { fontSize: 25, lineHeight: 30 }]}
            >
              {hello}
            </Text>
            <Text style={styles.muted}>{day}</Text>
          </View>
        </View>
        <View style={{ padding: 20, gap: 6 }}>
          {daily ? <DailyAmount value={daily} /> : null}
          <View style={[styles.row, { marginTop: daily ? 10 : 0 }]}>
            <View style={{ flex: 1 }}>
              <Text style={{ color: colors.onAccent, fontSize: 15 }}>
                Saldo disponível registrado
              </Text>
              <Text
                adjustsFontSizeToFit
                numberOfLines={1}
                style={{
                  fontFamily: display,
                  color: colors.white,
                  fontSize: daily ? 22 : width < 360 ? 34 : 42,
                  lineHeight: daily ? 28 : 48,
                }}
              >
                {report
                  ? money(
                      report.available_cents ?? report.unreserved_flow_cents,
                    )
                  : failed
                    ? "Indisponível"
                    : "…"}
              </Text>
            </View>
            <Tap
              accessibilityRole="button"
              accessibilityLabel={
                hidden ? "Mostrar valores" : "Esconder valores"
              }
              onPress={() => {
                void change({ hidden: !hidden }).catch(() => {});
                toast(hidden ? "Valores à mostra" : "Valores escondidos");
              }}
              style={{
                width: 48,
                height: 48,
                borderRadius: 24,
                alignItems: "center",
                justifyContent: "center",
                backgroundColor: colors.shade,
              }}
            >
              <Icon name={hidden ? "hidden" : "eye"} color={colors.white} />
            </Tap>
          </View>
          <View style={[styles.row, { marginTop: 6 }]}>
            <Text style={{ color: colors.onAccent, flex: 1, lineHeight: 21 }}>
              Entrou na semana{"\n"}
              <Text style={{ fontWeight: "700", fontSize: 16 }}>
                {report ? money(report.income_cents) : "—"}
              </Text>
            </Text>
            <Text style={{ color: colors.onAccent, flex: 1, lineHeight: 21 }}>
              Saiu na semana{"\n"}
              <Text style={{ fontWeight: "700", fontSize: 16 }}>
                {report ? money(report.expense_cents) : "—"}
              </Text>
            </Text>
          </View>
        </View>
      </View>
      {outlook && !outlook.guide_hidden && steps.some((done) => !done) ? (
        <FirstSteps value={outlook} onLedger={onLedger} onPlans={onPlans} />
      ) : null}
      {daily ? <DailyDetails value={daily} onBills={onPlans} /> : null}
      {!report && !failed ? <Placeholder lines={2} /> : null}
      <SuggestionList limit={1} onMore={onAdvisor} />
      <DailyLesson />
      {report ? (
        <View style={[styles.row, { alignItems: "stretch", flexWrap: "wrap" }]}>
          <View style={{ flex: 1, minWidth: 140 }}>
            <Card color={colors.lime}>
              <Text style={styles.muted}>Guardado para objetivos</Text>
              <Text style={styles.h2}>
                {report.reserved_total_cents == null
                  ? "—"
                  : money(report.reserved_total_cents)}
              </Text>
            </Card>
          </View>
          <View style={{ flex: 1, minWidth: 140 }}>
            <Card color={colors.pink}>
              <Text style={[styles.muted, { color: colors.ink }]}>
                Objetivos em andamento
              </Text>
              <Text style={styles.h2}>{goals}</Text>
            </Card>
          </View>
        </View>
      ) : null}
      {report ? (
        <>
          <Text accessibilityRole="header" style={styles.h2}>
            Como estão seus limites
          </Text>
          {report.budgets.length ? (
            report.budgets.slice(0, 3).map((b) => (
              <Card key={b.id}>
                <View style={styles.row}>
                  <Text style={[styles.body, { fontWeight: "700", flex: 1 }]}>
                    {b.category === "total"
                      ? "Todos os gastos"
                      : categories.find((c) => c.id === b.category)?.label}
                  </Text>
                  <Text
                    style={{
                      fontWeight: "600",
                      color:
                        b.status === "exceeded" ? colors.danger : colors.green,
                    }}
                  >
                    {b.status === "exceeded"
                      ? "Acima do limite"
                      : b.status === "attention"
                        ? "Atenção"
                        : "Dentro do limite"}
                  </Text>
                </View>
                <Progress
                  value={(b.spent_cents / b.limit_cents) * 100}
                  label="Uso do orçamento"
                />
                <Text style={styles.muted}>
                  {money(b.spent_cents)} de {money(b.limit_cents)}
                </Text>
              </Card>
            ))
          ) : (
            <Empty
              title="Defina seu primeiro limite"
              detail="Com um orçamento, você vê a cada compra quanto ainda pode gastar no mês."
            />
          )}
          <Button
            label="Cuidar dos meus planos"
            icon="plans"
            secondary
            onPress={onPlans}
          />
          <FinanceCharts report={report} categories={categories} />
          <Button
            label="Ver meu relatório"
            icon="reports"
            secondary
            onPress={onReport}
          />
        </>
      ) : null}
      <NewsEntry />
    </Page>
  );
});
