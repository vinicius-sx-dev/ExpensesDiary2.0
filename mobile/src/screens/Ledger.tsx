import * as Crypto from "expo-crypto";
import React, {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react";
import { FlatList, Text, View } from "react-native";
import { Icon, IconName } from "../components/Icon";
import { MovementRow } from "../components/MovementRow";
import { pageStyle, usePull } from "../components/Page";
import { Tap } from "../components/Tap";
import { toast } from "../components/Toast";
import {
  Button,
  Choices,
  Confirm,
  Empty,
  ErrorBox,
  Field,
  Placeholder,
  Reveal,
  Sheet,
  colors,
  styles,
} from "../components/ui";
import { EntryForm } from "../components/FinanceForms";
import { api } from "../lib/api";
import { useCached } from "../lib/cache";
import { dayTitle } from "../lib/days";
import { Entry, Movement, MovementPage, localDate, money } from "../lib/types";
import { MOVEMENT, useFinance } from "../stores/finance";

const StatementImport = lazy(() =>
  import("../components/StatementImport").then((m) => ({
    default: m.StatementImport,
  })),
);
const BankConnections = lazy(() =>
  import("../components/BankConnections").then((m) => ({
    default: m.BankConnections,
  })),
);
const AccountManager = lazy(() =>
  import("../components/AccountManager").then((m) => ({
    default: m.AccountManager,
  })),
);

type Panel = "import" | "banks" | "accounts";
type Line = { key: string; day: string } | { key: string; item: Movement };
const refreshAll = () => void useFinance.getState().load(...MOVEMENT, "goals");

function Shortcut({
  icon,
  label,
  open,
  badge,
  onPress,
}: {
  icon: IconName;
  label: string;
  open: boolean;
  badge?: string | undefined;
  onPress: () => void;
}) {
  return (
    <Tap
      accessibilityRole="button"
      accessibilityLabel={badge ? `${label}, ${badge}` : label}
      accessibilityState={{ expanded: open }}
      aria-expanded={open}
      onPress={onPress}
      style={{
        flexGrow: 1,
        flexBasis: 88,
        minHeight: 88,
        borderRadius: 18,
        padding: 11,
        gap: 8,
        justifyContent: "space-between",
        backgroundColor: open ? colors.accent : colors.lime,
      }}
    >
      <Icon name={icon} color={open ? colors.white : colors.greenDark} />
      <Text
        style={{
          fontSize: 13.5,
          lineHeight: 18,
          fontWeight: "700",
          color: open ? colors.white : colors.ink,
        }}
      >
        {label}
      </Text>
      {badge ? (
        <Text
          style={{ fontSize: 12, color: open ? colors.white : colors.danger }}
        >
          {badge}
        </Text>
      ) : null}
    </Tap>
  );
}

function Reversal({ item, onClose }: { item: Movement; onClose: () => void }) {
  const [requestId] = useState(() => Crypto.randomUUID());
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <Sheet title="Reverter movimento" onClose={onClose}>
      <Text style={styles.body}>
        Reverter integralmente {money(item.amount_cents)} em {localDate()}? O
        original será preservado.
      </Text>
      <Field
        label="Motivo da reversão"
        maxLength={240}
        value={reason}
        onChangeText={setReason}
      />
      <ErrorBox message={error} />
      <Button
        label="Reverter"
        danger
        busy={busy}
        disabled={!reason.trim()}
        onPress={async () => {
          setBusy(true);
          setError(null);
          try {
            await api(`/reversals/${item.kind}/${item.id}`, "POST", {
              reason: reason.trim(),
              on_date: localDate(),
              request_id: requestId,
            });
            toast("Movimento revertido");
            refreshAll();
            onClose();
          } catch (cause) {
            setError((cause as Error).message);
            setBusy(false);
          }
        }}
      />
      <Button label="Cancelar" secondary onPress={onClose} />
    </Sheet>
  );
}

export const Ledger = React.memo(function Ledger({
  capture = 0,
}: {
  capture?: number;
}) {
  const entries = useFinance((s) => s.entries);
  const categories = useFinance((s) => s.categories);
  const more = useFinance((s) => s.more);
  const paging = useFinance((s) => s.paging);
  const loadMore = useFinance((s) => s.loadMore);
  const waiting = useFinance((s) => !s.loadedAt && !s.error);
  const pull = usePull();
  const pending = useCached<{ id: string }[]>("/imports").data;
  const waitingReview = Array.isArray(pending) ? pending.length : 0;
  const [panel, setPanel] = useState<Panel | null>(null);
  const [filter, setFilter] = useState("all");
  const [filters, setFilters] = useState(false);
  const [search, setSearch] = useState("");
  const [edit, setEdit] = useState<Entry | null>(null);
  const [remove, setRemove] = useState<Movement | null>(null);
  const [reverse, setReverse] = useState<Movement | null>(null);
  const [results, setResults] = useState<MovementPage | null>(null);
  const [searchBusy, setSearchBusy] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const active = filter !== "all" || search.trim() !== "";
  const query = useMemo(() => {
    const params = new URLSearchParams();
    if (filter !== "all") params.set("kind", filter);
    if (search.trim()) params.set("text", search.trim());
    return params.toString();
  }, [filter, search]);

  useEffect(() => {
    if (capture) setPanel("import");
  }, [capture]);
  useEffect(() => {
    if (!active) {
      setResults(null);
      setSearchBusy(false);
      setSearchError(null);
      return;
    }
    let live = true;
    setSearchBusy(true);
    setSearchError(null);
    const debounce = setTimeout(() => {
      api<MovementPage>("/movements/page?" + query)
        .then((data) => {
          if (live) setResults(data);
        })
        .catch((cause) => {
          if (live) setSearchError((cause as Error).message);
        })
        .finally(() => {
          if (live) setSearchBusy(false);
        });
    }, 250);
    return () => {
      live = false;
      clearTimeout(debounce);
    };
    // `entries` changes after every saved movement, so the results follow it.
  }, [active, query, entries]);

  const moreResults = useCallback(async () => {
    if (!results?.next_cursor || searchBusy) return;
    const current = results;
    setSearchBusy(true);
    setSearchError(null);
    try {
      const page = await api<MovementPage>(
        `/movements/page?${query}&cursor=${encodeURIComponent(results.next_cursor)}`,
      );
      setResults((old) =>
        old === current
          ? {
              items: [...old.items, ...page.items],
              next_cursor: page.next_cursor,
            }
          : old,
      );
    } catch (cause) {
      setSearchError((cause as Error).message);
    } finally {
      setSearchBusy(false);
    }
  }, [query, results, searchBusy]);

  const names = useMemo(
    () => new Map(categories.map((c) => [c.id, c.label])),
    [categories],
  );
  const items = active ? (results?.items ?? []) : entries;
  const lines = useMemo(() => {
    const list: Line[] = [];
    let day = "";
    for (const item of items) {
      if (item.on_date !== day) {
        day = item.on_date;
        list.push({ key: "day-" + day + "-" + list.length, day });
      }
      list.push({ key: `${item.kind}-${item.id}`, item });
    }
    return list;
  }, [items]);
  const row = useCallback(
    ({ item: line }: { item: Line }) =>
      "day" in line ? (
        <Text
          accessibilityRole="header"
          style={[styles.muted, { fontWeight: "700", marginTop: 6 }]}
        >
          {dayTitle(line.day)}
        </Text>
      ) : (
        <MovementRow
          item={line.item}
          category={names.get(line.item.category) ?? line.item.category}
          onEdit={setEdit}
          onReverse={setReverse}
          onRemove={setRemove}
        />
      ),
    [names],
  );
  const toggle = (next: Panel) => setPanel(panel === next ? null : next);
  const canContinue = active ? !!results?.next_cursor : more;

  return (
    <View style={{ flex: 1 }}>
      <FlatList
        data={lines}
        renderItem={row}
        keyExtractor={(line) => line.key}
        initialNumToRender={12}
        maxToRenderPerBatch={12}
        windowSize={7}
        refreshControl={pull}
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={[pageStyle, { gap: 8 }]}
        ListHeaderComponent={
          <View style={{ gap: 16, marginBottom: 6 }}>
            <Text accessibilityRole="header" style={styles.title}>
              Seu dia a dia
            </Text>
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 10 }}>
              <Shortcut
                icon="file"
                label="Importar extrato ou nota"
                open={panel === "import"}
                badge={
                  waitingReview ? `${waitingReview} para revisar` : undefined
                }
                onPress={() => toggle("import")}
              />
              <Shortcut
                icon="bank"
                label="Bancos conectados"
                open={panel === "banks"}
                onPress={() => toggle("banks")}
              />
              <Shortcut
                icon="wallet"
                label="Contas e saldos"
                open={panel === "accounts"}
                onPress={() => toggle("accounts")}
              />
            </View>
            {panel ? (
              <Reveal key={panel}>
                <Suspense fallback={<Placeholder lines={1} />}>
                  {panel === "import" ? (
                    <StatementImport capture={capture} />
                  ) : panel === "banks" ? (
                    <BankConnections />
                  ) : (
                    <AccountManager />
                  )}
                </Suspense>
              </Reveal>
            ) : null}
            <Field
              label="Buscar no histórico"
              value={search}
              onChangeText={setSearch}
              placeholder="Categoria, descrição ou nome da loja"
              maxLength={120}
            />
            <Button
              label={
                filters
                  ? "Esconder filtros"
                  : filter === "all"
                    ? "Filtrar por tipo"
                    : "Filtro ativo · mudar"
              }
              icon="down"
              quiet
              onPress={() => setFilters(!filters)}
            />
            {filters ? (
              <Reveal>
                <Choices
                  items={[
                    { id: "all", label: "Todos" },
                    { id: "expense", label: "Despesas" },
                    { id: "income", label: "Receitas" },
                    { id: "contribution", label: "Aportes" },
                    { id: "withdrawal", label: "Resgates" },
                    { id: "transfer", label: "Transferências" },
                    { id: "refund", label: "Estornos" },
                  ]}
                  value={filter}
                  onChange={setFilter}
                />
              </Reveal>
            ) : null}
            <ErrorBox message={searchError} />
            {searchBusy && !results ? (
              <Text accessibilityRole="alert" style={styles.muted}>
                Buscando no histórico…
              </Text>
            ) : null}
          </View>
        }
        ListEmptyComponent={
          waiting ? (
            <Placeholder lines={4} />
          ) : searchBusy || searchError ? (
            <View />
          ) : active ? (
            <Empty
              title="Nada encontrado"
              detail="Tente outra palavra ou outro tipo de lançamento."
            />
          ) : (
            <Empty
              title="Seu diário começa aqui"
              detail="Toque em Registrar para anotar um gasto, ou importe o extrato do seu banco."
            />
          )
        }
        ListFooterComponent={
          canContinue ? (
            <Button
              label="Carregar mais"
              busy={active ? searchBusy : paging}
              secondary
              onPress={() => void (active ? moreResults() : loadMore())}
            />
          ) : undefined
        }
      />
      {edit ? <EntryForm entry={edit} onClose={() => setEdit(null)} /> : null}
      {reverse ? (
        <Reversal item={reverse} onClose={() => setReverse(null)} />
      ) : null}
      {remove ? (
        <Confirm
          message={
            remove.kind === "contribution"
              ? "Remover o aporte devolve o valor ao saldo disponível e reduz a reserva do objetivo."
              : "Esta ação remove o lançamento e altera os próximos cálculos do relatório."
          }
          onClose={() => setRemove(null)}
          onConfirm={async () => {
            await api(
              `/${remove.kind === "contribution" ? "contributions" : "entries"}/${remove.id}`,
              "DELETE",
            );
            toast("Lançamento excluído");
            refreshAll();
          }}
        />
      ) : null}
    </View>
  );
});
