import * as Crypto from "expo-crypto";
import { AccountManager } from "../components/AccountManager";
import { BankConnections } from "../components/BankConnections";
import { StatementImport } from "../components/StatementImport";
import React, { useEffect, useState } from "react";
import { Text, View } from "react-native";
import {
  Button,
  Card,
  Choices,
  Confirm,
  Empty,
  ErrorBox,
  Field,
  styles,
  colors,
} from "../components/ui";
import { EntryForm } from "../components/FinanceForms";
import { useFinance } from "../stores/finance";
import { Entry, Movement, MovementPage, money, localDate } from "../lib/types";
import { api } from "../lib/api";
export function Ledger({ capture = 0 }: { capture?: number }) {
  const { entries, categories, more, loading, loadMore } = useFinance();
  const [reversal, setReversal] = useState<{
    item: Movement;
    id: string;
  } | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [reason, setReason] = useState("");
  const [filter, setFilter] = useState("all"),
    [search, setSearch] = useState(""),
    [edit, setEdit] = useState<Entry | null>(null),
    [remove, setRemove] = useState<Movement | null>(null);
  const [results, setResults] = useState<MovementPage | null>(null);
  const [searchBusy, setSearchBusy] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const activeSearch = filter !== "all" || search.trim() !== "";
  const query = new URLSearchParams();
  if (filter !== "all") query.set("kind", filter);
  if (search.trim()) query.set("text", search.trim());
  const queryString = query.toString();

  useEffect(() => {
    if (!activeSearch) {
      setResults(null);
      setSearchBusy(false);
      setSearchError(null);
      return;
    }
    let live = true;
    setResults(null);
    setSearchBusy(true);
    setSearchError(null);
    const debounce = setTimeout(() => {
      api<MovementPage>("/movements/page?" + queryString)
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
  }, [activeSearch, queryString, refresh]);

  async function moreResults() {
    if (!results?.next_cursor || searchBusy) return;
    const current = results;
    setSearchBusy(true);
    setSearchError(null);
    try {
      const page = await api<MovementPage>(
        `/movements/page?${queryString}&cursor=${encodeURIComponent(results.next_cursor)}`,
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
  }

  const filtered = activeSearch ? (results?.items ?? []) : entries;
  return (
    <View style={styles.stack}>
      <Text style={styles.title}>Seu dia a dia</Text>
      <BankConnections />
      <StatementImport capture={capture} />
      <AccountManager />
      <Text style={styles.muted}>
        Lançamentos do mais recente ao mais antigo.
      </Text>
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
      <Field
        label="Buscar no histórico"
        value={search}
        onChangeText={setSearch}
        placeholder="Categoria, descrição ou nome exato da loja"
        maxLength={120}
      />
      <ErrorBox message={searchError} />
      {searchBusy && !results ? (
        <Text accessibilityRole="alert" style={styles.muted}>
          Buscando no histórico…
        </Text>
      ) : null}
      {filtered.length
        ? filtered.map((e) => (
            <Card key={`${e.kind}-${e.id}`}>
              <View style={styles.row}>
                <View style={{ flex: 1, gap: 4 }}>
                  <Text style={styles.h2}>
                    {e.kind === "transfer_reversal"
                      ? "Reversão de transferência"
                      : e.kind === "refund_reversal"
                        ? "Reversão de estorno"
                        : e.kind === "transfer"
                          ? "Transferência entre contas"
                          : e.kind === "refund"
                            ? "Estorno de compra"
                            : e.kind === "withdrawal"
                              ? "Resgate de objetivo"
                              : e.kind === "contribution"
                                ? "Aporte para objetivo"
                                : categories.find((c) => c.id === e.category)
                                    ?.label || e.category}
                  </Text>
                  <Text style={styles.muted}>
                    {e.on_date.split("-").reverse().join("/")} ·{" "}
                    {e.description || "Sem descrição"}
                  </Text>
                </View>
                <Text
                  style={{
                    fontSize: 17,
                    fontWeight: "700",
                    color:
                      e.kind === "income" ||
                      e.kind === "refund" ||
                      e.kind === "withdrawal"
                        ? colors.green
                        : colors.ink,
                  }}
                >
                  {e.kind === "income" ||
                  e.kind === "refund" ||
                  e.kind === "withdrawal"
                    ? "+"
                    : e.kind === "transfer" || e.kind === "transfer_reversal"
                      ? ""
                      : "−"}{" "}
                  {money(e.amount_cents)}
                </Text>
              </View>
              <View style={styles.row}>
                {e.kind === "income" || e.kind === "expense" ? (
                  <Button label="Editar" secondary onPress={() => setEdit(e)} />
                ) : null}
                {(e.kind === "transfer" || e.kind === "refund") && (
                  <Button
                    label="Reverter"
                    secondary
                    onPress={() => {
                      setReason("");
                      setConfirming(false);
                      setReversal({ item: e, id: Crypto.randomUUID() });
                    }}
                  />
                )}
                {["expense", "income", "contribution"].includes(e.kind) && (
                  <Button
                    label="Excluir"
                    secondary
                    onPress={() => setRemove(e)}
                  />
                )}
              </View>
            </Card>
          ))
        : !searchBusy &&
          !searchError && (
            <Empty
              title="Nenhum lançamento aqui"
              detail="Registre uma receita ou despesa, ou ajuste sua busca."
            />
          )}
      {(activeSearch ? results?.next_cursor : more) ? (
        <Button
          label="Carregar mais"
          busy={activeSearch ? searchBusy : loading}
          secondary
          onPress={activeSearch ? moreResults : loadMore}
        />
      ) : null}
      {edit ? (
        <EntryForm
          entry={edit}
          onClose={() => {
            setEdit(null);
            setRefresh(refresh + 1);
          }}
        />
      ) : null}
      {reversal && (
        <Card>
          <Field
            label="Motivo da reversão"
            maxLength={240}
            value={reason}
            onChangeText={setReason}
          />
          <Button
            label="Cancelar reversão"
            secondary
            onPress={() => setReversal(null)}
          />
          <Button
            label="Revisar reversão"
            disabled={!reason.trim()}
            onPress={() => setConfirming(true)}
          />
          {confirming && (
            <Confirm
              title="Confirmar reversão?"
              action="Reverter"
              message={`Reverter integralmente ${money(reversal.item.amount_cents)} em ${localDate()}? O original será preservado.`}
              onClose={() => setReversal(null)}
              onConfirm={async () => {
                await api(
                  `/reversals/${reversal.item.kind}/${reversal.item.id}`,
                  "POST",
                  {
                    reason: reason.trim(),
                    on_date: localDate(),
                    request_id: reversal.id,
                  },
                );
                setReversal(null);
                await useFinance.getState().load();
                setRefresh(refresh + 1);
              }}
            />
          )}
        </Card>
      )}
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
            await useFinance.getState().load();
            setRefresh(refresh + 1);
          }}
        />
      ) : null}
    </View>
  );
}
