import React, { useEffect, useState } from "react";
import { useMinor } from "../lib/family";
import { Pressable, Switch, Text, View } from "react-native";
import {
  changePreferences,
  EMPLOYMENT,
  HOBBIES,
  loadPreferences,
  Preferences,
  RESTRICTIONS,
  STATES,
} from "../lib/preferences";
import { cents, inputMoney } from "../lib/types";
import { Button, Card, Choices, colors, ErrorBox, Field, styles } from "./ui";

function Many({
  label,
  items,
  values,
  onChange,
}: {
  label: string;
  items: readonly (readonly [string, string])[];
  values: string[];
  onChange: (values: string[]) => void;
}) {
  return (
    <View style={{ gap: 8 }}>
      <Text style={[styles.body, { fontWeight: "600" }]}>{label}</Text>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
        {items.map(([id, name]) => {
          const checked = values.includes(id);
          return (
            <Pressable
              key={id}
              accessibilityRole="checkbox"
              accessibilityLabel={name}
              accessibilityState={{ checked }}
              aria-checked={checked}

              onPress={() =>
                onChange(
                  checked ? values.filter((v) => v !== id) : [...values, id],
                )
              }
              style={{
                minHeight: 44,
                justifyContent: "center",
                paddingHorizontal: 14,
                borderRadius: 14,
                borderWidth: 1,
                borderColor: checked ? colors.green : colors.outline,
                backgroundColor: checked ? colors.lime : colors.white,
              }}
            >
              <Text style={styles.body}>
                {checked ? "✓ " : ""}
                {name}
              </Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

export function ProfilePreferences({ onSaved }: { onSaved?: () => void }) {
  const minor = useMinor();
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState<Preferences | null>(null);
  const [income, setIncome] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (!open) return;
    let live = true;
    loadPreferences()
      .then((loaded) => {
        if (!live) return;
        setValue(loaded);
        setIncome(
          loaded.monthly_income_cents
            ? inputMoney(loaded.monthly_income_cents)
            : "",
        );
      })
      .catch((cause) => {
        if (live) setError((cause as Error).message);
      });
    return () => {
      live = false;
    };
  }, [open]);

  if (!open)
    return (
      <Button
        label="Personalizar minhas dicas"
        secondary
        onPress={() => {
          setMessage("");
          setOpen(true);
        }}
      />
    );
  return (
    <Card>
      <Text accessibilityRole="header" style={styles.h2}>
        Sobre você
      </Text>
      <Text style={styles.muted}>
        Tudo é opcional, fica criptografado e serve só para melhorar as dicas.
      </Text>
      <ErrorBox message={error} />
      {value ? (
        <>
          <Text style={[styles.body, { fontWeight: "600" }]}>
            Estado, para estimar preços
          </Text>
          <Choices
            items={STATES.map((uf) => ({ id: uf, label: uf }))}
            value={value.uf ?? ""}
            onChange={(uf) => setValue({ ...value, uf })}
          />
          <Many
            label="O que você gosta de fazer?"
            items={HOBBIES}
            values={value.hobbies ?? []}
            onChange={(hobbies) =>
              setValue({ ...value, hobbies: hobbies as Preferences["hobbies"] })
            }
          />
          <Many
            label="Restrições alimentares"
            items={RESTRICTIONS}
            values={value.restrictions ?? []}
            onChange={(restrictions) =>
              setValue({
                ...value,
                restrictions: restrictions as Preferences["restrictions"],
              })
            }
          />
          <Field
            label="Renda mensal (R$)"
            value={income}
            onChangeText={setIncome}
            keyboardType="decimal-pad"
            placeholder="0,00"
          />
          <Text style={[styles.body, { fontWeight: "600" }]}>
            Vínculo de trabalho
          </Text>
          <Choices
            items={EMPLOYMENT.map(([id, label]) => ({ id, label }))}
            value={value.employment ?? ""}
            onChange={(employment) =>
              setValue({
                ...value,
                employment: employment as Preferences["employment"],
              })
            }
          />
          <View style={styles.row}>
            <Text style={[styles.body, { flex: 1 }]}>
              Esconder valores nas notificações
            </Text>
            <Switch
              accessibilityLabel="Esconder valores nas notificações"
              value={value.discreet_notifications ?? false}
              onValueChange={(discreet_notifications) =>
                setValue({ ...value, discreet_notifications })
              }
            />
          </View>
          {minor ? null : (
            <View style={styles.row}>
              <Text style={[styles.body, { flex: 1 }]}>
                Permitir que a IA confira extratos, sem nomes de pessoas em
                transferências nem documentos
              </Text>
              <Switch
                accessibilityLabel="Permitir conferência de extratos por IA"
                value={value.ai_statement_consent ?? false}
                onValueChange={(ai_statement_consent) =>
                  setValue({ ...value, ai_statement_consent })
                }
              />
            </View>
          )}
          <Button
            label="Salvar"
            busy={busy}
            onPress={async () => {
              setBusy(true);
              setError(null);
              try {
                await changePreferences({
                  uf: value.uf,
                  hobbies: value.hobbies,
                  restrictions: value.restrictions,
                  employment: value.employment,
                  monthly_income_cents: income.trim() ? cents(income) : null,
                  discreet_notifications: value.discreet_notifications,
                  ai_statement_consent: value.ai_statement_consent,
                });
                setMessage("Preferências salvas.");
                setOpen(false);
                onSaved?.();
              } catch (cause) {
                setError((cause as Error).message);
              } finally {
                setBusy(false);
              }
            }}
          />
        </>
      ) : null}
      <Button label="Fechar" secondary onPress={() => setOpen(false)} />
      {message ? (
        <Text accessibilityRole="alert" style={styles.body}>
          {message}
        </Text>
      ) : null}
    </Card>
  );
}
