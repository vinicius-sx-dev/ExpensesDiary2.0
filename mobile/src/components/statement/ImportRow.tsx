import React from "react";
import { Switch, Text, View } from "react-native";
import { Account, Category, Movement, money } from "../../lib/types";
import { CategoryPicker } from "../FinanceForms";
import { Tap } from "../Tap";
import { Button, Choices, DateField, Field, colors, styles } from "../ui";
import { ExistingTransfers } from "./ExistingTransfers";
import { Classification, OCRInput, Row, suggested } from "./model";

export type RowActions = {
  toggle: (index: number) => void;
  correct: (index: number, change: OCRInput) => void;
  link: (index: number, value: string) => void;
  spread: (value: string) => void;
  separate: (index: number, value: boolean) => void;
  classify: (row: Row, change: Partial<Classification>) => void;
  sameMerchant: (row: Row) => void;
  edit: (index: number | null) => void;
};

/** Memoized: touching one movement must not redraw the other 24 of the page. */
export const ImportRow = React.memo(function ImportRow({
  row: r,
  checked,
  busy,
  classification,
  editing,
  ocr,
  link,
  separate,
  canSpread,
  accountId,
  accounts,
  categories,
  movements,
  actions,
}: {
  row: Row;
  checked: boolean;
  busy: boolean;
  classification: Classification | undefined;
  editing: boolean;
  ocr: OCRInput | undefined;
  link: string | undefined;
  separate: boolean;
  canSpread: boolean;
  accountId: string;
  accounts: Account[];
  categories: Category[];
  movements: Movement[];
  actions: RowActions;
}) {
  const current = classification ?? suggested(r);
  return (
    <View style={{ gap: 8 }}>
      <Tap
        disabled={busy || !!r.verified_duplicate}
        accessibilityRole="checkbox"
        aria-checked={checked}
        aria-disabled={busy}
        accessibilityState={{
          checked: checked,
          disabled: busy,
        }}
        aria-busy={busy}
        onPress={() => actions.toggle(r.index)}
        sink={0.985}
        style={{
          padding: 12,
          borderWidth: 1,
          borderRadius: 8,
          borderColor: checked ? colors.green : colors.line,
        }}
      >
        <Text style={styles.body}>
          {r.on_date.split("-").reverse().join("/")} ·{" "}
          {r.kind === "income" ? "Entrada" : "Saída"} · {money(r.amount_cents)}
        </Text>
        {!!r.context?.merchant && (
          <Text style={styles.muted}>{r.context.merchant}</Text>
        )}
        {r.review_reason === "internal_transfer" && (
          <Text style={{ color: colors.danger }}>
            Transferência interna. Selecione a outra conta para conciliar.
          </Text>
        )}
        {r.review_reason === "card_payment" && (
          <Text style={styles.body}>
            Pagamento de fatura. Vincule a conta do cartão onde as compras foram
            registradas.
          </Text>
        )}
        {r.review_reason === "refund" && (
          <Text style={styles.body}>
            Estorno. Vincule a compra que recebeu o crédito.
          </Text>
        )}
        {r.verified_duplicate && (
          <Text style={styles.muted}>
            Já importada · mesmo identificador nesta conta.
          </Text>
        )}
        {r.possible_duplicate && !r.verified_duplicate && (
          <Text style={{ color: colors.danger }}>
            Possível duplicata: confira antes de selecionar.
          </Text>
        )}
      </Tap>
      {r.ocr_evidence && checked ? (
        <View style={{ gap: 8 }}>
          <Text style={styles.muted}>
            Página {r.ocr_evidence.page} · leitura: {r.ocr_evidence.text}
          </Text>
          <DateField
            label="Data no original"
            value={ocr?.date ?? ""}
            onChange={(date) => actions.correct(r.index, { date })}
          />
          <Field
            label="Valor no original (R$)"
            value={ocr?.value ?? ""}
            keyboardType="decimal-pad"
            onChangeText={(value) => actions.correct(r.index, { value })}
          />
          <Choices
            items={[
              { id: "income", label: "Receita" },
              { id: "expense", label: "Despesa" },
            ]}
            value={ocr?.kind ?? ""}
            onChange={(kind) => actions.correct(r.index, { kind })}
          />
        </View>
      ) : null}
      {r.review_reason && checked && (
        <Choices
          value={link ?? "unset"}
          items={
            r.review_reason !== "refund"
              ? [
                  { id: "regular", label: "Não é entre minhas contas" },
                  ...accounts
                    .filter((a) => String(a.id ?? "") !== accountId)
                    .map((a) => ({
                      id: String(a.id ?? ""),
                      label: a.label,
                    })),
                ]
              : movements
                  .filter(
                    (e) =>
                      e.kind === "expense" &&
                      e.on_date <= r.on_date &&
                      String(e.account_id ?? "") === accountId,
                  )
                  .map((e) => ({
                    id: String(e.id),
                    label:
                      e.on_date +
                      " · " +
                      (e.description || e.category) +
                      " · " +
                      money(e.amount_cents),
                  }))
          }
          onChange={(v) => actions.link(r.index, v)}
        />
      )}
      {r.review_reason === "internal_transfer" &&
      link !== undefined &&
      !link.startsWith("transfer:") &&
      canSpread ? (
        <Button
          label="Usar esta resposta nas transferências restantes"
          secondary
          disabled={busy}
          onPress={() => actions.spread(link)}
        />
      ) : null}
      {(r.review_reason === "internal_transfer" ||
        r.review_reason === "card_payment") &&
      checked ? (
        <>
          <ExistingTransfers
            row={r}
            accountId={accountId}
            accounts={accounts}
            {...(link === undefined ? {} : { link })}
            onChange={(value) => actions.link(r.index, value)}
          />
          {link !== undefined &&
          link !== "regular" &&
          !link?.startsWith("transfer:") ? (
            <View style={styles.row}>
              <Text style={[styles.body, { flex: 1 }]}>
                Confirmo que é outro movimento se houver uma transferência
                parecida.
              </Text>
              <Switch
                accessibilityLabel="Confirmar que é outra transferência"
                value={separate}
                onValueChange={(value) => actions.separate(r.index, value)}
                disabled={busy}
              />
            </View>
          ) : null}
        </>
      ) : null}
      <Text style={styles.body}>
        Categoria:{" "}
        {categories.find((c) => c.id === current.category)?.label ||
          current.category}
        {classification
          ? " · Revisada"
          : r.classification_source === "conflict"
            ? " · Histórico com categorias conflitantes"
            : r.classification_source === "history"
              ? " · Sugerida pelo seu histórico"
              : " · A revisar"}
      </Text>
      <Button
        label={editing ? "Fechar categoria" : "Revisar categoria"}
        secondary
        disabled={busy}
        onPress={() => actions.edit(editing ? null : r.index)}
      />
      {editing && (
        <View
          style={{ gap: 10, opacity: busy ? 0.6 : 1 }}
          pointerEvents={busy ? "none" : "auto"}
        >
          <CategoryPicker
            value={current.category}
            kind={r.kind}
            onChange={(category) => actions.classify(r, { category })}
          />
          {r.kind === "expense" && (
            <>
              <Text style={styles.body}>Essencial para mim</Text>
              <Choices
                value={
                  current.essential
                    ? "yes"
                    : current.essential_reviewed
                      ? "no"
                      : ""
                }
                onChange={(v) =>
                  actions.classify(r, {
                    essential: v === "yes",
                    essential_reviewed: !!v,
                  })
                }
                items={[
                  { id: "", label: "A definir" },
                  { id: "yes", label: "Sim" },
                  { id: "no", label: "Não" },
                ]}
              />
              <Choices
                items={[
                  { id: "", label: "Sem contexto" },
                  { id: "fast_food", label: "Lanches / fast-food" },
                  { id: "subscriptions", label: "Assinaturas" },
                  { id: "impulse", label: "Compra por impulso" },
                  { id: "beauty", label: "Estética" },
                  { id: "tattoo", label: "Tatuagem" },
                  { id: "travel", label: "Viagem" },
                ]}
                value={current.niche || ""}
                onChange={(niche) =>
                  actions.classify(r, { niche: niche || null })
                }
              />
              <Text style={styles.body}>Gasto não planejado por mim</Text>
              <Switch
                accessibilityLabel="Despesa importada não planejada"
                value={current.unplanned}
                onValueChange={(unplanned) =>
                  actions.classify(r, { unplanned })
                }
                disabled={busy}
              />
            </>
          )}
          {r.context?.merchant && !r.review_reason && !r.possible_duplicate && (
            <Button
              label="Aplicar categoria aos itens não revisados deste estabelecimento"
              secondary
              onPress={() => actions.sameMerchant(r)}
            />
          )}
          <Button
            label="Confirmar categoria deste item"
            disabled={busy}
            onPress={() => {
              actions.classify(r, {});
              actions.edit(null);
            }}
          />
        </View>
      )}
    </View>
  );
});
