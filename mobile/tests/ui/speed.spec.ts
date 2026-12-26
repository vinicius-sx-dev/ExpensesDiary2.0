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
  "/outlook": { steps: { income: true, bills: true, goal: true, entries: false }, guide_hidden: true },
  "/planned": [], "/planned/calendar": { today: "2026-12-23", push_ready: false, results: [] }, "/planned/suggestions": { results: [] },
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
  await page.getByRole("button", { name: "Registrar lançamento" }).click();
  await page.getByRole("button", { name: "Gasto", exact: true }).click();
  await page.getByLabel("Valor (R$)").fill("12,50");
  await page.getByRole("button", { name: "Categoria 1", exact: true }).click();
  await page.getByRole("button", { name: "Salvar lançamento" }).click();
  await page.waitForTimeout(800);
  const reads = sent.slice(before).filter((r) => r.startsWith("GET"));
  console.log("SPEED " + JSON.stringify({ login, first, again, nodes, reads }));
  // Budgets, not records: far above today's numbers, far below the old ones in requests.
  // Eleven since the lesson of the day; they run side by side.
  expect(login).toBeLessThanOrEqual(11);
  expect(again.map((v) => v.requests)).toEqual([0, 0, 0, 0, 0]);
  expect(Math.max(...again.map((v) => v.ms))).toBeLessThan(250);
  expect(reads.sort()).toEqual(["GET /accounts", "GET /movements/page", "GET /outlook", "GET /reports/weekly"]);
});

test("a form closes as soon as the server accepts, even when the update is slow", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const sent = await open(page);
  await page.route("https://api.example.test/reports/weekly", async (route) => {
    await new Promise((r) => setTimeout(r, 4000));
    await route.fulfill({ status: 200, contentType: "application/json", headers: { "Access-Control-Allow-Origin": "*" }, body: JSON.stringify(report) });
  });
  await page.getByRole("button", { name: "Registrar lançamento" }).click();
  await page.getByRole("button", { name: "Gasto", exact: true }).click();
  await page.getByLabel("Valor (R$)").fill("12,50");
  await page.getByRole("button", { name: "Categoria 1", exact: true }).click();
  await page.getByRole("button", { name: "Salvar lançamento" }).click();
  await expect(page.getByText("Lançamento salvo")).toBeVisible({ timeout: 1500 });
  await expect(page.getByRole("button", { name: "Salvar lançamento" })).toBeHidden({ timeout: 1500 });
  expect(sent).toContain("POST /entries");
});

test("every touch target answers the finger", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page);
  const scale = (element: Element) => new DOMMatrix(getComputedStyle(element).transform).a;
  for (const target of [
    page.getByRole("button", { name: "Registrar lançamento" }),
    page.getByRole("tab", { name: /Planos/ }),
    page.getByRole("button", { name: "Configurações" }),
  ]) {
    await target.hover();
    await page.mouse.down();
    await expect.poll(() => target.evaluate(scale)).toBeLessThan(0.97);
    await page.mouse.move(5, 300);
    await page.mouse.up();
    await expect.poll(() => target.evaluate(scale)).toBe(1);
  }
});

test("reduced motion removes slides and shrinking, not the answer", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page);
  const target = page.getByRole("tab", { name: /Planos/ });
  await target.hover();
  await page.mouse.down();
  await expect.poll(() => target.evaluate((e) => Number(getComputedStyle(e).opacity))).toBeLessThan(0.9);
  expect(await target.evaluate((e) => new DOMMatrix(getComputedStyle(e).transform).a)).toBe(1);
  await page.mouse.up();
  await expect(page.getByText("Planos que crescem")).toBeVisible();
});

test("scroll position and typed text survive a visit to another tab", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page);
  await page.getByRole("tab", { name: /Diário/ }).click();
  await page.getByLabel("Buscar no histórico").fill("Compra");
  await page.getByRole("tab", { name: /Hoje/ }).click();
  await expect(page.getByText("Saldo disponível registrado")).toBeVisible();
  await page.getByRole("tab", { name: /Diário/ }).click();
  await expect(page.getByLabel("Buscar no histórico")).toHaveValue("Compra");
});

test("every control has a name and a comfortable size", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 780 });
  await open(page);
  for (const name of ["Hoje", "Diário", "Planos", "Semana", "Dicas"]) {
    await page.getByRole("tab", { name: new RegExp(name) }).click();
    await page.waitForTimeout(400);
    const problems = await page.evaluate(() => [...document.querySelectorAll<HTMLElement>("[role=button],[role=tab],[role=radio],button")]
      .filter((e) => e.offsetParent)
      .flatMap((e) => {
        const box = e.getBoundingClientRect();
        const label = (e.getAttribute("aria-label") || e.innerText).trim();
        return [!label && "sem nome", (box.width < 44 || box.height < 43.5) && `pequeno: ${label} ${box.width}x${box.height}`].filter(Boolean);
      }));
    expect(problems, name).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(false);
  }
});
