import React, { useState } from "react";
import { Text, View } from "react-native";
import { Icon } from "../Icon";
import { Tap } from "../Tap";
import { Button, Field, Reveal, colors, styles } from "../ui";

/** Same identifiers as `REGISTRY` in app/statement_parsers. The first eight are the most used. */
export const INSTITUTIONS = [
  ["GENERIC", "Detectar automaticamente"],
  ["PICPAY", "PicPay"],
  ["NUBANK", "Nubank"],
  ["BANCO_DO_BRASIL", "Banco do Brasil"],
  ["ITAU", "Itaú"],
  ["BRADESCO", "Bradesco"],
  ["SANTANDER", "Santander"],
  ["CAIXA", "Caixa Econômica Federal"],
  ["BTG", "BTG Pactual"],
  ["INTER", "Inter"],
  ["MERCADO_PAGO", "Mercado Pago"],
  ["C6", "C6 Bank"],
  ["PAGBANK", "PagBank"],
  ["NEON", "Neon"],
  ["NEXT", "Next"],
  ["WILL", "Will Bank"],
  ["PAN", "Banco PAN"],
  ["ORIGINAL", "Banco Original"],
  ["SAFRA", "Safra"],
  ["BMG", "BMG"],
  ["SICOOB", "Sicoob"],
  ["SICREDI", "Sicredi"],
  ["BANRISUL", "Banrisul"],
  ["BRB", "BRB"],
  ["BANCO_DO_NORDESTE", "Banco do Nordeste"],
  ["STONE", "Stone"],
  ["INFINITEPAY", "InfinitePay"],
  ["CORA", "Cora"],
] as const;
const plain = (text: string) =>
  text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();

export const BankPicker = React.memo(function BankPicker({
  value,
  disabled,
  onChange,
}: {
  value: string;
  disabled: boolean;
  onChange: (id: string) => void;
}) {
  const [all, setAll] = useState(false);
  const [search, setSearch] = useState("");
  const wanted = plain(search.trim());
  const shown = INSTITUTIONS.filter(([id, label], place) =>
    all ? plain(label).includes(wanted) : place < 9 || id === value,
  );
  return (
    <View style={{ gap: 12 }}>
      <Text accessibilityRole="header" style={styles.h2}>
        De qual banco é o arquivo?
      </Text>
      <Text style={styles.muted}>
        Na dúvida, deixe em “Detectar automaticamente”. Funciona com qualquer
        banco, foto ou recibo.
      </Text>
      {all ? (
        <Reveal>
          <Field
            label="Buscar banco"
            value={search}
            onChangeText={setSearch}
            placeholder="Inter, Sicoob, PagBank…"
            autoCorrect={false}
          />
        </Reveal>
      ) : null}
      <View
        accessibilityRole="radiogroup"
        accessibilityLabel="Banco do extrato"
        style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}
      >
        {shown.map(([id, label]) => {
          const checked = value === id;
          return (
            <Tap
              key={id}
              accessibilityRole="radio"
              accessibilityLabel={label}
              accessibilityState={{ checked, disabled }}
              aria-checked={checked}
              aria-disabled={disabled}
              disabled={disabled}
              onPress={() => onChange(id)}
              style={{
                minHeight: 46,
                flexDirection: "row",
                alignItems: "center",
                gap: 7,
                paddingHorizontal: 14,
                borderRadius: 12,
                borderWidth: 1.5,
                borderColor: checked ? colors.green : colors.line,
                backgroundColor: checked ? colors.lime : colors.white,
              }}
            >
              {checked ? (
                <Icon name="check" size={17} color={colors.greenDark} />
              ) : null}
              <Text
                style={{
                  fontSize: 15,
                  color: colors.ink,
                  fontWeight: checked ? "700" : "500",
                }}
              >
                {label}
              </Text>
            </Tap>
          );
        })}
      </View>
      {!shown.length ? (
        <Text style={styles.body}>
          Esse banco ainda não tem modelo próprio. Use “Detectar
          automaticamente”.
        </Text>
      ) : null}
      <Button
        label={
          all
            ? "Mostrar só os principais"
            : `Ver todos os ${INSTITUTIONS.length - 1} bancos`
        }
        quiet
        disabled={disabled}
        onPress={() => {
          setAll(!all);
          setSearch("");
        }}
      />
    </View>
  );
});
