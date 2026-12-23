// 與 FlashTix API 溝通的唯一入口：統一處理 base URL、token、錯誤格式。

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"
).replace(/\/$/, "");

// 已知取捨：token 放 localStorage，網站若有 XSS 就會被偷走（token 60 分鐘後過期）。
// 改用 HttpOnly cookie 需要同網域的 BFF 與 CSRF 防護，見 docs/DEPLOY_web_vercel_zh-TW.md 第 4 節。
const TOKEN_KEY = "flashtix.token";

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // 隱私模式等情況拿不到 localStorage：只是重新整理後要重新登入
  }
}

/** 後端錯誤格式：{"error": {"code": "...", "message": "...", "details": {...}}} */
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: Record<string, unknown>,
  ) {
    super(message);
  }
}

/**
 * 給一般使用者看的錯誤訊息。後端有些訊息是英文（給開發者看的），
 * 有中文就直接用，否則依 HTTP 狀態碼換成白話。
 */
export function friendlyMessage(err: unknown): string {
  if (!(err instanceof ApiError)) return err instanceof Error && /[一-鿿]/.test(err.message) ? err.message : "發生錯誤，請再試一次";
  if (/[一-鿿]/.test(err.message)) return err.message;
  if (err.status === 401) return "登入已逾時，請重新登入";
  if (err.status === 403) return "你沒有權限進行這個操作";
  if (err.status === 404) return "找不到相關資料";
  if (err.status === 429) return "操作太頻繁，請稍後再試";
  if (err.status >= 500) return "系統忙碌中，請稍後再試";
  return "發生錯誤，請再試一次";
}

type RequestOptions = {
  method?: "GET" | "POST" | "PATCH";
  body?: unknown;
  headers?: Record<string, string>;
  auth?: boolean;
  signal?: AbortSignal;
};

export type ApiResponse<T> = { data: T; headers: Headers; status: number };

export async function apiRaw<T>(path: string, opts: RequestOptions = {}): Promise<ApiResponse<T>> {
  const headers: Record<string, string> = { ...opts.headers };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (opts.auth !== false) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, {
      method: opts.method ?? "GET",
      headers,
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
      signal: opts.signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(0, "network_error", "連不上伺服器，請檢查網路後再試一次");
  }
  const text = await res.text();
  const json = text ? safeJson(text) : null;
  if (!res.ok) {
    const err = (json as { error?: { code?: string; message?: string; details?: Record<string, unknown> } })?.error;
    if (res.status === 401 && opts.auth !== false && getToken()) {
      setToken(null);
      window.dispatchEvent(new Event("flashtix:logout"));
    }
    throw new ApiError(
      res.status,
      err?.code ?? (res.status === 422 ? "validation_error" : "http_error"),
      err?.message ?? validationMessage(json) ?? `HTTP ${res.status}`,
      err?.details,
    );
  }
  return { data: json as T, headers: res.headers, status: res.status };
}

export async function api<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  return (await apiRaw<T>(path, opts)).data;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

/** FastAPI 自動產生的 422 格式：{"detail": [{"msg": "..."}]} */
function validationMessage(json: unknown): string | undefined {
  const detail = (json as { detail?: { msg?: string }[] })?.detail;
  if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg;
  return undefined;
}

// ------------------------------------------------------------------ 型別

export type User = { id: number; email: string; role: string; created_at: string };

export type EventItem = {
  id: number;
  title: string;
  description: string | null;
  policy_text: string | null;
  status: string;
  starts_at: string;
  ends_at: string;
};

export type TicketType = {
  id: number;
  event_id: number;
  name: string;
  price: string;
  total_quantity: number;
  available_quantity: number;
  max_per_user: number;
  sale_starts_at: string;
  sale_ends_at: string;
};

export type OrderStatus = "PENDING" | "PAID" | "EXPIRED" | "CANCELLED" | "REFUNDED";

export type Order = {
  id: number;
  event_id: number;
  status: OrderStatus;
  total_amount: string;
  expires_at: string;
  created_at: string;
  items: { ticket_type_id: number; quantity: number; unit_price: string }[];
};

export type Ticket = {
  ticket_code: string;
  ticket_type_id: number;
  status: string;
  used_at: string | null;
};

export type Source = {
  index: number;
  chunk_id: number;
  content: string;
  score: number;
  vector_score: number;
  keyword_score: number;
};
