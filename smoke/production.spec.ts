// 正式環境的 smoke test：只讀取公開頁面與公開 API，不登入、不下單、不跑搶票模擬或壓力測試。
import { expect, test as base, type Page } from "@playwright/test";
import { API_URL } from "./env";

type EventItem = { id: number; title: string };
type TicketType = { name: string; total_quantity: number };

/** 每個頁面測試都會：擋下所有寫入請求，並在結束時確認沒有 console error、未捕捉的例外或失敗的請求。 */
const test = base.extend<{ guard: void }>({
  guard: [
    async ({ page }, use) => {
      const problems: string[] = [];
      await page.route("**/*", (route) => {
        const req = route.request();
        if (["GET", "HEAD", "OPTIONS"].includes(req.method())) return route.continue();
        problems.push(`blocked write: ${req.method()} ${req.url()}`);
        return route.abort();
      });
      page.on("console", (msg) => {
        if (msg.type() === "error") problems.push(`console: ${msg.text()} (${msg.location().url})`);
      });
      page.on("pageerror", (err) => problems.push(`uncaught: ${err.message}`));
      page.on("response", (res) => {
        if (res.status() >= 400) problems.push(`HTTP ${res.status()} ${res.url()}`);
      });
      await use();
      expect(problems).toEqual([]);
    },
    { auto: true },
  ],
});

async function open(page: Page, path: string) {
  const res = await page.goto(path);
  expect(res?.status()).toBe(200);
}

async function expectLoaded(page: Page) {
  await expect(page.getByText(/正在準備活動資料|載入中|目前無法載入/)).toHaveCount(0);
}

test("API: health, database and public events respond", async ({ request }) => {
  const health = await request.get(`${API_URL}/health`);
  expect(health.status()).toBe(200);
  expect(await health.json()).toEqual({ status: "ok" });

  const db = await request.get(`${API_URL}/health/db`);
  expect(db.status()).toBe(200);
  expect(await db.json()).toMatchObject({ status: "ok" });

  const events = await request.get(`${API_URL}/api/v1/events`);
  expect(events.status()).toBe(200);
  expect(((await events.json()) as EventItem[]).length).toBeGreaterThan(0);
});

for (const name of ["home", "event"]) {
  test(`${name} page shows live event and ticket data`, async ({ page, request }) => {
    const [event] = (await (await request.get(`${API_URL}/api/v1/events`)).json()) as EventItem[];
    const ticketTypes = (await (
      await request.get(`${API_URL}/api/v1/events/${event.id}/ticket-types`)
    ).json()) as TicketType[];
    expect(ticketTypes.length).toBeGreaterThan(0);

    await open(page, name === "home" ? "/" : `/events/${event.id}`);
    await expect(page.getByRole("heading", { level: 1, name: event.title })).toBeVisible();
    for (const tt of ticketTypes) {
      await expect(page.getByText(tt.name, { exact: true }).first()).toBeVisible();
      await expect(page.getByText(new RegExp(`剩餘\\s*\\d+\\s*/\\s*${tt.total_quantity}`)).first()).toBeVisible();
    }
    await expectLoaded(page);
  });
}

test("how-it-works page renders", async ({ page }) => {
  await open(page, "/how-it-works");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("搶票系統");
  await expect(page.getByRole("heading", { name: "不會超賣" })).toBeVisible();
});

test("login page renders the form", async ({ page }) => {
  await open(page, "/login");
  await expect(page.getByRole("heading", { name: "登入 FlashTix" })).toBeVisible();
  await expect(page.locator('input[type="email"]')).toBeVisible();
  await expect(page.locator('input[type="password"]')).toBeVisible();
});

for (const path of ["/orders", "/tickets"]) {
  test(`${path} asks signed-out visitors to log in`, async ({ page }) => {
    await open(page, path);
    await expect(page.getByText("登入後即可查看你的訂單與票券。")).toBeVisible();
    await expectLoaded(page);
  });
}
