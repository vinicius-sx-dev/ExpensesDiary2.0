import React, { useState } from "react";
import { Text, View } from "react-native";
import { Entry, Movement, money } from "../lib/types";
import { Icon, IconName } from "./Icon";
import { Tap } from "./Tap";
import { Button, Reveal, colors, display, styles } from "./ui";

const kinds: Partial<
  Record<Movement["kind"], { label: string; icon: IconName }>
> = {
  transfer_reversal: { label: "Reversão de transferência", icon: "undo" },
  refund_reversal: { label: "Reversão de estorno", icon: "undo" },
  transfer: { label: "Transferência entre contas", icon: "transfer" },
  refund: { label: "Estorno de compra", icon: "undo" },
  withdrawal: { label: "Resgate de objetivo", icon: "saving" },
  contribution: { label: "Aporte para objetivo", icon: "saving" },
};
const incoming = new Set(["income", "refund", "withdrawal"]);
const neutral = new Set(["transfer", "transfer_reversal"]);

/** One line per movement. Touching it opens what can be done with it. */
export const MovementRow = React.memo(function MovementRow({
  item,
  category,
  onEdit,
  onReverse,
  onRemove,
}: {
  item: Movement;
  category: string;
  onEdit: (item: Entry) => void;
  onReverse: (item: Movement) => void;
  onRemove: (item: Movement) => void;
}) {
  const [open, setOpen] = useState(false);
  const known = kinds[item.kind];
  const label = known?.label ?? category;
  const plus = incoming.has(item.kind);
  const icon = known?.icon ?? (plus ? "income" : "expense");
  const editable = item.kind === "income" || item.kind === "expense";
  const reversible = item.kind === "transfer" || item.kind === "refund";
  const removable = editable || item.kind === "contribution";
  const detail = item.context?.merchant || item.description;
  const value = `${plus ? "+" : neutral.has(item.kind) ? "" : "−"} ${money(item.amount_cents)}`;
  return (
    <View
      style={{
        backgroundColor: colors.surface,
        borderWidth: 1,
        borderColor: open ? colors.green : colors.line,
        borderRadius: 14,
      }}
    >
      <Tap
        accessibilityRole="button"
        accessibilityLabel={`${label}${detail ? `, ${detail}` : ""}, ${value.trim()}`}
        accessibilityHint="Mostra as opções deste lançamento"
        accessibilityState={{ expanded: open }}
        aria-expanded={open}
        disabled={!editable && !reversible && !removable}
        onPress={() => setOpen(!open)}
        sink={0.985}
        style={{
          flexDirection: "row",
          alignItems: "center",
          gap: 12,
          padding: 12,
          minHeight: 64,
        }}
      >
        <View
          style={{
            width: 38,
            height: 38,
            borderRadius: 19,
            alignItems: "center",
            justifyContent: "center",
            backgroundColor: plus
              ? colors.lime
              : neutral.has(item.kind)
                ? colors.soft
                : colors.peach,
          }}
        >
          <Icon name={icon} size={19} />
        </View>
        <View style={{ flex: 1 }}>
          <Text numberOfLines={1} style={[styles.body, { fontWeight: "700" }]}>
            {label}
          </Text>
          {detail ? (
            <Text numberOfLines={1} style={styles.muted}>
              {detail}
            </Text>
          ) : null}
        </View>
        <Text
          style={{
            fontFamily: display,
            fontSize: 17,
            color: plus ? colors.green : colors.ink,
          }}
        >
          {value}
        </Text>
      </Tap>
      {open ? (
        <Reveal>
          <View
            style={{
              flexDirection: "row",
              flexWrap: "wrap",
              gap: 10,
              paddingHorizontal: 12,
              paddingBottom: 12,
            }}
          >
            {editable ? (
              <Button
                label="Editar"
                secondary
                onPress={() => onEdit(item as Entry)}
              />
            ) : null}
            {reversible ? (
              <Button
                label="Reverter"
                secondary
                onPress={() => onReverse(item)}
              />
            ) : null}
            {removable ? (
              <Button label="Excluir" quiet onPress={() => onRemove(item)} />
            ) : null}
          </View>
        </Reveal>
      ) : null}
    </View>
  );
});
