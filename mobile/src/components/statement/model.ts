import type { StatementQuestion } from "../StatementQuestions";

export type Row = {
  ocr_evidence?: { page: number; text: string; engine: string };
  index: number;
  on_date: string;
  amount_cents: number;
  kind: "income" | "expense";
  possible_duplicate: boolean;
  verified_duplicate?: boolean;
  review_reason?: string;
  category?: string;
  classification_source?: string;
  read_by?: string;
  context?: { merchant?: string };
};
export type Classification = {
  index: number;
  category: string;
  essential: boolean;
  essential_reviewed?: boolean;
  niche: string | null;
  unplanned: boolean;
};
export type OCRInput = {
  date?: string;
  value?: string;
  kind?: "income" | "expense" | "";
};
export type Link = {
  index: number;
  purchase_id?: number;
  counterpart_account_id?: number | null;
  transfer_id?: number;
  separate_transfer?: boolean;
  as_regular?: boolean;
};
export type Draft = {
  selected: number[];
  classifications?: Classification[];
  account_id?: number | null;
  links?: Link[];
};
export type Notes = {
  balanced?: number;
  sweep_rows?: number;
  generic_layout?: number;
  unread_lines?: number;
  totals_mismatch?: number;
  direction_assumed?: number;
};
export type Preview = {
  notes?: Notes;
  questions?: StatementQuestion[];
  ai?: { status: string; agreed?: number; added?: number; partial?: boolean };
  draft?: Draft | null;
  draft_version?: number;
  id: string;
  expires_at: number;
  rows: Row[];
  income_cents: number;
  expense_cents: number;
};

export type ImageJob = {
  job_id: string;
  status: "queued" | "extracting" | "ready" | "failed" | "cancelled";
  preview_id: string | null;
  error_code: string | null;
  expires_at: number;
};

export function readingWarnings(notes: Notes = {}): string[] {
  const warnings: string[] = [];
  if (notes.unread_lines)
    warnings.push(
      `${notes.unread_lines} linha(s) com valor não puderam ser lidas com segurança. Compare com o original e registre manualmente.`,
    );
  if (notes.totals_mismatch)
    warnings.push(
      "a soma das linhas não bate com os totais do documento. Confira antes de importar.",
    );
  if (notes.generic_layout)
    warnings.push(
      "o layout foi reconhecido automaticamente. Confira os itens.",
    );
  return warnings;
}

/** The rows arrive without a review; this is what the reader suggests. */
export const suggested = (row: Row): Classification => ({
  index: row.index,
  category:
    row.category || (row.kind === "expense" ? "outros" : "outras_receitas"),
  essential: false,
  niche: null,
  unplanned: false,
});
