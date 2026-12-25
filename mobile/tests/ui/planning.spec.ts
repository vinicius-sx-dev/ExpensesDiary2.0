import { expect, Page, test } from "@playwright/test";

const iso = (days: number) => {
  const now = new Date(Date.now() - 3 * 3_600_000);
  return new Date(now.getTime() + days * 86_400_000).toISOString().slice(0, 10);
};
const money = (text: string) => new RegExp(text.replace("$ ", "\\$\\s"));
const outlook = {
  as_of: iso(0), until: iso(10), days: 11, basis: "income", available_cents: 100000, bills_cents: 12000, bills_count: 1, overdue_count: 0,
  goals_cents: 10000, spent_today_cents: 2000, daily_cents: 7272, today_left_cents: 5272, tomorrow_cents: 7800, short_cents: 0,
  income: { item_id: 1, title: "Salário", due_on: iso(11), amount_cents: 420000, late: false }, expected_cents: 0, expected_daily_cents: null,
  after_income: { from: iso(11), until: iso(41), amount_cents: 420000, daily_cents: 13161 },
  pace: { daily_cents: 9000, ends_cents: -21000, window_days: 28, runs_out_on: iso(8) },
  steps: { income: true, bills: true, goal: false, entries: true }, guide_hidden: false,
};
const bill = { item_id: 7, due_on: iso(1), title: "Internet", kind: "expense", category: "internet", amount_cents: 12000, cadence: "monthly",
  installment: null, installments: null, status: "open", automatic: false, entry_id: null, paid_cents: null, paid_on: null };
const report = { week_start: iso(-3), week_end: iso(0), partial: true, income_cents: 0, expense_cents: 2000, net_cents: -2000, available_cents: 100000,
  reserved_cents: 0, reserved_total_cents: 0, unreserved_flow_cents: 100000, required_weekly_cents: 0, goal_gap_cents: 0, categories: [], budgets: [], goals: [], note: "" };

async function open(page: Page, extra: Record<string, unknown> = {}) {
  const sent: { path: string; method: string; body: unknown }[] = [];
  await page.route("https://api.example.test/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    let body: unknown = null;
    try { body = request.postDataJSON(); } catch { body = null; }
    if (request.method() !== "OPTIONS") sent.push({ path, method: request.method(), body });
    const data: Record<string, unknown> = {
      "/auth/login": { challenge_id: "a".repeat(64) }, "/auth/verify": { access_token: "x", refresh_token: "x" },
      "/categories": [{ id: "internet", label: "Internet", group: "Moradia", kind: "expense" }, { id: "salario", label: "Salário", group: "Receitas", kind: "income" }],
      "/movements/page": { items: [], next_cursor: null }, "/goals/page": { items: [], next_cursor: null }, "/reports/weekly": report,
      "/accounts": [], "/budgets": [], "/imports": [], "/imports/jobs": [], "/openfinance/status": { enabled: false }, "/openfinance/items": [], "/openfinance/reviews": [],
      "/advisor/suggestions": { results: [], push_ready: false, estimate_reference: "2026-11", sources: [] }, "/advisor/preferences": { notifications_enabled: false },
      "/outlook": outlook, "/planned/calendar": { today: iso(0), push_ready: false, results: [bill] },
      "/planned": request.method() === "GET" ? [{ id: 7, request_id: "r", kind: "expense", title: "Internet", category: "internet", amount_cents: 12000, cadence: "monthly", first_due: iso(1), installments: null, installment_from: 1 }] : { id: 8 },
      "/planned/suggestions": { results: [{ title: "Netflix", kind: "expense", category: "streaming", cadence: "monthly", amount_cents: 5590, first_due: iso(5), occurrences: 4 }] },
      "/auth/me": { name: "Ana", email: "a@example.com" }, "/auth/sessions": [], ...extra,
    };
    await route.fulfill({ status: 200, contentType: "application/json", headers: { "Access-Control-Allow-Origin": "*" }, body: JSON.stringify(data[path] ?? {}) });
  });
  await page.goto("/");
  await page.getByLabel("E-mail", { exact: true }).fill("a@example.com");
  await page.getByLabel("Senha", { exact: true }).fill("senha-de-teste");
  await page.getByRole("button", { name: "Continuar", exact: true }).click();
  await page.getByLabel("Código de 6 dígitos").fill("123456");
  await page.getByRole("button", { name: "Confirmar e entrar" }).click();
  await expect(page.getByText("Saldo disponível registrado")).toBeVisible();
  return sent;
}

test("the first number is what can be spent today and the sum is shown on request", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page);
  await expect(page.getByText("Você pode gastar hoje")).toBeVisible();
  await expect(page.getByText(money("R$ 52,72"))).toBeVisible();
  await expect(page.getByText(/Contando salário de R\$\s4\.200,00 previsto/)).toBeVisible();
  await expect(page.getByText(/o dinheiro acaba em/)).toBeVisible();
  await page.getByRole("button", { name: "Como chegamos nesse valor" }).click();
  await expect(page.getByLabel(/^Contas até .* \(1\): − R\$\s120,00$/)).toBeVisible();
  await expect(page.getByLabel(/^Valor por dia: R\$\s72,72$/)).toBeVisible();
});

test("each situation has its own sentence", async ({ page }) => {
  await open(page, { "/outlook": { ...outlook, today_left_cents: -3000 } });
  await expect(page.getByText("Hoje você passou do valor em")).toBeVisible();
  await page.unrouteAll();
  await open(page, { "/outlook": { ...outlook, short_cents: 70000, daily_cents: 0, today_left_cents: 0, income: null, after_income: null, pace: null, basis: "month" } });
  await expect(page.getByText(/Falta para as contas até/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Informar quando recebo" }).first()).toBeVisible();
});

test("hiding covers every amount on every tab and shows them again", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page);
  await page.getByRole("button", { name: "Esconder valores" }).click();
  await expect(page.getByRole("button", { name: "Mostrar valores" })).toBeVisible();
  for (const name of ["Diário", "Planos", "Semana", "Dicas", "Hoje"]) {
    await page.getByRole("tab", { name: new RegExp(name) }).click();
    await page.waitForTimeout(500);
    const seen = await page.evaluate(() => {
      const labels = [...document.querySelectorAll("[aria-label]")].map((e) => e.getAttribute("aria-label"));
      return (document.body.innerText + labels.join(" ")).match(/R\$\s\d[\d.,]*/g);
    });
    expect(seen, name).toBeNull();
  }
  await page.getByRole("button", { name: "Mostrar valores" }).click();
  await expect(page.getByText(money("R$ 52,72"))).toBeVisible();
});

test("a bill is created, paid and suggested without losing the place", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const sent = await open(page);
  await page.getByRole("tab", { name: /Planos/ }).click();
  await page.getByRole("button", { name: /^Internet, pagar/ }).click();
  await page.getByRole("button", { name: "Paguei" }).click();
  await page.getByLabel("Valor pago (R$)").fill("119,90");
  await page.getByRole("button", { name: "Registrar pagamento" }).click();
  await expect(page.getByText("Conta paga")).toBeVisible();
  expect(sent.find((s) => s.path === "/planned/7/settle")?.body).toMatchObject({ due_on: iso(1), status: "paid", entry: { amount_cents: 11990, on_date: iso(0) } });

  await page.getByRole("button", { name: "Conta", exact: true }).click();
  await page.getByRole("button", { name: "Salvar conta" }).click();
  await expect(page.getByText("Dê um nome para a conta.")).toBeVisible();
  await page.getByLabel("Nome", { exact: true }).fill("Geladeira");
  await page.getByLabel("Valor (R$)").fill("250");
  await page.getByLabel("Dia do mês").fill("12");
  await page.getByRole("button", { name: "Internet", exact: true }).click();
  await page.getByRole("button", { name: "É parcelado" }).click();
  await page.getByLabel("Total de parcelas").fill("10");
  await page.getByLabel("Número da próxima parcela").fill("3");
  await page.getByRole("button", { name: "Salvar conta" }).click();
  await expect(page.getByText("Conta salva")).toBeVisible();
  const created = sent.find((s) => s.path === "/planned" && s.method === "POST")?.body as Record<string, unknown>;
  expect(created).toMatchObject({ title: "Geladeira", amount_cents: 25000, cadence: "monthly", installments: 10, installment_from: 3 });
  expect(String(created.first_due)).toMatch(/-12$/);

  await page.getByRole("button", { name: "Adicionar Netflix" }).click();
  await expect(page.getByLabel("Nome", { exact: true })).toHaveValue("Netflix");
  await expect(page.getByLabel("Valor (R$)")).toHaveValue("55,90");
});

test("first steps follow real data and can be dismissed", async ({ page }) => {
  const sent = await open(page, { "/outlook": { ...outlook, income: null, after_income: null, steps: { income: false, bills: false, goal: false, entries: false } } });
  await expect(page.getByText("0 de 4 prontos. Faça na ordem que quiser.")).toBeVisible();
  await expect(page.getByText("Você pode gastar hoje")).toBeHidden();
  await page.getByRole("button", { name: "Diga quando você recebe" }).click();
  await expect(page.getByLabel("Nome", { exact: true })).toHaveValue("Salário");
  await page.getByRole("button", { name: "Fechar formulário" }).click();
  await page.getByRole("button", { name: "Não mostrar mais" }).click();
  await expect(page.getByText("Primeiros passos", { exact: true })).toBeHidden();
  await expect.poll(() => sent.find((s) => s.method === "PUT")?.body).toMatchObject({ guide_hidden: true });
});

test("dark theme follows the phone, can be chosen and stays readable", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page);
  const luminance = `(c) => { const [r, g, b] = c.match(/[\\d.]+/g).map(Number).map((v) => v / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b; }`;
  for (const name of ["Hoje", "Diário", "Planos", "Semana", "Dicas"]) {
    await page.getByRole("tab", { name: new RegExp(name) }).click();
    await page.waitForTimeout(500);
    const weak = await page.evaluate(`(() => { const lum = ${luminance}; const out = [];
      for (const e of document.querySelectorAll("div,span,h1,h2,h3,input")) {
        const own = [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim()); if (!own || !e.offsetParent) continue;
        let p = e, back = null, photo = false;
        while (p) { if (p.querySelector(":scope > div > img, :scope > img")) photo = true; const s = getComputedStyle(p); if (!/rgba\\(0, 0, 0, 0\\)/.test(s.backgroundColor)) { back = s.backgroundColor; break; } p = p.parentElement; }
        if (!back || photo || /rgba/.test(back)) continue;
        const [a, b] = [lum(getComputedStyle(e).color), lum(back)].sort((x, y) => y - x); const ratio = (a + 0.05) / (b + 0.05);
        if (ratio < 4.5) out.push(e.textContent.slice(0, 40) + " " + ratio.toFixed(2)); }
      return out; })()`);
    expect(weak, name).toEqual([]);
  }
  await page.getByRole("button", { name: "Configurações" }).click();
  await page.getByRole("button", { name: "Claro", exact: true }).click();
  await page.getByRole("button", { name: "Fechar formulário" }).click();
  const paper = () => page.evaluate(() => [...document.querySelectorAll("div")].map((e) => getComputedStyle(e).backgroundColor).find((c) => c !== "rgba(0, 0, 0, 0)"));
  expect(await paper()).toBe("rgb(246, 247, 240)");
});
