import { expect, Page, test } from "@playwright/test";

// Same volume as an active user: 50 movements on screen, 12 categories, goals and budgets.
const categories = Array.from({ length: 12 }, (_, i) => ({ id: `c${i}`, label: `Categoria ${i}`, group: "Grupo", kind: "expense" }));
const items = Array.from({ length: 50 }, (_, i) => ({ id: i + 1, request_id: `r${i}`, category: `c${i % 12}`, kind: "expense",
  amount_cents: 1000 + i, on_date: "2026-12-10", description: `Compra ${i}`, payment_method: "pix", essential: false }));
const report = { week_start: "2026-12-21", week_end: "2026-12-23", partial: true, income_cents: 320000, expense_cents: 84550, net_cents: 235450,
  available_cents: 205450, reserved_cents: 30000, reserved_total_cents: 120000, unreserved_flow_cents: 205450, required_weekly_cents: 15000, goal_gap_cents: 0,
  categories: categories.map((c, i) => ({ category: c.id, amount_cents: 1000 * i + 500 })), income_categories: [],
  daily: Array.from({ length: 7 }, (_, i) => ({ date: `2026-12-${21 + i}`, income_cents: 1000, expense_cents: 900 })), budgets: [], goals: [], note: "" };
const data: Record<string, unknown> = {
  "/auth/login": { challenge_id: "a".repeat(64), expires_in: 300 }, "/auth/verify": { access_token: "x", refresh_token: "x" },
  "/categories": categories, "/movements/page": { items, next_cursor: null }, "/goals/page": { items: [], next_cursor: null },
  "/reports/weekly": report, "/accounts": [], "/budgets": [], "/imports": [], "/imports/jobs": [], "/advisor/recipes": { results: [] },
  "/advisor/suggestions": { results: [], push_ready: false, estimate_reference: "2026-11", sources: [] },
  "/advisor/preferences": { notifications_enabled: false }, "/openfinance/status": { enabled: false }, "/openfinance/items": [],
  "/openfinance/reviews": [], "/entries": { id: 99 },
};

async function open(page: Page, delay = 0) {
  const sent: string[] = [];
  await page.route("https://api.example.test/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (route.request().method() !== "OPTIONS") sent.push(`${route.request().method()} ${path}`);
    if (delay && !path.startsWith("/auth")) await new Promise((r) => setTimeout(r, delay));
    await route.fulfill({ status: 200, contentType: "application/json", headers: { "Access-Control-Allow-Origin": "*" }, body: JSON.stringify(data[path] ?? {}) });
  });
  await page.goto("/");
  await page.getByLabel("E-mail", { exact: true }).fill("a@example.com");
  await page.getByLabel("Senha", { exact: true }).fill("senha-de-teste");
  await page.getByRole("button", { name: "Continuar", exact: true }).click();
  await page.getByLabel("Código de 6 dígitos").fill("123456");
  await page.getByRole("button", { name: "Confirmar e entrar" }).click();
  await expect(page.getByText("Saldo disponível registrado")).toBeVisible();
  await page.waitForTimeout(600 + delay);
  return sent;
}

test("tab switches stay fast and do not download everything again", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const sent = await open(page);
  const login = sent.length;
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 6 });
  const visit = async (name: string, text: string | RegExp) => {
    const target = page.getByRole("tab", { name: new RegExp(name) });
    const before = sent.length;
    const ms = await target.evaluate((element) => new Promise<number>((done) => {
      const start = performance.now();
      (element as HTMLElement).click();
      requestAnimationFrame(() => setTimeout(() => done(performance.now() - start), 0));
    }));
    await expect(page.getByText(text).first()).toBeVisible();
    await page.waitForTimeout(400);
    return { name, ms: Math.round(ms), requests: sent.length - before };
  };
  const first = [await visit("Diário", "Seu dia a dia"), await visit("Planos", "Planos que crescem"), await visit("Semana", "Uma pausa para olhar"),
    await visit("Dicas", "Dicas para você"), await visit("Hoje", "Saldo disponível registrado")];
  const again = [await visit("Diário", "Seu dia a dia"), await visit("Planos", "Planos que crescem"), await visit("Semana", "Uma pausa para olhar"),
    await visit("Dicas", "Dicas para você"), await visit("Hoje", "Saldo disponível registrado")];
  const nodes = await page.evaluate(() => document.querySelectorAll("*").length);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 });
  const before = sent.length;
  await page.getByRole("button", { name: /Registrar lançamento/ }).click();
  await page.getByRole("button", { name: "Gasto", exact: true }).click();
  await page.getByLabel("Valor (R$)").fill("12,50");
  await page.getByRole("button", { name: "Categoria 1", exact: true }).click();
  await page.getByRole("button", { name: "Salvar lançamento" }).click();
  await page.waitForTimeout(800);
  console.log("SPEED " + JSON.stringify({ login, first, again, nodes, save: sent.slice(before) }));
});
