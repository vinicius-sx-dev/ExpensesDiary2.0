import React, { useEffect, useState } from "react";
import { Platform, Pressable, Switch, Text, View } from "react-native";
import * as DocumentPicker from "expo-document-picker";
import { File, Paths, Directory } from "expo-file-system";
import { api } from "../lib/api";
import { money } from "../lib/types";
import { useFinance } from "../stores/finance";
import { CategoryPicker } from "./FinanceForms";
import { Button, Card, Choices, Field, colors, styles } from "./ui";

type Row = { index: number; on_date: string; amount_cents: number; kind: "income" | "expense"; possible_duplicate: boolean; verified_duplicate?: boolean; review_reason?: string; category?: string; classification_source?: string; context?: { merchant?: string } };
type Classification = { index: number; category: string; essential: boolean; essential_reviewed?: boolean; niche: string | null; unplanned: boolean };
type Link = {index:number; purchase_id?:number; counterpart_account_id?:number|null};
type Draft = {selected:number[]; classifications?:Classification[]; account_id?:number|null; links?:Link[]};
type Preview = { draft?: Draft | null; draft_version?:number; id: string; expires_at: number; rows: Row[]; income_cents: number; expense_cents: number };

const INSTITUTIONS = [
  ["GENERIC", "Outra instituição (layout genérico)"],
  ["PICPAY", "PicPay"], ["NUBANK", "Nubank"], ["BANCO_DO_BRASIL", "Banco do Brasil"],
  ["ITAU", "Itaú"], ["BRADESCO", "Bradesco"], ["SANTANDER", "Santander"],
  ["CAIXA", "Caixa Econômica Federal"], ["BTG", "BTG Pactual"],
  ["SICREDI", "Sicredi"], ["MERCADO_PAGO", "Mercado Pago"],
] as const;

export function StatementImport() {
  const accounts = useFinance(s => s.accounts);
  const [accountId, setAccountId] = useState("");
  const movements = useFinance(s => s.entries);
  const [links, setLinks] = useState<Record<number, string>>({});
  const categories = useFinance(s => s.categories);
  const [classifications, setClassifications] = useState<Record<number, Classification>>({});
  const [editing, setEditing] = useState<number | null>(null);
  const [allowDuplicates, setAllowDuplicates] = useState(false);
  const choice = (r: Row): Classification => classifications[r.index] || {
    index: r.index, category: r.category || (r.kind === "expense" ? "outros" : "outras_receitas"),
    essential: false, niche: null, unplanned: false,
  };
  const classify = (r: Row, patch: Partial<Classification>) => setClassifications(old => ({
    ...old, [r.index]: { ...choice(r), ...patch },
  }));
  const [institution, setInstitution] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [pending, setPending] = useState<{ id: string; expires_at: number }[]>([]);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [page, setPage] = useState(0);
  const [reviewFilter, setReviewFilter] = useState("all"), [categoryFilter, setCategoryFilter] = useState("");
  const categoryLabels = new Map(categories.map(c => [c.id, c.label]));
  const matchingRows = (preview?.rows || []).filter(r => {
    const category = choice(r).category;
    return (categoryLabels.get(category) || category).toLocaleLowerCase().includes(categoryFilter.trim().toLocaleLowerCase()) &&
      (reviewFilter === "all" || (reviewFilter === "reviewed" ? !!classifications[r.index] :
       reviewFilter === "pending" ? !classifications[r.index] : r.classification_source === reviewFilter));
  });
  const lastPage = Math.max(0, Math.ceil(matchingRows.length / 25) - 1);
  const shownPage = Math.min(page, lastPage);
  function applyMerchantCategory(row: Row) {
    const normalize = (name?: string) => (name || "").normalize("NFKC").trim().toLocaleLowerCase().replace(/\s+/g, " ");
    const key = normalize(row.context?.merchant);
    if (!key || !preview) return;
    const category = choice(row).category;
    const next = {...classifications};
    for (const item of preview.rows) {
      if (item.kind === row.kind && !item.review_reason && !item.possible_duplicate &&
          normalize(item.context?.merchant) === key && (!next[item.index] || item.index === row.index)) {
        next[item.index] = {...choice(item), category};
      }
    }
    setClassifications(next);
  }
  const refresh = async () => setPending(await api("/imports"));
  useEffect(() => { refresh().catch(() => {}); }, []);
  const show = (p: Preview) => {
    if (p.id === preview?.id) {
      const oldRows = new Map(preview.rows.map(r => [r.index, r]));
      const available = new Set(p.rows.map(r => r.index));
      setSelected(old => new Set([...old].filter(i => available.has(i))));
      if (p.rows.some(r => r.possible_duplicate !== oldRows.get(r.index)?.possible_duplicate)) {
        setAllowDuplicates(false);
      }
      setPage(old => Math.min(old, Math.max(0, Math.ceil(p.rows.length / 25) - 1)));
      setPreview(p);
      return;
    }
    setPreview(p); setPage(0); setReviewFilter("all"); setCategoryFilter(""); setClassifications({}); setLinks({}); setEditing(null); setAllowDuplicates(false);
    if (p.draft) {
      const draft = p.draft;
      setAccountId(String(draft.account_id ?? ""));
      const available = new Set(p.rows.filter(r => !r.verified_duplicate).map(r => r.index));
      setSelected(new Set(draft.selected.filter(i => available.has(i))));
      setClassifications(Object.fromEntries((draft.classifications || []).map(c => [c.index,c])));
      setLinks(Object.fromEntries((draft.links || []).map(l => [l.index,String(l.purchase_id ?? l.counterpart_account_id ?? "")])));
    } else {
      setAccountId("");
      setSelected(new Set(p.rows.filter(r => !r.possible_duplicate && !r.review_reason).map(r => r.index)));
    }
  };
  const run = async (action: () => Promise<void>) => {
    setBusy(true); setMessage("");
    try { await action(); }
    catch (e) { setMessage(e instanceof Error ? e.message : "Não foi possível importar."); }
    finally { setBusy(false); }
  };
  const choose = () => run(async () => {
    if (!institution) throw new Error("Selecione a instituição financeira.");
    const result = await DocumentPicker.getDocumentAsync({ type: "*/*", multiple: false, copyToCacheDirectory: true });
    if (result.canceled) return;
    const asset = result.assets[0];
    if (!asset) return;
    const format = asset.name.split(".").pop()?.toLowerCase();
    const local = Platform.OS === "web" ? null : new File(asset.uri);
    try {
      if (!format || !["csv", "ofx", "xml", "pdf", "docx"].includes(format))
        throw new Error("Escolha CSV, OFX, XML, PDF textual ou DOCX. DOC antigo e arquivos com macros não são aceitos.");
      const size = asset.size ?? local?.size ?? asset.file?.size;
      if (size == null || size > 5 * 1024 * 1024 || size === 0)
        throw new Error("O arquivo precisa ter até 5 MiB. Divida o histórico por período.");
      if (local) {
        // Raw bytes avoid incompatible native FormData implementations; backend applies the same limits.
        show(await api<Preview>("/imports/preview?format=" + format + (institution === "GENERIC" ? "" : "&institution=" + institution), "POST", await local.bytes()));
        await refresh();
        return;
      }
      const body = new FormData();
      if (institution !== "GENERIC") body.append("institution", institution);
      if (Platform.OS === "web") {
        if (!asset.file) throw new Error("Não foi possível ler o arquivo selecionado.");
        body.append("file", asset.file, asset.name);
      } else {
        body.append("file", { uri: asset.uri, name: asset.name, type: asset.mimeType || "application/octet-stream" } as unknown as Blob);
      }
      show(await api<Preview>("/imports/preview", "POST", body));
      await refresh();
    } finally {
      // Only delete the picker-created cache copy, never the user's original.
      if (local?.exists && local.parentDirectory.uri === new Directory(Paths.cache, "DocumentPicker").uri) {
        try { local.delete(); } catch { /* The OS may have already reclaimed this cache file. */ }
      }
    }
  });
  const selectedRows = preview?.rows.filter(r => selected.has(r.index)) ?? [];
  const income = selectedRows.filter(r => r.kind === "income").reduce((n, r) => n + r.amount_cents, 0);
  const expense = selectedRows.filter(r => r.kind === "expense").reduce((n, r) => n + r.amount_cents, 0);
  return <Card>
    <Text style={styles.h2}>Importar extrato</Text>
    <Text style={styles.body}>CSV, OFX, XML, PDF textual ou Word (.docx). Confira as movimentações antes de salvar. Data, valor, entrada/saída e, quando identificáveis, horário e estabelecimento serão registrados.</Text>
    <Text style={styles.muted}>Até 5 MiB e 2.000 movimentações por arquivo; 6 envios/minuto e 120/dia. Para vários anos, envie por períodos. Layouts não reconhecidos serão recusados; prefira CSV/OFX.</Text>
    {!preview && <>
      <Text style={styles.h2}>Banco ou layout do extrato</Text>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
        {INSTITUTIONS.map(([id, label]) => <Pressable key={id} accessibilityRole="radio"
          accessibilityLabel={label} accessibilityState={{ checked: institution === id, disabled: busy }}
          disabled={busy} onPress={() => setInstitution(id)}
          style={{ padding: 12, borderWidth: 2, borderRadius: 8, borderColor: institution === id ? colors.green : colors.line }}>
          <Text style={styles.body}>{institution === id ? "● " : "○ "}{label}</Text>
        </Pressable>
      )}
      </View>
      <Button label="Selecionar extrato" disabled={!institution} busy={busy} onPress={choose} />
    </>}
    {busy && <Text accessibilityRole="alert" style={styles.body}>Processando solicitação. Aguarde…</Text>}
    {!preview && pending.map(p => <Button key={p.id} label="Retomar prévia pendente" secondary busy={busy} onPress={() => run(async () => show(await api<Preview>(`/imports/${p.id}`)))} />)}
    {preview && <>
      {accounts.length > 1 && <><Text style={styles.body}>Conta do extrato</Text><Choices value={accountId} onChange={setAccountId} items={accounts.map(a => ({id:String(a.id ?? ""), label:a.label}))} /></>}
      <Text style={styles.h2}>Conferir {preview.rows.length} movimentações</Text>
      <Text style={styles.body}>Selecionadas: {selected.size} · Entradas: {money(income)} · Saídas: {money(expense)}</Text>
      <Text style={styles.muted}>Possíveis duplicatas começam desmarcadas. Confira transferências entre suas próprias contas, valores já lançados e o período. Saldos anteriores não são importados. A prévia expira em uma hora.</Text>
      <Text style={styles.muted}>Revise as categorias sugeridas. Use “Revisar categoria” para confirmar categoria, contexto e essencialidade. Somente escolhas revisadas ensinam o classificador e alimentam as dicas; itens sem revisão continuam nos totais.</Text>
      <Button label="Salvar revisão para continuar depois" secondary busy={busy} onPress={() => run(async () => {
        const kept = new Set(preview.rows.map(r => r.index));
        await api("/imports/" + preview.id + "/draft", "PUT", {
          version:preview.draft_version || 0, account_id:accountId ? Number(accountId) : null,
          selected:[...selected], classifications:Object.values(classifications).filter(c => kept.has(c.index)),
          links:preview.rows.filter(r => r.review_reason && links[r.index] !== undefined).map(r =>
            r.review_reason === "refund" ? {index:r.index,purchase_id:Number(links[r.index])} :
            {index:r.index,counterpart_account_id:links[r.index] ? Number(links[r.index]) : null}),
        });
        setPreview(null); await refresh(); setMessage("Revisão salva até a expiração da prévia.");
      })} />
      <Button label="Atualizar prévia" secondary busy={busy} onPress={() => run(async () => show(await api<Preview>(`/imports/${preview.id}`)))} />
      <Button label="Desmarcar todas" secondary disabled={busy} onPress={() => setSelected(new Set())} />
      <Button label="Selecionar sem duplicatas ou movimentações internas" secondary disabled={busy} onPress={() => setSelected(new Set(preview.rows.filter(r => !r.possible_duplicate && !r.review_reason).map(r => r.index)))} />
      <Field label="Filtrar por categoria" value={categoryFilter} onChangeText={v => {setCategoryFilter(v); setPage(0);}} />
      <Choices value={reviewFilter} onChange={v => {setReviewFilter(v); setPage(0);}}
        items={[{id:"all",label:"Todas"},{id:"reviewed",label:"Revisadas"},{id:"pending",label:"Por revisar"},
          {id:"history",label:"Histórico"},{id:"conflict",label:"Conflitos"},{id:"hint",label:"Sugestões por regra"}]} />
      {matchingRows.slice(shownPage * 25, shownPage * 25 + 25).map(r => <View key={r.index} style={{ gap: 8 }}><Pressable disabled={busy || r.verified_duplicate} accessibilityRole="checkbox" aria-checked={selected.has(r.index)} aria-disabled={busy} accessibilityState={{ checked: selected.has(r.index), disabled: busy }} onPress={() => { setAllowDuplicates(false); setSelected(old => { const next = new Set(old); next.has(r.index) ? next.delete(r.index) : next.add(r.index); return next; }); }} style={{ padding: 12, borderWidth: 1, borderRadius: 8, borderColor: selected.has(r.index) ? colors.green : colors.line }}>
        <Text style={styles.body}>{selected.has(r.index) ? "✓ " : "○ "}{r.on_date.split("-").reverse().join("/")} · {r.kind === "income" ? "Entrada" : "Saída"} · {money(r.amount_cents)}</Text>
        {!!r.context?.merchant && <Text style={styles.muted}>{r.context.merchant}</Text>}
        {r.review_reason === "internal_transfer" && <Text style={{color: colors.danger}}>Transferência interna. Selecione a outra conta para conciliar.</Text>}
        {r.review_reason === "card_payment" && <Text style={styles.body}>Pagamento de fatura. Vincule a conta do cartão onde as compras foram registradas.</Text>}
        {r.review_reason === "refund" && <Text style={styles.body}>Estorno. Vincule a compra que recebeu o crédito.</Text>}
        {r.verified_duplicate && <Text style={styles.muted}>Já importada · mesmo identificador nesta conta.</Text>}
        {r.possible_duplicate && !r.verified_duplicate && <Text style={{ color: colors.danger }}>Possível duplicata: confira antes de selecionar.</Text>}
      </Pressable>
        {(r.review_reason === "refund" || r.review_reason === "internal_transfer") && selected.has(r.index) && <Choices value={links[r.index] ?? "unset"}
          items={r.review_reason !== "refund" ? accounts.filter(a => String(a.id ?? "") !== accountId).map(a => ({id:String(a.id ?? ""),label:a.label})) :
            movements.filter(e => e.kind === "expense" && e.on_date <= r.on_date && String(e.account_id ?? "") === accountId).map(e => ({id:String(e.id),label:e.on_date + " · " + (e.description || e.category) + " · " + money(e.amount_cents)}))}
          onChange={v => setLinks(old => ({...old,[r.index]:v}))} />}
        <Text style={styles.body}>Categoria: {categories.find(c => c.id === choice(r).category)?.label || choice(r).category}
          {classifications[r.index] ? " · Revisada" : r.classification_source === "conflict" ? " · Histórico com categorias conflitantes" : r.classification_source === "history" ? " · Sugerida pelo seu histórico" : " · A revisar"}
        </Text>
        <Button label={editing === r.index ? "Fechar categoria" : "Revisar categoria"} secondary disabled={busy} onPress={() => setEditing(editing === r.index ? null : r.index)} />
        {editing === r.index && <View style={{ gap: 10, opacity: busy ? 0.6 : 1 }} pointerEvents={busy ? "none" : "auto"}>
          <CategoryPicker value={choice(r).category} kind={r.kind} onChange={category => classify(r, {category})} />
          {r.kind === "expense" && <>
            <Text style={styles.body}>Essencial para mim</Text>
            <Choices value={choice(r).essential ? "yes" : choice(r).essential_reviewed ? "no" : ""}
              onChange={v => classify(r, {essential:v === "yes",essential_reviewed:!!v})}
              items={[{id:"",label:"A definir"},{id:"yes",label:"Sim"},{id:"no",label:"Não"}]} />
            <Choices items={[{id:"",label:"Sem contexto"},{id:"fast_food",label:"Lanches / fast-food"},{id:"subscriptions",label:"Assinaturas"},{id:"impulse",label:"Compra por impulso"},{id:"beauty",label:"Estética"},{id:"tattoo",label:"Tatuagem"},{id:"travel",label:"Viagem"}]}
              value={choice(r).niche || ""} onChange={niche => classify(r, {niche: niche || null})} />
            <Text style={styles.body}>Gasto não planejado por mim</Text>
            <Switch accessibilityLabel="Despesa importada não planejada" value={choice(r).unplanned} onValueChange={unplanned => classify(r, {unplanned})} disabled={busy} />
          </>}
          {r.context?.merchant && !r.review_reason && !r.possible_duplicate &&
            <Button label="Aplicar categoria aos itens não revisados deste estabelecimento" secondary onPress={() => applyMerchantCategory(r)} />}
          <Button label="Confirmar categoria deste item" disabled={busy} onPress={() => { classify(r, {}); setEditing(null); }} />
        </View>}
      </View>)}
      <View style={styles.row}>
        <Button label="Anterior" secondary disabled={busy || shownPage === 0} onPress={() => setPage(shownPage - 1)} />
        <Text style={styles.muted}>{shownPage + 1}/{lastPage + 1}</Text>
        <Button label="Próxima" secondary disabled={busy || shownPage >= lastPage} onPress={() => setPage(shownPage + 1)} />
      </View>
      {selectedRows.some(r => r.possible_duplicate) && <View style={{gap: 8}}>
        <Text style={styles.body}>Revisei as possíveis duplicatas selecionadas e quero importá-las.</Text>
        <Switch accessibilityLabel="Autorizar possíveis duplicatas" value={allowDuplicates} onValueChange={setAllowDuplicates} disabled={busy} />
      </View>}
      <Button label={`Confirmar ${selected.size} movimentações`} busy={busy} disabled={!selected.size || selectedRows.some(r => r.review_reason && links[r.index] === undefined) || (selectedRows.some(r => r.possible_duplicate) && !allowDuplicates)} onPress={() => run(async () => {
        const result = await api<{ imported_count: number }>(`/imports/${preview.id}/confirm`, "POST", { selected: [...selected],
          ...(accountId ? {account_id: Number(accountId)} : {}),
          ...(selectedRows.some(r => r.review_reason) ? {links: selectedRows.filter(r => r.review_reason && links[r.index] !== undefined).map(r =>
            r.review_reason === "refund" ? {index:r.index,purchase_id:Number(links[r.index])} :
            {index:r.index,counterpart_account_id:links[r.index] ? Number(links[r.index]) : null})} : {}),
          ...(Object.values(classifications).some(c => selected.has(c.index)) ? {classifications: Object.values(classifications).filter(c => selected.has(c.index))} : {}),
          ...(allowDuplicates ? {duplicate_indices: selectedRows.filter(r => r.possible_duplicate).map(r => r.index)} : {}),
        });
        setPreview(null); setSelected(new Set());
        setMessage(`${result.imported_count} movimentações importadas. Entradas: ${money(income)} · Saídas: ${money(expense)}.`);
        await useFinance.getState().load(); await refresh();
      })} />
      <Button label="Descartar prévia" secondary disabled={busy} onPress={() => run(async () => {
        await api(`/imports/${preview.id}`, "DELETE"); setPreview(null); await refresh();
      })} />
    </>}
    {!!message && <Text accessibilityRole="alert" style={styles.body}>{message}</Text>}
  </Card>;
}
