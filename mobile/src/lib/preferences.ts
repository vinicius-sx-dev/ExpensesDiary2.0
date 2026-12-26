import { api } from "./api";
import type { components } from "./generated/api";

export type Preferences = components["schemas"]["Preferences"];

export const loadPreferences = () => api<Preferences>("/advisor/preferences");

/** Reads first so another screen's change is never overwritten with old values. */
export async function changePreferences(change: Partial<Preferences>) {
  const current = await loadPreferences();
  return api<Preferences>("/advisor/preferences", "PUT", {
    ...current,
    ...change,
  });
}

export const STATES = [
  "AC",
  "AL",
  "AM",
  "AP",
  "BA",
  "CE",
  "DF",
  "ES",
  "GO",
  "MA",
  "MG",
  "MS",
  "MT",
  "PA",
  "PB",
  "PE",
  "PI",
  "PR",
  "RJ",
  "RN",
  "RO",
  "RR",
  "RS",
  "SC",
  "SE",
  "SP",
  "TO",
];
export const HOBBIES = [
  ["jogos", "Jogos"],
  ["leitura", "Leitura"],
  ["musica", "Música"],
  ["cinema", "Cinema"],
  ["esportes", "Esportes"],
  ["natureza", "Natureza"],
  ["culinaria", "Cozinhar"],
  ["arte", "Arte"],
  ["amigos", "Estar com amigos"],
  ["familia", "Estar com a família"],
] as const;
export const RESTRICTIONS = [
  ["gluten", "Sem glúten"],
  ["lactose", "Sem leite"],
  ["ovo", "Sem ovo"],
  ["amendoim", "Sem amendoim"],
  ["peixe", "Sem peixe"],
  ["vegetariano", "Vegetariano"],
  ["vegano", "Vegano"],
] as const;
export const EMPLOYMENT = [
  ["clt", "Carteira assinada"],
  ["servidor", "Servidor público"],
  ["inss", "Aposentado ou pensionista"],
  ["autonomo", "Autônomo"],
  ["outro", "Outro"],
] as const;
