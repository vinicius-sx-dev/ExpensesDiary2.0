import { readFile } from "node:fs/promises";
import { test, expect } from "@playwright/test";

test("register, import, save, withdraw, and export with actual SMTP, API and MySQL", async ({ page }, info) => {
  await page.setViewportSize({ width: 390, height: 900 });
  page.on("dialog", (dialog) => dialog.dismiss());
  await page.goto("/");
  const button = (name: string | RegExp) => page.getByRole("button", { name, exact: typeof name === "string" });
  const tab = (name: string) => page.getByRole("tab", { name: new RegExp(name) });
  await button("Quero criar uma conta").click();
  await page.getByLabel("Seu nome").fill("Conta de teste");
  await page.getByLabel("E-mail", { exact: true }).fill("mvp-e2e@example.com");
  await page.getByLabel("Senha · mínimo 12 caracteres").fill("synthetic-only password");
  await button("Criar conta").click();
  await expect(button("Continuar")).toBeVisible();
  await page.getByLabel("Senha", { exact: true }).fill("synthetic-only password");
  await button("Continuar").click();
  const otp = await readFile(process.env.MVP_E2E_MAILBOX!, "utf8").catch(async () => {
    await expect(page.getByLabel("Código de 6 dígitos")).toBeVisible();
    return readFile(process.env.MVP_E2E_MAILBOX!, "utf8");
  });
  await page.getByLabel("Código de 6 dígitos").fill(otp);
  await button("Confirmar e entrar").click();
  await expect(tab("Hoje")).toBeVisible();

  await tab("Diário").click();
  await page.getByRole("radio", { name: /Outra instituição/ }).click();
  const picker = page.waitForEvent("filechooser");
  await button("Selecionar extrato").click();
  await (await picker).setFiles("tests/fixtures/statement.csv");
  await expect(page.getByText("Conferir 2 movimentações")).toBeVisible();
  await button("Confirmar 2 movimentações").click();
  await expect(page.getByText(/2 movimentações importadas/)).toBeVisible();

  await tab("Planos").click();
  await button("＋ Objetivo").click();
  await button("Reserva de emergência").click();
  await button("Continuar").click();
  await button("Revisar objetivo").click();
  await button("Salvar objetivo").click();
  await expect(page.getByText(/Em planejamento/)).toBeVisible();
  await button("Registrar aporte").click();
  await page.getByLabel("Valor (R$)", { exact: true }).fill("30,00");
  await button("Registrar aporte").last().click();
  await expect(page.getByText(/30,00 reservados/)).toBeVisible();
  await button("Resgatar").click();
  await page.getByLabel("Valor (R$)", { exact: true }).fill("10,00");
  await button("Confirmar resgate").click();
  await expect(page.getByText(/20,00 reservados/)).toBeVisible();
  await page.screenshot({ path: info.outputPath("goal.png"), fullPage: true });

  await tab("Diário").click();
  await expect(page.getByText("Resgate de objetivo")).toBeVisible();
  await tab("Semana").click();
  const pdf = page.waitForEvent("download");
  await button("Exportar PDF do relatório exibido").click();
  const result = await pdf;
  expect(result.suggestedFilename()).toMatch(/^expenses-diary-.*\.pdf$/);
  const pdfPath = info.outputPath("report.pdf");
  await result.saveAs(pdfPath);
  const report = await readFile(pdfPath);
  expect(report.subarray(0, 5).toString()).toBe("%PDF-");
  expect(report.length).toBeGreaterThan(1000);
  await button("Sair").click();
  await expect(button("Continuar")).toBeVisible();
});
