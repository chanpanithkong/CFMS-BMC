"use client";

export interface ApiErrorShape {
  status: number;
  code: string;
  message: string;
  details?: Record<string, unknown>;
}

export class ApiClientError extends Error {
  status: number;
  code: string;
  details?: Record<string, unknown>;

  constructor(shape: ApiErrorShape) {
    super(shape.message);
    this.status = shape.status;
    this.code = shape.code;
    this.details = shape.details;
  }
}

const ACCESS_KEY = "cfms_access_token";
const REFRESH_KEY = "cfms_refresh_token";
const OUTLET_KEY = "cfms_active_outlet_id";

export function getStoredTokens() {
  if (typeof window === "undefined") {
    return { accessToken: null, refreshToken: null, outletId: null };
  }
  return {
    accessToken: window.localStorage.getItem(ACCESS_KEY),
    refreshToken: window.localStorage.getItem(REFRESH_KEY),
    outletId: window.localStorage.getItem(OUTLET_KEY),
  };
}

export function setStoredTokens(accessToken: string | null, refreshToken?: string | null, outletId?: string | null) {
  if (typeof window === "undefined") return;
  if (accessToken) window.localStorage.setItem(ACCESS_KEY, accessToken);
  else window.localStorage.removeItem(ACCESS_KEY);

  if (refreshToken !== undefined) {
    if (refreshToken) window.localStorage.setItem(REFRESH_KEY, refreshToken);
    else window.localStorage.removeItem(REFRESH_KEY);
  }
  if (outletId !== undefined) {
    if (outletId) window.localStorage.setItem(OUTLET_KEY, outletId);
    else window.localStorage.removeItem(OUTLET_KEY);
  }
}

export function clearStoredTokens() {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(ACCESS_KEY);
  window.localStorage.removeItem(REFRESH_KEY);
  window.localStorage.removeItem(OUTLET_KEY);
}

async function tryRefresh(): Promise<string | null> {
  const { refreshToken, outletId } = getStoredTokens();
  if (!refreshToken) return null;
  try {
    const res = await fetch("/api/v1/auth/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refreshToken, outlet_id: outletId }),
    });
    if (!res.ok) return null;
    const json = await res.json();
    const data = json?.data;
    if (data?.access_token) {
      setStoredTokens(data.access_token, data.refresh_token, data.active_outlet_id || outletId);
      return data.access_token as string;
    }
    return null;
  } catch {
    return null;
  }
}

export async function apiFetch<T = any>(
  path: string,
  options: RequestInit & { idempotencyKey?: string; skipAuth?: boolean } = {}
): Promise<T> {
  const url = path.startsWith("http") || path.startsWith("/api/") ? path : `/api/v1${path.startsWith("/") ? path : `/${path}`}`;
  const { accessToken, outletId } = getStoredTokens();

  const buildHeaders = (token: string | null) => {
    const h = new Headers(options.headers || {});
    if (!(options.body instanceof FormData) && !h.has("Content-Type")) {
      h.set("Content-Type", "application/json");
    }
    if (!options.skipAuth && token) {
      h.set("Authorization", `Bearer ${token}`);
    }
    if (outletId && !h.has("X-Outlet-Id")) {
      h.set("X-Outlet-Id", outletId);
    }
    if (options.idempotencyKey) {
      h.set("Idempotency-Key", options.idempotencyKey);
    }
    return h;
  };

  let res = await fetch(url, { ...options, headers: buildHeaders(accessToken) });
  if (res.status === 401 && !options.skipAuth && !url.includes("/auth/login")) {
    const fresh = await tryRefresh();
    if (fresh) {
      res = await fetch(url, { ...options, headers: buildHeaders(fresh) });
    }
  }

  const json = await res.json().catch(() => ({}));
  if (!res.ok) {
    const errObj = json?.error || json?.detail || {};
    throw new ApiClientError({
      status: res.status,
      code: errObj?.code || json?.code || `HTTP_${res.status}`,
      message:
        typeof errObj === "string"
          ? errObj
          : errObj?.message || json?.detail || `Request failed (${res.status})`,
      details: errObj?.details,
    });
  }
  return json as T;
}

export async function downloadFile(path: string, fallbackFilename: string): Promise<void> {
  const url = path.startsWith("/api/") ? path : `/api/v1${path.startsWith("/") ? path : `/${path}`}`;
  const { accessToken, outletId } = getStoredTokens();
  const headers: Record<string, string> = {};
  if (accessToken) headers["Authorization"] = `Bearer ${accessToken}`;
  if (outletId) headers["X-Outlet-Id"] = outletId;

  const res = await fetch(url, { headers });
  if (!res.ok) {
    throw new Error(`Export failed (${res.status})`);
  }
  const blob = await res.blob();
  const disp = res.headers.get("Content-Disposition") || "";
  const match = disp.match(/filename="?([^"]+)"?/i);
  const fname = match?.[1] || fallbackFilename;

  const objUrl = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = objUrl;
  a.download = fname;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(objUrl);
}

export function formatUSD(amount: number | string | null | undefined): string {
  const num = Number(amount ?? 0);
  return `$${num.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function formatKHR(amount: number | string | null | undefined): string {
  const num = Math.round(Number(amount ?? 0));
  return `${num.toLocaleString("en-US")} ៛`;
}

export function formatDualCurrency(usdAmount: number | string | null | undefined, rate = 4000): string {
  const num = Number(usdAmount ?? 0);
  return `${formatUSD(num)} · ${formatKHR(num * rate)}`;
}


/**
 * Asks the demo system to play the payment provider's part for a pending QR payment.
 * False means that no simulation is available here and the real confirmation is still to come.
 */
export async function confirmTestPayment(tenderId: string): Promise<boolean> {
  try {
    await apiFetch("/payment-events/simulate", { method: "POST", body: JSON.stringify({ tender_id: tenderId }) });
    return true;
  } catch (err) {
    if (err instanceof ApiClientError && err.code === "TEST_MODE_OFF") return false;
    throw err;
  }
}
