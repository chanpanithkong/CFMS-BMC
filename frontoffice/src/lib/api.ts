/**
 * The connection to the café backend.
 *
 * This app shares its address with the back office, so it keeps its own sign-in under its own names: a refresh token
 * works once, and two apps using the same one would sign each other out.
 */
const KEYS = { access: 'cfms_fo_access', refresh: 'cfms_fo_refresh', outlet: 'cfms_fo_outlet' } as const;

/** Names this tablet for PIN sign-in. It stays when somebody signs out. */
const DEVICE = 'cfms_fo_device';
/** Changes when another person signs in, so other windows of this app follow. */
export const PERSON = 'cfms_fo_person';

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

export function readStore(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writeStore(key: string, value: string | null) {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    // Private windows may refuse storage; the app then forgets on reload
  }
}

export interface Tokens {
  access_token: string;
  refresh_token: string;
  active_outlet_id?: string | null;
  device_token?: string;
}

export function storeTokens(t: Tokens) {
  writeStore(KEYS.access, t.access_token);
  writeStore(KEYS.refresh, t.refresh_token);
  if (t.active_outlet_id) writeStore(KEYS.outlet, t.active_outlet_id);
  if (t.device_token) writeStore(DEVICE, t.device_token);
}

export function clearTokens() {
  Object.values(KEYS).forEach((k) => writeStore(k, null));
}

export const deviceToken = () => readStore(DEVICE);
export const saveDeviceToken = (token: string) => writeStore(DEVICE, token);

export const hasTokens = () => Boolean(readStore(KEYS.refresh));

let onSignedOut: () => void = () => {};
export function setSignedOutHandler(fn: () => void) {
  onSignedOut = fn;
}

async function send(path: string, init: RequestInit, token: string | null): Promise<Response> {
  const headers = new Headers(init.headers);
  // The browser itself describes a form with a file
  if (typeof init.body === 'string') headers.set('Content-Type', 'application/json');
  if (token) headers.set('Authorization', `Bearer ${token}`);
  const outlet = readStore(KEYS.outlet);
  if (outlet && token) headers.set('X-Outlet-Id', outlet);
  try {
    return await fetch(`/api/v1${path}`, { ...init, headers, cache: 'no-store' });
  } catch {
    throw new ApiError(0, 'OFFLINE', 'No connection to the café server.');
  }
}

let refreshing: Promise<boolean> | null = null;

/** One refresh at a time in this window, and one at a time between windows of this app. */
export function refreshTokens(outletId?: string): Promise<boolean> {
  refreshing ??= withLock(async () => {
    const before = readStore(KEYS.refresh);
    if (!before) return false;
    const res = await send(
      '/auth/refresh',
      { method: 'POST', body: JSON.stringify({ refresh_token: before, outlet_id: outletId ?? readStore(KEYS.outlet) }) },
      null,
    );
    if (res.status >= 500 || res.status === 429) throw new ApiError(res.status, 'SERVER_BUSY', 'The café server is not answering.');
    if (!res.ok) return false;
    storeTokens((await res.json()).data);
    return true;
  }).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

/** Signs in with a PIN and signs the person before out. A renewal that is still running must not store old tokens after it. */
export async function pinSignIn(userId: string, pin: string): Promise<Tokens> {
  await refreshing?.catch(() => {});
  return withLock(async () => {
    const tokens = await api<Tokens>('/auth/pin/login', {
      method: 'POST',
      auth: false,
      body: { device_token: deviceToken(), user_id: userId, pin, outlet_id: readStore(KEYS.outlet), previous_refresh_token: readStore(KEYS.refresh) },
    });
    storeTokens(tokens);
    return tokens;
  });
}

function withLock<T>(fn: () => Promise<T>): Promise<T> {
  // Web Locks need https or localhost; over plain http on the café network the single window rule is enough
  if (typeof navigator !== 'undefined' && navigator.locks) return navigator.locks.request('cfms_fo_refresh', fn) as Promise<T>;
  return fn();
}

interface CallOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  /** Repeating a request with the same key is safe: the server answers with the first result. */
  key?: string;
  auth?: boolean;
  headers?: Record<string, string>;
}

export async function api<T = any>(path: string, { method = 'GET', body, key, auth = true, headers }: CallOptions = {}): Promise<T> {
  const init: RequestInit = {
    method,
    body: body === undefined ? (method === 'GET' ? undefined : '{}') : body instanceof FormData ? body : JSON.stringify(body),
    headers: key ? { 'Idempotency-Key': key } : headers,
  };
  const used = auth ? readStore(KEYS.access) : null;
  let res = await send(path, init, used);
  if (res.status === 401 && auth) {
    // Another window may have renewed the sign-in already
    const fresh = readStore(KEYS.access) !== used || (await refreshTokens());
    if (!fresh) {
      clearTokens();
      onSignedOut();
      throw new ApiError(401, 'SIGNED_OUT', 'Your sign-in has ended. Please sign in again.');
    }
    res = await send(path, init, readStore(KEYS.access));
  }
  const json = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = json?.error ?? {};
    throw new ApiError(res.status, err.code ?? json?.code ?? `HTTP_${res.status}`, err.message ?? 'The café server is not answering.', err.details ?? {});
  }
  return json.data as T;
}

export const post = <T = any>(path: string, body?: unknown, key?: string) => api<T>(path, { method: 'POST', body, key });
export const patch = <T = any>(path: string, body: unknown) => api<T>(path, { method: 'PATCH', body });

export const put = <T = any>(path: string, body: unknown) => api<T>(path, { method: 'PUT', body });

export const photoUrl = (photo: string) => `/api/v1/menu-photos/${photo}`;

/** Works on plain http too, where crypto.randomUUID is missing. */
export function newKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}
