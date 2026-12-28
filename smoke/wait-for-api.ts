import { API_URL } from "./env";

const GIVE_UP_AFTER_MS = 180_000;

/** 先等 API 啟動完成再開始測，避免把容器啟動期間的 502 當成故障。超過時限就讓整個 run 失敗。 */
export default async function waitForApi() {
  const startedAt = Date.now();
  let last = "";
  while (Date.now() - startedAt < GIVE_UP_AFTER_MS) {
    try {
      const res = await fetch(`${API_URL}/health`, { signal: AbortSignal.timeout(30_000) });
      if (res.ok) {
        console.log(`API ready after ${Math.round((Date.now() - startedAt) / 1000)}s`);
        return;
      }
      last = `HTTP ${res.status}`;
    } catch (err) {
      last = String(err);
    }
    await new Promise((r) => setTimeout(r, 3000));
  }
  throw new Error(`${API_URL}/health not ready after ${GIVE_UP_AFTER_MS / 1000}s (last: ${last})`);
}
