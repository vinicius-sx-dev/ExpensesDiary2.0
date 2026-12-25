import { expect, Page, test } from "@playwright/test";

const line = {
  id: "line-3", type: "line", text: "04/12 … … 45,90", on_date: "2026-12-04", amount_cents: 4590, kind: "expense",
};
const preview = {
  id: "p1", expires_at: 9999999999, income_cents: 0, expense_cents: 1000, notes: { balanced: 1, sweep_rows: 2 },
  ai: { status: "pending" }, questions: [], rows: [
    { index: 0, on_date: "2026-12-04", amount_cents: 1000, kind: "expense", category: "mercado", possible_duplicate: false },
    { index: 1, on_date: "2026-12-05", amount_cents: 5000, kind: "expense", category: "outros", possible_duplicate: false, review_reason: "internal_transfer" },
  ],
};
const checked = { ...preview, ai: { status: "done", agreed: 2, added: 0 }, questions: [line] };
const bank = {
  id: "i1", bank: "Banco Teste", state: "ok", synced_at: 1766490000, reviews: 1, loans: [],
  accounts: [{ id: "a1", type: "BANK", balance_cents: 123456, account_id: 1 }],
};

async function open(page: Page, extra: Record<string, unknown> = {}) {
  const sent: { path: string; method: string; body: unknown }[] = [];
  let answered = false;
  await page.route("https://api.example.test/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    let body: unknown = null;
    try { body = request.postDataJSON(); } catch { body = "binary"; }
    if (request.method() !== "OPTIONS") sent.push({ path, method: request.method(), body });
    if (path.endsWith("/answers")) answered = true;
    const data: Record<string, unknown> = {
      "/auth/login": { challenge_id: "a".repeat(64), expires_in: 300 },
      "/auth/verify": { access_token: "x", refresh_token: "x" },
      "/categories": [{ id: "mercado", label: "Mercado", group: "Alimentação", kind: "expense" }],
      "/movements/page": { items: [], next_cursor: null }, "/goals/page": { items: [], next_cursor: null },
      "/reports/weekly": { week_start: "2026-12-21", week_end: "2026-12-23", partial: true, income_cents: 0, expense_cents: 0,
        net_cents: 0, reserved_cents: 0, unreserved_flow_cents: 0, required_weekly_cents: 0, goal_gap_cents: 0,
        categories: [], budgets: [], goals: [], note: "" },
      "/accounts": [], "/budgets": [], "/imports": [], "/imports/jobs": [],
      "/advisor/suggestions": { results: [], push_ready: false, estimate_reference: "2026-11", sources: [] },
      "/advisor/preferences": { notifications_enabled: false },
      "/openfinance/status": { enabled: true, sandbox: true }, "/openfinance/items": [bank],
      "/openfinance/reviews": [{ id: "t1", reason: "duplicate", on_date: "2026-12-04", amount_cents: 4590, kind: "expense",
        merchant: "Loja", account: "Conta", actions: ["same", "separate"], candidate: null }],
      "/openfinance/connect-token": { token: "t", sandbox: true },
      "/imports/preview": preview, "/imports/p1/verify": checked, "/imports/p1/answers": { ...checked, questions: [] },
      "/imports/p1/confirm": { imported_count: 2 },
      ...extra,
    };
    const value = path in data ? data[path] : {};
    await route.fulfill({
      status: 200, contentType: "application/json", headers: { "Access-Control-Allow-Origin": "*" },
      body: JSON.stringify(value),
    });
  });
  await page.goto("/");
  await page.getByLabel("E-mail", { exact: true }).fill("a@example.com");
  await page.getByLabel("Senha", { exact: true }).fill("senha-de-teste");
  await page.getByRole("button", { name: "Continuar", exact: true }).click();
  await page.getByLabel("Código de 6 dígitos").fill("123456");
  await page.getByRole("button", { name: "Confirmar e entrar" }).click();
  await expect(page.getByText("Saldo disponível registrado")).toBeVisible();
  return { sent, answered: () => answered };
}

test("second reading asks the user before importing", async ({ page }, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const { sent } = await open(page);
  await page.getByRole("tab", { name: /Diário/ }).click();
  await page.getByRole("button", { name: /Importar extrato ou nota/ }).click();
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Selecionar extrato" }).click();
  await (await chooser).setFiles("tests/fixtures/statement.csv");
  await expect(page.getByText(/saldos do arquivo batem/)).toBeVisible();
  await expect(page.getByText("Falta uma resposta sua")).toBeVisible();
  const confirm = page.getByRole("button", { name: /Confirmar 1 movimentações/ });
  await expect(confirm).toBeDisabled();
  await page.screenshot({ path: info.outputPath("question.png"), fullPage: true });
  await page.getByRole("button", { name: "Salvar resposta" }).click();
  await expect(page.getByText("Falta uma resposta sua")).toBeHidden();
  expect(sent.find((s) => s.path.endsWith("/answers"))?.body).toEqual({
    question_id: "line-3", action: "accept", on_date: "2026-12-04", amount_cents: 4590, kind: "expense" });
  // The doubtful transfer can be recorded as ordinary spending.
  await page.getByRole("checkbox").nth(1).click();
  await page.getByRole("button", { name: "Não é entre minhas contas" }).click();
  await page.getByRole("button", { name: /Confirmar 2 movimentações/ }).click();
  await expect(page.getByText(/2 movimentações importadas/)).toBeVisible();
  expect(sent.find((s) => s.path.endsWith("/confirm"))?.body).toMatchObject({ links: [{ index: 1, as_regular: true }] });
});

test("camera shortcut sends a photo and lets the owner correct it", async ({ page }) => {
  const photo = { ...preview, ai: { status: "off" }, notes: {}, rows: [{ ...preview.rows[0], ocr_evidence: { page: 1, text: "VALOR TOTAL R$ 10,00", engine: "t" } }] };
  const { sent } = await open(page, { "/imports/preview": photo });
  await page.getByRole("button", { name: "Registrar lançamento" }).click();
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: /Fotografar nota/ }).first().click();
  await (await chooser).setFiles({ name: "nota.png", mimeType: "image/png", buffer: Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64") });
  await expect(page.getByText("Conferir 1 movimentações")).toBeVisible();
  const value = page.getByLabel(/Valor/).first();
  await expect(value).toHaveValue("10,00");
  await value.fill("12,00");
  await page.getByRole("button", { name: /Confirmar 1 movimentações/ }).click();
  await expect(page.getByText(/movimentações importadas/)).toBeVisible();
  expect(sent.find((s) => s.path.endsWith("/confirm"))?.body).toMatchObject({
    ocr_reviews: [{ index: 0, on_date: "2026-12-04", amount_cents: 1200, kind: "expense", corrected: true }] });
});

test("bank consent, doubts and disconnection", async ({ page }, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const { sent } = await open(page);
  await page.getByRole("tab", { name: /Diário/ }).click();
  await page.getByRole("button", { name: "Bancos conectados" }).click();
  await expect(page.getByText("Banco Teste", { exact: true })).toBeVisible();
  await page.screenshot({ path: info.outputPath("banks.png"), fullPage: true });
  await page.getByRole("button", { name: "É a mesma" }).click();
  await expect.poll(() => sent.find((s) => s.path === "/openfinance/reviews/t1")?.body).toEqual({ action: "same" });
  await page.getByRole("button", { name: "Conectar um banco" }).click();
  const go = page.getByRole("button", { name: "Continuar para o banco" });
  await expect(go).toBeDisabled();
  await page.getByRole("switch", { name: "Autorizo a leitura desses dados" }).click();
  await go.click();
  await expect.poll(() => sent.find((s) => s.path === "/openfinance/connect-token")?.body).toEqual({ accepted: true, return_to: "web" });
});

test("monthly report exports PDF and PNG", async ({ page }) => {
  await open(page, { "/reports/period": { start: "2026-12-01", end: "2026-12-23", days: 23, income_cents: 100000, expense_cents: 40000,
    net_cents: 60000, categories: [{ kind: "expense", category: "mercado", amount_cents: 40000 }],
    previous: { start: "2026-11-08", end: "2026-11-30", income_cents: 0, expense_cents: 0, net_cents: 0 } } });
  await page.getByRole("tab", { name: /Semana/ }).click();
  await page.getByRole("button", { name: "Este mês" }).click();
  await expect(page.getByText(/Mercado · R\$/)).toBeVisible();
  for (const [button, magic, name] of [["Exportar PDF", "%PDF-", ".pdf"], ["Exportar imagem PNG", "\x89PNG", ".png"]] as const) {
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: button, exact: true }).click();
    const file = await download;
    expect(file.suggestedFilename()).toBe("caderneta-2026-12-01-2026-12-23" + name);
    const chunks: Buffer[] = [];
    for await (const chunk of (await file.createReadStream())!) chunks.push(chunk as Buffer);
    expect(Buffer.concat(chunks).subarray(0, magic.length).toString("latin1")).toBe(magic);
  }
});

test("manual entry needs only value and category", async ({ page }, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const { sent } = await open(page);
  await page.getByRole("button", { name: "Registrar lançamento" }).click();
  await page.getByRole("button", { name: "Gasto", exact: true }).click();
  await page.getByLabel("Valor (R$)").fill("12,50");
  await page.getByRole("button", { name: "Mercado", exact: true }).click();
  await page.screenshot({ path: info.outputPath("entry.png") });
  await page.getByRole("button", { name: "Salvar lançamento" }).click();
  await expect.poll(() => sent.find((s) => s.path === "/entries")?.body).toMatchObject({ amount_cents: 1250, category: "mercado" });
});
