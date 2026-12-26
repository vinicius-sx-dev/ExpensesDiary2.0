import React, { useEffect, useState } from "react";
import { Text } from "react-native";
import { api } from "../../lib/api";
import { Account } from "../../lib/types";
import { Choices, styles } from "../ui";
import { Row } from "./model";

type TransferMatch = {
  id: number;
  on_date: string;
  source_id: number | null;
  destination_id: number | null;
};
export function ExistingTransfers({
  row,
  accountId,
  accounts,
  link,
  onChange,
}: {
  row: Row;
  accountId: string;
  accounts: Account[];
  link?: string;
  onChange: (token: string) => void;
}) {
  const [matches, setMatches] = useState<TransferMatch[]>([]);
  const [error, setError] = useState(false);
  useEffect(() => {
    let live = true;
    const params = new URLSearchParams({
      kind: row.kind,
      on_date: row.on_date,
      amount_cents: String(row.amount_cents),
    });
    if (accountId) params.set("account_id", accountId);
    setMatches([]);
    setError(false);
    api<TransferMatch[]>("/accounts/transfers/matches?" + params.toString())
      .then((rows) => {
        if (live) setMatches(rows);
      })
      .catch(() => {
        if (live) setError(true);
      });
    return () => {
      live = false;
    };
  }, [row.kind, row.on_date, row.amount_cents, accountId]);
  if (error)
    return (
      <Text style={styles.muted}>
        A consulta de transferências falhou. Você pode atualizar a prévia.
      </Text>
    );
  if (!matches.length) return null;
  const name = (id: number | null) =>
    accounts.find((account) => account.id === id)?.label ??
    (id === null ? "Carteira padrão" : "Conta arquivada");
  return (
    <>
      <Text style={styles.body}>
        Se este comprovante for da mesma transferência, escolha o movimento
        existente.
      </Text>
      <Choices
        value={link ?? ""}
        onChange={onChange}
        items={matches.map((match) => ({
          id: `transfer:${match.id}`,
          label: `${match.on_date} · ${name(match.source_id)} para ${name(match.destination_id)}`,
        }))}
      />
    </>
  );
}
