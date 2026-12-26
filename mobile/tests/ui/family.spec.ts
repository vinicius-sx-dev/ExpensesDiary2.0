import { expect, Page, test } from "@playwright/test";

const week = { week_start: "2026-12-21", week_end: "2026-12-23", partial: true, income_cents: 0, expense_cents: 0, net_cents: 0, reserved_cents: 0,
  unreserved_flow_cents: 0, required_weekly_cents: 0, goal_gap_cents: 0, categories: [], budgets: [], goals: [], note: "" };
const adult = { state: "ok", minor: false, minors_available: true, guardian: null, invite: null };
const sees = ["Total que entrou e saiu no mês", "Nome e progresso dos objetivos"];
const blocked = ["Plano pago", "Comparação de empréstimos"];
const guardian = { name: "Rita", since: 1766490000, bank_allowed: false, sees, blocked, events: [{ at: 1766490000, action: "authorized" }] };
const minor = { minor_id: 9, name: "Leo", paused: false, bank_allowed: false, since: 1766490000,
  summary: { month: "2026-12", income_cents: 15000, expense_cents: 4000, available_cents: 11000, goals: [{ title: "Bicicleta", target_cents: 90000, saved_cents: 30000 }] } };
type Sent = { path: string; method: string; body: any };

/** `gate` returns the code that blocks every private route, as the server does. */
async function serve(page: Page, extra: Record<string, unknown>, gate: () => string = () => "") {
  const sent: Sent[] = [];
  await page.route("https://api.example.test/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const headers = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "*",
      "Access-Control-Expose-Headers": "X-Error-Code, Retry-After" };
    if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers });
    let body: unknown = null;
    try { body = request.postDataJSON(); } catch { body = null; }
    sent.push({ path, method: request.method(), body });
    const code = gate();
    if (code && !/^\/(auth|privacy|family)\//.test(path))
      return route.fulfill({ status: 403, headers: { ...headers, "X-Error-Code": code }, contentType: "application/json", body: '{"detail":"Bloqueado"}' });
    const data: Record<string, unknown> = {
      "/auth/login": { challenge_id: "a".repeat(64) }, "/auth/verify": { access_token: "x", refresh_token: "x" },
      "/categories": [], "/movements/page": { items: [], next_cursor: null }, "/goals/page": { items: [], next_cursor: null }, "/reports/weekly": week,
      "/accounts": [], "/budgets": [], "/imports": [], "/imports/jobs": [], "/openfinance/status": { enabled: true, allowed: true },
      "/openfinance/items": [], "/openfinance/reviews": [], "/advisor/preferences": { notifications_enabled: false },
      "/advisor/suggestions": { results: [], push_ready: false, estimate_reference: "2026-11", sources: [] },
      "/auth/me": { id: 1, name: "Ana", email: "a@example.com" }, "/auth/sessions": [], "/family/me": adult, "/family/minors": [], "/family/invitations": [],
      "/lessons/today": { id: "l", title: "A regra 50-30-20", text: "Metade para o necessário.", action: "Olhe a última semana.", source: "Banco Central" },
      "/news": { source: "Agência Brasil", results: [1, 2, 3, 4, 5].map((n) => ({ title: `Manchete ${n}`, url: `https://noticias.example/${n}`, section: "economia", published_at: 1766490000 })) },
      ...extra,
    };
    const value = typeof data[path] === "function" ? (data[path] as (sent: Sent[]) => unknown)(sent) : data[path];
    await route.fulfill({ status: 200, headers, contentType: "application/json", body: JSON.stringify(value ?? {}) });
  });
  return sent;
}
async function enter(page: Page) {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByLabel("E-mail", { exact: true }).fill("a@example.com");
  await page.getByLabel("Senha", { exact: true }).fill("senha-de-teste");
  await page.getByRole("button", { name: "Continuar", exact: true }).click();
  await page.getByLabel("Código de 6 dígitos").fill("123456");
  await page.getByRole("button", { name: "Confirmar e entrar" }).click();
}
const born = (years: number) => {
  const now = new Date();
  return `0101${now.getFullYear() - years}`;
};

test("signing up asks the birth date and, only for a teenager, the guardian", async ({ page }, info) => {
  const sent = await serve(page, {});
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Quero criar uma conta" }).click();
  await page.getByLabel("Seu nome").fill("Leo");
  await page.getByLabel("E-mail", { exact: true }).fill("leo@example.com");
  await page.getByLabel("Senha · mínimo 12 caracteres").fill("senha-de-teste-longa");
  const create = page.getByRole("button", { name: "Criar conta" });
  await create.click();
  await expect(page.getByRole("alert")).toContainText("data válida");
  const birth = page.getByLabel("Data de nascimento");
  await birth.fill(born(10));
  await expect(page.getByText(/ainda não aceita contas de menores de 12/)).toBeVisible();
  await birth.fill(born(30));
  await expect(page.getByLabel("E-mail do seu responsável")).toBeHidden();
  await birth.fill(born(15));
  await create.click();
  await expect(page.getByRole("alert")).toContainText("Informe o e-mail do seu responsável");
  await page.getByLabel("E-mail do seu responsável").fill("rita@example.com");
  await page.screenshot({ path: info.outputPath("signup.png"), fullPage: true });
  await create.click();
  await expect(page.getByText(/avisamos seu responsável/)).toBeVisible();
  const body = sent.find((s) => s.path === "/auth/register")!.body;
  expect(body).toMatchObject({ guardian_email: "rita@example.com" });
  expect(body.birth_date).toMatch(/^\d{4}-01-01$/);
  expect(body).not.toHaveProperty("store_upper_age");
});

test("an account without authorization shows only the way out", async ({ page }, info) => {
  let gate = "guardian_required";
  const sent = await serve(page, {
    "/family/me": () => ({ ...adult, state: gate || "ok", minor: true, invite: { email: "ri••@example.com", expires_at: 1767000000 }, guardian: gate ? null : guardian }),
    "/family/invite": { sent: true },
  }, () => gate);
  await enter(page);
  await expect(page.getByRole("heading", { name: "Falta seu responsável autorizar" })).toBeVisible();
  await expect(page.getByRole("tab")).toHaveCount(0);
  await page.screenshot({ path: info.outputPath("waiting.png"), fullPage: true });
  await page.getByRole("button", { name: "Reenviar ou trocar o e-mail" }).click();
  await page.getByLabel("E-mail do seu responsável").fill("rita@example.com");
  await page.getByRole("button", { name: "Enviar pedido" }).click();
  await expect(page.getByText("Pedido enviado.")).toBeVisible();
  expect(sent.find((s) => s.path === "/family/invite")!.body).toEqual({ guardian_email: "rita@example.com" });
  // Leaving, copying and erasing never depend on the guardian.
  await page.getByRole("button", { name: "Sair, copiar ou apagar meus dados" }).click();
  await expect(page.getByRole("button", { name: "Exportar arquivo pessoal completo" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Solicitar exclusão da conta" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Exportar CSV" })).toBeHidden();
  await page.getByRole("button", { name: "Fechar formulário" }).click();
  gate = "";
  await page.getByRole("button", { name: "Verificar de novo" }).click();
  await expect(page.getByText("Saldo disponível registrado")).toBeVisible();
});

test("an older account informs the birth date once; a pause closes the app at once", async ({ page }) => {
  let gate = "birth_required";
  const sent = await serve(page, {
    "/family/me": () => ({ ...adult, state: gate || "ok", minor: gate === "account_paused", guardian: gate === "account_paused" ? guardian : null }),
    "/family/birth": () => { gate = ""; return {}; },
  }, () => gate);
  await enter(page);
  await page.getByLabel("Data de nascimento").fill(born(30));
  await page.getByRole("button", { name: "Continuar", exact: true }).click();
  await expect(page.getByText("Saldo disponível registrado")).toBeVisible();
  expect(Object.keys(sent.find((s) => s.path === "/family/birth")!.body)).toEqual(["birth_date"]);
  gate = "account_paused";
  // Any answer of the server closes the app. It may come from the visit to another tab or, before
  // the click, from that tab being prepared: then there is nothing left to click.
  await page.getByRole("tab", { name: /Dicas/ }).click({ timeout: 5000 }).catch(() => {});
  await expect(page.getByRole("heading", { name: "Sua conta está em pausa" })).toBeVisible();
  await expect(page.getByText(/Rita pausou sua conta/)).toBeVisible();
});

test("the guardian reads, authorizes and controls", async ({ page }, info) => {
  const sent = await serve(page, {
    "/family/invitations": (all: Sent[]) => all.some((s) => s.path.endsWith("/accept")) ? [] :
      [{ minor_id: 9, name: "Leo", age: 15, sees, blocked, version: "2026-12" }],
    "/family/minors": (all: Sent[]) => all.some((s) => s.path.endsWith("/accept")) ?
      [{ ...minor, paused: all.some((s) => s.method === "PATCH") }] : [],
  });
  await enter(page);
  await page.getByRole("button", { name: "Configurações" }).click();
  await expect(page.getByText(/Leo, 15 anos, pede sua autorização/)).toBeVisible();
  await page.getByRole("button", { name: "Analisar pedido" }).click();
  const go = page.getByRole("button", { name: "Autorizar conta" });
  await expect(go).toBeDisabled();
  await page.getByLabel("Seu nome completo, como no CPF").fill("Rita de Souza");
  await page.getByLabel("Seu CPF").click();
  await page.keyboard.type("52998224725", { delay: 30 });
  await expect(page.getByLabel("Seu CPF")).toHaveValue("529.982.247-25");
  await page.getByRole("button", { name: "Mãe" }).click();
  await page.getByRole("switch", { name: /Declaro que sou responsável legal/ }).click();
  await page.getByLabel("Sua senha da Caderneta").fill("senha-de-teste-longa");
  await expect(go).toBeDisabled();
  await page.getByRole("switch", { name: /Autorizo o uso dos dados/ }).click();
  await page.screenshot({ path: info.outputPath("accept.png"), fullPage: true });
  await go.click();
  await expect(page.getByText(/entrou R\$\s150,00 e saiu R\$\s40,00/)).toBeVisible();
  expect(sent.find((s) => s.path.endsWith("/accept"))!.body).toEqual({ password: "senha-de-teste-longa", legal_name: "Rita de Souza", cpf: "529.982.247-25",
    relationship: "mae", is_guardian: true, accepts_data_use: true, version: "2026-12", bank_allowed: false });
  await page.getByRole("switch", { name: "Pausar a conta de Leo" }).click();
  await expect(page.getByRole("switch", { name: "Pausar a conta de Leo" })).toBeChecked();
  expect(sent.find((s) => s.method === "PATCH")!.body).toEqual({ paused: true });
});

test("a teenager knows who follows and is not offered what is blocked", async ({ page }) => {
  await serve(page, { "/family/me": { ...adult, minor: true, guardian }, "/openfinance/status": { enabled: true, allowed: false } });
  await enter(page);
  await page.getByRole("button", { name: "Configurações" }).click();
  await expect(page.getByText("Rita acompanha sua conta")).toBeVisible();
  await expect(page.getByText(/Autorizou sua conta/)).toBeVisible();
  await page.getByRole("button", { name: "Fechar formulário" }).click();
  await page.getByRole("tab", { name: /Diário/ }).click();
  await page.getByRole("button", { name: "Bancos conectados" }).click();
  await expect(page.getByText(/responsável precisa liberar/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Conectar um banco" })).toHaveCount(0);
  await page.getByRole("tab", { name: /Dicas/ }).click();
  await expect(page.getByRole("button", { name: "Ativar notificações" })).toBeVisible();
  await expect(page.getByText(/empréstimo/i).locator("visible=true")).toHaveCount(0);
  await page.getByRole("tab", { name: /Semana/ }).click();
  await expect(page.getByRole("button", { name: /comentários à IA/ })).toHaveCount(0);
});

test("one lesson per day and five headlines, loaded only when opened", async ({ page }, info) => {
  const sent = await serve(page, {});
  await enter(page);
  await expect(page.getByRole("heading", { name: "A regra 50-30-20" })).toBeVisible();
  await page.waitForTimeout(400);
  expect(sent.some((s) => s.path === "/news")).toBe(false);
  await page.getByRole("button", { name: "Notícias de economia" }).click();
  await expect(page.getByRole("link")).toHaveCount(5);
  await page.screenshot({ path: info.outputPath("news.png"), fullPage: true });
  await page.context().route("https://noticias.example/**", (route) => route.fulfill({ body: "ok" }));
  const popup = page.waitForEvent("popup");
  await page.getByRole("link", { name: /Manchete 2/ }).click();
  expect((await popup).url()).toBe("https://noticias.example/2");
});
