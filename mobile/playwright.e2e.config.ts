import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/e2e",
  outputDir: "./test-results-e2e",
  timeout: 90000,
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:8081",
    launchOptions: {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH,
      args: [`--ignore-certificate-errors-spki-list=${process.env.MVP_E2E_SPKI}`],
    },
    trace: "off",
  },
  webServer: {
    command: "python3 -m http.server 8081 --directory dist-e2e --bind 127.0.0.1",
    url: "http://127.0.0.1:8081",
    reuseExistingServer: false,
  },
});
