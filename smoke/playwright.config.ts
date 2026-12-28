import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  globalSetup: "./wait-for-api.ts",
  forbidOnly: !!process.env.CI,
  retries: 1, // 網路偶發問題重試一次；連續兩次都失敗才算壞掉
  fullyParallel: true,
  workers: 2,
  timeout: 60_000,
  expect: { timeout: 20_000 },
  reporter: process.env.CI ? [["list"], ["github"]] : "list",
  use: {
    ...devices["Desktop Chrome"],
    baseURL: process.env.SMOKE_WEB_URL || "https://flashtix-gamma.vercel.app",
    locale: "zh-TW",
    timezoneId: "Asia/Taipei",
    trace: "retain-on-failure",
  },
});
