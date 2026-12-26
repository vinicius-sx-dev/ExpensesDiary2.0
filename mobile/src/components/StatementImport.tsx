import React, { useEffect, useMemo, useRef, useState } from "react";
import { Platform, Switch, Text, View } from "react-native";
import * as DocumentPicker from "expo-document-picker";
import { stepOutside } from "../lib/lock";
import { colors } from "./theme";
import { File, Paths, Directory } from "expo-file-system";
import { api, ApiError } from "../lib/api";
import { photographReceipt } from "../lib/camera";
import { useMinor } from "../lib/family";
import { changePreferences } from "../lib/preferences";
import { cents, inputMoney, isoDate, money } from "../lib/types";
import { MOVEMENT, useFinance } from "../stores/finance";
import { BankPicker } from "./statement/BankPicker";
import { ImportRow, RowActions } from "./statement/ImportRow";
import {
  Classification,
  ImageJob,
  Link,
  OCRInput,
  Preview,
  Row,
  readingWarnings,
  suggested,
} from "./statement/model";
import { StatementQuestions } from "./StatementQuestions";
import { Button, Card, Choices, Field, styles } from "./ui";

const plainName = (name = "") =>
  name.normalize("NFKC").trim().toLocaleLowerCase().replace(/\s+/g, " ");

export function StatementImport({ capture = 0 }: { capture?: number }) {
  const allAccounts = useFinance((s) => s.accounts);
  const accounts = useMemo(
    () => allAccounts.filter((account) => !account.archived),
    [allAccounts],
  );
  const minor = useMinor();
  const [accountId, setAccountId] = useState("");
  const movements = useFinance((s) => s.entries);
  const [ocr, setOcr] = useState<Record<number, OCRInput>>({});
  const [separateTransfers, setSeparateTransfers] = useState<
    Record<number, boolean>
  >({});
  const [links, setLinks] = useState<Record<number, string>>({});
  const categories = useFinance((s) => s.categories);
  const [classifications, setClassifications] = useState<
    Record<number, Classification>
  >({});
  const [editing, setEditing] = useState<number | null>(null);
  const [allowDuplicates, setAllowDuplicates] = useState(false);
  const choice = (r: Row) => classifications[r.index] ?? suggested(r);
  const [institution, setInstitution] = useState("GENERIC");
  const [askAI, setAskAI] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [jobs, setJobs] = useState<ImageJob[]>([]);
  const [pending, setPending] = useState<{ id: string; expires_at: number }[]>(
    [],
  );
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [page, setPage] = useState(0);
  const [reviewFilter, setReviewFilter] = useState("all"),
    [categoryFilter, setCategoryFilter] = useState("");
  const categoryLabels = new Map(categories.map((c) => [c.id, c.label]));
  const matchingRows = (preview?.rows || []).filter((r) => {
    const category = choice(r).category;
    return (
      (categoryLabels.get(category) || category)
        .toLocaleLowerCase()
        .includes(categoryFilter.trim().toLocaleLowerCase()) &&
      (reviewFilter === "all" ||
        (reviewFilter === "reviewed"
          ? !!classifications[r.index]
          : reviewFilter === "pending"
            ? !classifications[r.index]
            : r.classification_source === reviewFilter))
    );
  });
  const lastPage = Math.max(0, Math.ceil(matchingRows.length / 25) - 1);
  const shownPage = Math.min(page, lastPage);
  const latest = useRef(preview);
  latest.current = preview;
  // Stable functions, so that only the touched row is drawn again.
  const actions = useMemo<RowActions>(
    () => ({
      toggle: (index) => {
        setAllowDuplicates(false);
        setSelected((old) => {
          const next = new Set(old);
          if (!next.delete(index)) next.add(index);
          return next;
        });
      },
      correct: (index, change) =>
        setOcr((old) => ({ ...old, [index]: { ...old[index], ...change } })),
      link: (index, value) => setLinks((old) => ({ ...old, [index]: value })),
      spread: (value) =>
        setSelected((chosen) => {
          setLinks((old) => ({
            ...Object.fromEntries(
              (latest.current?.rows ?? [])
                .filter(
                  (row) =>
                    chosen.has(row.index) &&
                    row.review_reason === "internal_transfer",
                )
                .map((row) => [row.index, value]),
            ),
            ...old,
          }));
          return chosen;
        }),
      separate: (index, value) =>
        setSeparateTransfers((old) => ({ ...old, [index]: value })),
      classify: (row, change) =>
        setClassifications((old) => ({
          ...old,
          [row.index]: { ...(old[row.index] ?? suggested(row)), ...change },
        })),
      sameMerchant: (row) => {
        const key = plainName(row.context?.merchant);
        if (!key) return;
        setClassifications((old) => {
          const { category } = old[row.index] ?? suggested(row);
          const next = { ...old };
          for (const item of latest.current?.rows ?? [])
            if (
              item.kind === row.kind &&
              !item.review_reason &&
              !item.possible_duplicate &&
              plainName(item.context?.merchant) === key &&
              (!next[item.index] || item.index === row.index)
            )
              next[item.index] = {
                ...(old[item.index] ?? suggested(item)),
                category,
              };
          return next;
        });
      },
      edit: setEditing,
    }),
    [],
  );
  const refresh = async () => setPending(await api("/imports"));
  useEffect(() => {
    let live = true;
    refresh().catch(() => {});
    api<ImageJob[]>("/imports/jobs")
      .then((rows) => {
        if (live && Array.isArray(rows)) setJobs(rows);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, []);
  const tracked = jobs
    .filter((job) => job.status === "queued" || job.status === "extracting")
    .map((job) => job.job_id)
    .sort()
    .join(",");
  useEffect(() => {
    if (!tracked) return;
    let keep = true;
    let delay = 2500;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      const states = await Promise.allSettled(
        tracked.split(",").map((id) => api<ImageJob>(`/imports/jobs/${id}`)),
      );
      if (!keep) return;
      const updates = new Map(
        states.flatMap((state) =>
          state.status === "fulfilled"
            ? [[state.value.job_id, state.value] as const]
            : [],
        ),
      );
      setJobs((previous) =>
        previous
          .filter((job) => job.expires_at > Date.now() / 1000)
          .map((job) => updates.get(job.job_id) ?? job),
      );
      delay = Math.min(10000, delay + 2000);
      timer = setTimeout(poll, delay);
    }
    timer = setTimeout(poll, delay);
    return () => {
      keep = false;
      clearTimeout(timer);
    };
  }, [tracked]);
  async function second(p: Preview) {
    // The first reading is already on screen while the AI checks it.
    show(p);
    if (p.ai?.status !== "pending") return;
    setMessage("Conferindo com uma segunda leitura…");
    try {
      const checked = await api<Preview>(`/imports/${p.id}/verify`, "POST");
      show(checked, true);
      setMessage(
        checked.ai?.status === "done"
          ? `Segunda leitura concluída: ${checked.ai.agreed ?? 0} movimentações iguais${checked.ai.added ? `, ${checked.ai.added} encontradas só pela IA` : ""}.`
          : "A segunda leitura não respondeu. Confira os itens com mais atenção.",
      );
    } catch (cause) {
      setMessage("");
      if (!p.rows.length) setPreview(null);
      throw cause;
    }
  }
  const show = (p: Preview, changed = false) => {
    if (p.id === preview?.id && !changed) {
      const oldRows = new Map(preview.rows.map((r) => [r.index, r]));
      const available = new Set(p.rows.map((r) => r.index));
      setSelected((old) => new Set([...old].filter((i) => available.has(i))));
      if (
        p.rows.some(
          (r) =>
            r.possible_duplicate !== oldRows.get(r.index)?.possible_duplicate,
        )
      ) {
        setAllowDuplicates(false);
      }
      setPage((old) =>
        Math.min(old, Math.max(0, Math.ceil(p.rows.length / 25) - 1)),
      );
      setPreview(p);
      return;
    }
    setPreview(p);
    setPage(0);
    setReviewFilter("all");
    setCategoryFilter("");
    setClassifications({});
    setOcr(
      Object.fromEntries(
        p.rows
          .filter((r) => r.ocr_evidence)
          .map((r) => [
            r.index,
            {
              date: r.on_date,
              value: inputMoney(r.amount_cents),
              kind: r.kind,
            },
          ]),
      ),
    );
    setLinks({});
    setSeparateTransfers({});
    setEditing(null);
    setAllowDuplicates(false);
    if (p.draft) {
      const draft = p.draft;
      setAccountId(String(draft.account_id ?? ""));
      const available = new Set(
        p.rows.filter((r) => !r.verified_duplicate).map((r) => r.index),
      );
      setSelected(new Set(draft.selected.filter((i) => available.has(i))));
      setClassifications(
        Object.fromEntries(
          (draft.classifications || []).map((c) => [c.index, c]),
        ),
      );
      setLinks(
        Object.fromEntries(
          (draft.links || []).map((l) => [
            l.index,
            l.transfer_id
              ? `transfer:${l.transfer_id}`
              : String(l.purchase_id ?? l.counterpart_account_id ?? ""),
          ]),
        ),
      );
      setSeparateTransfers(
        Object.fromEntries(
          (draft.links || []).map((l) => [
            l.index,
            l.separate_transfer ?? false,
          ]),
        ),
      );
    } else {
      setAccountId("");
      setSelected(
        new Set(
          p.rows
            .filter((r) => !r.possible_duplicate && !r.review_reason)
            .map((r) => r.index),
        ),
      );
    }
  };
  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setMessage("");
    try {
      await action();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Não foi possível importar.");
    } finally {
      setBusy(false);
    }
  };
  const photograph = () =>
    run(async () => {
      const photo = await photographReceipt();
      if (!photo) return;
      setMessage("Lendo a foto…");
      try {
        await second(
          await api<Preview>("/imports/preview?format=jpeg", "POST", photo),
        );
        setMessage("Foto lida. Confira os campos antes de salvar.");
      } catch (cause) {
        setMessage("");
        if (cause instanceof ApiError && cause.code === "ai_consent_required")
          setAskAI(true);
        throw cause;
      }
      await refresh();
    });
  const handled = useRef(0);
  useEffect(() => {
    if (!capture || handled.current === capture) return;
    handled.current = capture;
    void photograph();
  }, [capture]);
  const choose = (scan = false) =>
    run(async () => {
      if (!institution) throw new Error("Selecione a instituição financeira.");
      const result = await stepOutside(() =>
        DocumentPicker.getDocumentAsync({
          type: "*/*",
          multiple: false,
          copyToCacheDirectory: true,
        }),
      );
      if (result.canceled) return;
      const asset = result.assets[0];
      if (!asset) return;
      const format = asset.name.split(".").pop()?.toLowerCase();
      const local = Platform.OS === "web" ? null : new File(asset.uri);
      try {
        if (
          !format ||
          ![
            "csv",
            "ofx",
            "xml",
            "pdf",
            "docx",
            "xlsx",
            "txt",
            "png",
            "jpg",
            "jpeg",
          ].includes(format)
        )
          throw new Error(
            "Escolha CSV, OFX, XML, PDF textual, DOCX, XLSX ou TXT tabulado. DOC antigo e arquivos com macros não são aceitos.",
          );
        const size = asset.size ?? local?.size ?? asset.file?.size;
        if (size == null || size > 5 * 1024 * 1024 || size === 0)
          throw new Error(
            "O arquivo precisa ter até 5 MiB. Divida o histórico por período.",
          );
        if (scan && format !== "pdf")
          throw new Error("Selecione um PDF digitalizado de uma página.");
        const queued = scan || ["png", "jpg", "jpeg"].includes(format);
        const provider = institution === "GENERIC" ? "" : institution;
        if (queued && provider)
          throw new Error(
            "Selecione o layout genérico para processar uma imagem.",
          );
        const params = new URLSearchParams();
        if (queued) params.set("queued", "true");
        let body: FormData | Uint8Array<ArrayBuffer>;
        if (local) {
          params.set("format", format);
          if (provider) params.set("institution", provider);
          body = await local.bytes();
        } else {
          if (!asset.file)
            throw new Error("Não foi possível ler o arquivo selecionado.");
          body = new FormData();
          if (provider) body.append("institution", provider);
          body.append("file", asset.file, asset.name);
        }
        const path =
          "/imports/preview" + (params.size ? "?" + params.toString() : "");
        if (queued) {
          const job = await api<ImageJob>(path, "POST", body);
          setJobs((previous) => [
            job,
            ...previous.filter((item) => item.job_id !== job.job_id),
          ]);
          setMessage(
            "Imagem recebida. Você pode sair desta tela e retomar depois.",
          );
        } else {
          await second(await api<Preview>(path, "POST", body));
        }
        await refresh();
      } catch (cause) {
        if (cause instanceof ApiError && cause.code === "ai_consent_required")
          setAskAI(true);
        throw cause;
      } finally {
        // Only delete the picker-created cache copy, never the user's original.
        if (
          local?.exists &&
          local.parentDirectory.uri ===
            new Directory(Paths.cache, "DocumentPicker").uri
        ) {
          try {
            local.delete();
          } catch {
            /* The OS may have already reclaimed this cache file. */
          }
        }
      }
    });
  function serializeLink(row: Row): Link {
    const value = links[row.index] ?? "";
    if (row.review_reason === "refund")
      return { index: row.index, purchase_id: Number(value) };
    if (value === "regular") return { index: row.index, as_regular: true };
    if (value.startsWith("transfer:"))
      return { index: row.index, transfer_id: Number(value.slice(9)) };
    return {
      index: row.index,
      counterpart_account_id: value ? Number(value) : null,
      ...(separateTransfers[row.index] ? { separate_transfer: true } : {}),
    };
  }

  const selectedRows = preview?.rows.filter((r) => selected.has(r.index)) ?? [];
  const income = selectedRows
    .filter((r) => r.kind === "income")
    .reduce((n, r) => n + r.amount_cents, 0);
  const canSpread = selectedRows.some(
    (r) =>
      r.review_reason === "internal_transfer" && links[r.index] === undefined,
  );
  const expense = selectedRows
    .filter((r) => r.kind === "expense")
    .reduce((n, r) => n + r.amount_cents, 0);
  return (
    <Card>
      <Text style={styles.h2}>Extratos e notas</Text>
      {!preview && (
        <Button
          label="Fotografar nota ou recibo"
          icon="camera"
          secondary
          busy={busy}
          onPress={photograph}
        />
      )}
      <Text style={styles.body}>
        Envie o PDF, CSV, OFX, XML, planilha ou foto. O app encontra data,
        valor, entrada ou saída e a loja, e confere as contas com os saldos do
        arquivo. Você revisa antes de salvar.
      </Text>
      <Text style={styles.muted}>
        Até 5 MiB e 2.000 movimentações por arquivo; 6 envios/minuto e 120/dia.
        Para vários anos, envie por períodos.
      </Text>
      {!preview && (
        <>
          <BankPicker
            value={institution}
            disabled={busy}
            onChange={setInstitution}
          />
          <Button
            label="Selecionar extrato"
            icon="file"
            disabled={!institution}
            busy={busy}
            onPress={() => choose()}
          />
          {institution === "GENERIC" && (
            <Button
              label="Ler PDF digitalizado (1 página)"
              secondary
              busy={busy}
              onPress={() => choose(true)}
            />
          )}
        </>
      )}
      {askAI && !preview && minor ? (
        <Card color={colors.lilac}>
          <Text style={styles.body}>
            Só a leitura por IA entenderia este arquivo, e ela fica disponível
            depois dos 18 anos. Envie o extrato em CSV ou OFX, ou registre à
            mão.
          </Text>
        </Card>
      ) : null}
      {askAI && !preview && !minor ? (
        <Card color={colors.lilac}>
          <Text style={styles.body}>
            Não reconhecemos este arquivo sozinhos. Quer que a IA leia? Antes do
            envio, escondemos nomes em transferências, CPF, CNPJ e números de
            conta. Datas, valores e nomes de lojas são enviados ao serviço de IA
            (Google Gemini ou, se ele falhar, Groq).
          </Text>
          <Button
            label="Permitir leitura por IA"
            busy={busy}
            onPress={() =>
              run(async () => {
                await changePreferences({ ai_statement_consent: true });
                setAskAI(false);
                setMessage("Permissão salva. Envie o arquivo novamente.");
              })
            }
          />
          <Button
            label="Agora não"
            secondary
            disabled={busy}
            onPress={() => setAskAI(false)}
          />
        </Card>
      ) : null}
      {busy && (
        <Text accessibilityRole="alert" style={styles.body}>
          Processando solicitação. Aguarde…
        </Text>
      )}
      {!preview &&
        jobs.map((job) => (
          <View key={job.job_id} style={{ gap: 8 }}>
            <Text accessibilityRole="alert" style={styles.body}>
              {job.status === "queued"
                ? "Imagem na fila"
                : job.status === "extracting"
                  ? "Lendo imagem"
                  : job.status === "ready"
                    ? "Imagem pronta para revisão"
                    : job.error_code === "ocr_review_unavailable"
                      ? "Não foi possível ler todas as linhas da imagem."
                      : "Processamento indisponível ou expirado. Tente enviar outra imagem."}
            </Text>
            {job.preview_id ? (
              <Button
                label="Conferir leitura da imagem"
                secondary
                busy={busy}
                onPress={() =>
                  run(async () => {
                    show(await api<Preview>(`/imports/${job.preview_id}`));
                    setJobs((old) =>
                      old.filter((item) => item.job_id !== job.job_id),
                    );
                  })
                }
              />
            ) : (
              <Button
                label="Descartar processamento"
                secondary
                busy={busy}
                onPress={() =>
                  run(async () => {
                    await api(`/imports/jobs/${job.job_id}`, "DELETE");
                    setJobs((old) =>
                      old.filter((item) => item.job_id !== job.job_id),
                    );
                  })
                }
              />
            )}
          </View>
        ))}
      {!preview &&
        pending.map((p) => (
          <Button
            key={p.id}
            label="Retomar prévia pendente"
            secondary
            busy={busy}
            onPress={() =>
              run(async () => show(await api<Preview>(`/imports/${p.id}`)))
            }
          />
        ))}
      {preview && (
        <>
          {accounts.length > 1 && (
            <>
              <Text style={styles.body}>Conta do extrato</Text>
              <Choices
                value={accountId}
                onChange={(v) => {
                  setAccountId(v);
                  setLinks({});
                  setSeparateTransfers({});
                }}
                items={accounts.map((a) => ({
                  id: String(a.id ?? ""),
                  label: a.label,
                }))}
              />
            </>
          )}
          <Text style={styles.h2}>
            Conferir {preview.rows.length} movimentações
          </Text>
          {preview.notes?.balanced ? (
            <Text style={styles.body}>
              ✓ Os saldos do arquivo batem com as movimentações lidas.
            </Text>
          ) : null}
          {preview.notes?.sweep_rows ? (
            <Text style={styles.muted}>
              {preview.notes.sweep_rows} aplicações automáticas da própria conta
              foram ignoradas, porque não são gastos nem receitas.
            </Text>
          ) : null}
          <StatementQuestions<Preview>
            previewId={preview.id}
            questions={preview.questions ?? []}
            onAnswered={(p) => show(p, true)}
          />
          {readingWarnings(preview.notes).map((warning) => (
            <Text key={warning} accessibilityRole="alert" style={styles.body}>
              Atenção: {warning}
            </Text>
          ))}
          {preview.rows.some((r) => r.ocr_evidence) ? (
            <Text style={styles.body}>
              Compare com o papel e corrija o que estiver diferente antes de
              confirmar.
            </Text>
          ) : null}
          <Text style={styles.body}>
            Selecionadas: {selected.size} · Entradas: {money(income)} · Saídas:{" "}
            {money(expense)}
          </Text>
          <Text style={styles.muted}>
            Possíveis duplicatas começam desmarcadas. Confira transferências
            entre suas próprias contas, valores já lançados e o período. Saldos
            anteriores não são importados. A prévia expira em uma hora.
          </Text>
          <Text style={styles.muted}>
            Revise as categorias sugeridas. Use “Revisar categoria” para
            confirmar categoria, contexto e essencialidade. Gastos opcionais
            recorrentes podem virar dicas mesmo sem revisão. Marque como
            essencial o que não deve gerar sugestões. Somente escolhas revisadas
            ensinam o classificador.
          </Text>
          <Button
            label="Salvar revisão para continuar depois"
            secondary
            busy={busy}
            onPress={() =>
              run(async () => {
                const kept = new Set(preview.rows.map((r) => r.index));
                await api("/imports/" + preview.id + "/draft", "PUT", {
                  version: preview.draft_version || 0,
                  account_id: accountId ? Number(accountId) : null,
                  selected: [...selected],
                  classifications: Object.values(classifications).filter((c) =>
                    kept.has(c.index),
                  ),
                  links: preview.rows
                    .filter(
                      (r) => r.review_reason && links[r.index] !== undefined,
                    )
                    .map(serializeLink),
                });
                setPreview(null);
                await refresh();
                setMessage("Revisão salva até a expiração da prévia.");
              })
            }
          />
          <Button
            label="Atualizar prévia"
            secondary
            busy={busy}
            onPress={() =>
              run(async () =>
                show(await api<Preview>(`/imports/${preview.id}`)),
              )
            }
          />
          <Button
            label="Desmarcar todas"
            secondary
            disabled={busy}
            onPress={() => setSelected(new Set())}
          />
          <Button
            label="Selecionar sem duplicatas ou movimentações internas"
            secondary
            disabled={busy}
            onPress={() =>
              setSelected(
                new Set(
                  preview.rows
                    .filter(
                      (r) =>
                        !r.possible_duplicate &&
                        !r.review_reason &&
                        !r.ocr_evidence,
                    )
                    .map((r) => r.index),
                ),
              )
            }
          />
          <Field
            label="Filtrar por categoria"
            value={categoryFilter}
            onChangeText={(v) => {
              setCategoryFilter(v);
              setPage(0);
            }}
          />
          <Choices
            value={reviewFilter}
            onChange={(v) => {
              setReviewFilter(v);
              setPage(0);
            }}
            items={[
              { id: "all", label: "Todas" },
              { id: "reviewed", label: "Revisadas" },
              { id: "pending", label: "Por revisar" },
              { id: "history", label: "Histórico" },
              { id: "conflict", label: "Conflitos" },
              { id: "hint", label: "Sugestões por regra" },
            ]}
          />
          {matchingRows.slice(shownPage * 25, shownPage * 25 + 25).map((r) => (
            <ImportRow
              key={r.index}
              row={r}
              checked={selected.has(r.index)}
              busy={busy}
              classification={classifications[r.index]}
              editing={editing === r.index}
              ocr={ocr[r.index]}
              link={links[r.index]}
              separate={separateTransfers[r.index] ?? false}
              canSpread={canSpread}
              accountId={accountId}
              accounts={accounts}
              categories={categories}
              movements={movements}
              actions={actions}
            />
          ))}
          <View style={styles.row}>
            <Button
              label="Anterior"
              secondary
              disabled={busy || shownPage === 0}
              onPress={() => setPage(shownPage - 1)}
            />
            <Text style={styles.muted}>
              {shownPage + 1}/{lastPage + 1}
            </Text>
            <Button
              label="Próxima"
              secondary
              disabled={busy || shownPage >= lastPage}
              onPress={() => setPage(shownPage + 1)}
            />
          </View>
          {selectedRows.some((r) => r.possible_duplicate) && (
            <View style={{ gap: 8 }}>
              <Text style={styles.body}>
                Revisei as possíveis duplicatas selecionadas e quero
                importá-las.
              </Text>
              <Switch
                accessibilityLabel="Autorizar possíveis duplicatas"
                value={allowDuplicates}
                onValueChange={setAllowDuplicates}
                disabled={busy}
              />
            </View>
          )}
          <Button
            label={`Confirmar ${selected.size} movimentações`}
            busy={busy}
            disabled={
              !selected.size ||
              !!preview.questions?.length ||
              selectedRows.some(
                (r) => r.review_reason && links[r.index] === undefined,
              ) ||
              (selectedRows.some((r) => r.possible_duplicate) &&
                !allowDuplicates)
            }
            onPress={() =>
              run(async () => {
                const ocrReviews = selectedRows
                  .filter((row) => row.ocr_evidence)
                  .map((row) => {
                    const check = ocr[row.index];
                    if (!check?.date || !check?.value || !check.kind)
                      throw new Error(
                        "Confira data, valor e direção de cada linha da imagem.",
                      );
                    return {
                      index: row.index,
                      on_date: isoDate(check.date),
                      amount_cents: cents(check.value),
                      kind: check.kind,
                      corrected: true,
                    };
                  });
                const result = await api<{ imported_count: number }>(
                  `/imports/${preview.id}/confirm`,
                  "POST",
                  {
                    selected: [...selected],
                    ...(ocrReviews.length ? { ocr_reviews: ocrReviews } : {}),
                    ...(accountId ? { account_id: Number(accountId) } : {}),
                    ...(selectedRows.some((r) => r.review_reason)
                      ? {
                          links: selectedRows
                            .filter(
                              (r) =>
                                r.review_reason && links[r.index] !== undefined,
                            )
                            .map(serializeLink),
                        }
                      : {}),
                    ...(Object.values(classifications).some((c) =>
                      selected.has(c.index),
                    )
                      ? {
                          classifications: Object.values(
                            classifications,
                          ).filter((c) => selected.has(c.index)),
                        }
                      : {}),
                    ...(allowDuplicates
                      ? {
                          duplicate_indices: selectedRows
                            .filter((r) => r.possible_duplicate)
                            .map((r) => r.index),
                        }
                      : {}),
                  },
                );
                setPreview(null);
                setSelected(new Set());
                setMessage(
                  `${result.imported_count} movimentações importadas. Entradas: ${money(income)} · Saídas: ${money(expense)}.`,
                );
                void useFinance.getState().load(...MOVEMENT, "goals");
                await refresh();
              })
            }
          />
          <Button
            label="Descartar prévia"
            secondary
            disabled={busy}
            onPress={() =>
              run(async () => {
                await api(`/imports/${preview.id}`, "DELETE");
                setPreview(null);
                await refresh();
              })
            }
          />
        </>
      )}
      {!!message && (
        <Text accessibilityRole="alert" style={styles.body}>
          {message}
        </Text>
      )}
    </Card>
  );
}
