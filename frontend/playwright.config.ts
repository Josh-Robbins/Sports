import { defineConfig } from "@playwright/test"

export default defineConfig({
  testDir: "./tests",
  testMatch: "**/*.spec.ts",
  timeout: 30_000,
  expect: { timeout: 10_000 },
  reporter: "list",
  webServer: {
    command: "node ../scripts/e2e-server.mjs",
    url: "http://127.0.0.1:18080/readyz",
    reuseExistingServer: false,
    timeout: 120_000
  },
  use: {
    baseURL: "http://127.0.0.1:18080",
    trace: "off"
  }
})
