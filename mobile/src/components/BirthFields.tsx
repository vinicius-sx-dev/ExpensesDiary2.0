import React from "react";
import { Text, View } from "react-native";
import { ageOn, isoDate } from "../lib/types";
import { DateField, Field, styles } from "./ui";

export type Birth = { date: string; guardian: string };

/** Full years of a typed date, or null while it is not complete. */
export function typedAge(date: string) {
  try {
    return ageOn(isoDate(date.trim()));
  } catch {
    return null;
  }
}
/** The guardian is only part of the answer when the date asks for one. */
export function birthAnswer({ date, guardian }: Birth) {
  const birth_date = isoDate(date.trim());
  const minor = ageOn(birth_date) < 18;
  if (minor && ageOn(birth_date) >= 12 && !guardian.trim())
    throw new Error("Informe o e-mail do seu responsável.");
  return {
    birth_date,
    ...(minor && guardian.trim() ? { guardian_email: guardian.trim() } : {}),
  };
}

export function BirthFields({
  value,
  onChange,
}: {
  value: Birth;
  onChange: (value: Birth) => void;
}) {
  const age = typedAge(value.date);
  return (
    <View style={{ gap: 14 }}>
      <DateField
        label="Data de nascimento"
        value={value.date}
        onChange={(date) => onChange({ ...value, date })}
      />
      {age !== null && age >= 0 && age < 12 ? (
        <Text accessibilityLiveRegion="polite" style={styles.body}>
          A Caderneta ainda não aceita contas de menores de 12 anos.
        </Text>
      ) : age !== null && age >= 12 && age < 18 ? (
        <>
          <Text accessibilityLiveRegion="polite" style={styles.body}>
            Antes dos 18 anos, sua mãe, seu pai ou outro responsável legal
            precisa autorizar. Vamos avisar essa pessoa por e-mail.
          </Text>
          <Field
            label="E-mail do seu responsável"
            value={value.guardian}
            onChangeText={(guardian) => onChange({ ...value, guardian })}
            autoCapitalize="none"
            keyboardType="email-address"
            maxLength={320}
          />
        </>
      ) : null}
    </View>
  );
}
