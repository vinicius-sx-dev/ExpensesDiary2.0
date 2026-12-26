import { localDate } from "./types";

const months = [
  "janeiro",
  "fevereiro",
  "março",
  "abril",
  "maio",
  "junho",
  "julho",
  "agosto",
  "setembro",
  "outubro",
  "novembro",
  "dezembro",
];

/** "Hoje", "Ontem" or "12 de dezembro", with the year only when it is another one. */
export function dayTitle(date: string, today = localDate()) {
  const [year, month, day] = date.split("-").map(Number);
  const [y, m, d] = today.split("-").map(Number);
  const distance = Math.round(
    (Date.UTC(y!, m! - 1, d!) - Date.UTC(year!, month! - 1, day!)) / 86_400_000,
  );
  if (distance === 0) return "Hoje";
  if (distance === 1) return "Ontem";
  return `${day} de ${months[month! - 1]}${year === y ? "" : ` de ${year}`}`;
}

/** "dezembro de 2026" from AAAA-MM. */
export function monthTitle(value: string) {
  const [year, month] = value.split("-").map(Number);
  return `${months[(month ?? 1) - 1]} de ${year}`;
}
export const shortDate = (date: string) => date.split("-").reverse().join("/");
export const percentText = (part: number, whole: number) =>
  ((part / whole) * 100).toFixed(1).replace(".", ",") + "%";
