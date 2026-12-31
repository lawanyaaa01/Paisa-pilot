/**
 * The only file that calls fetch. Adds the access token, renews it once when it expires, and
 * turns error responses into ApiError with a message that can be shown as it is.
 *
 * The access token lives in memory, never in localStorage, so injected scripts cannot steal a
 * stored copy. After a page reload the HttpOnly refresh cookie gets a new one.
 */

const API_ROOT = "/api/v1";
const REQUEST_TIMEOUT_MS = 100_000;
const OFFLINE_MESSAGE = "Cannot reach the server. Check your connection and try again.";

let accessToken: string | null = null;
let renewal: Promise<boolean> | null = null;
let onSessionEnded: () => void = () => undefined;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly field: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function setSessionEndedHandler(handler: () => void): void {
  onSessionEnded = handler;
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
}

async function send(path: string, { method = "GET", body }: RequestOptions): Promise<Response> {
  const headers = new Headers();
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  const isForm = body instanceof FormData;
  if (body !== undefined && !isForm) headers.set("Content-Type", "application/json");

  try {
    return await fetch(`${API_ROOT}${path}`, {
      method,
      headers,
      body: isForm ? body : body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    });
  } catch {
    throw new ApiError(0, "offline", OFFLINE_MESSAGE);
  }
}

async function toApiError(response: Response): Promise<ApiError> {
  const body: unknown = await response.json().catch(() => null);
  if (body && typeof body === "object" && "error" in body && "message" in body) {
    const field = "field" in body && typeof body.field === "string" ? body.field : null;
    return new ApiError(response.status, String(body.error), String(body.message), field);
  }
  return new ApiError(response.status, "unknown", OFFLINE_MESSAGE);
}

/** Get a new access token from the refresh cookie. Calls made together share one request. */
export function renewSession(): Promise<boolean> {
  renewal ??= send("/auth/refresh", { method: "POST" })
    .then(async (response) => {
      if (response.status === 401) return false;
      if (!response.ok) throw await toApiError(response);
      const { access_token: token } = (await response.json()) as { access_token: string };
      setAccessToken(token);
      return true;
    })
    .finally(() => {
      renewal = null;
    });
  return renewal;
}

async function request(path: string, options: RequestOptions): Promise<Response> {
  let response = await send(path, options);
  if (response.status === 401 && !path.startsWith("/auth/")) {
    if (await renewSession()) response = await send(path, options);
    else onSessionEnded();
  }
  if (!response.ok) throw await toApiError(response);
  return response;
}

export async function api<Result = void>(
  path: string,
  options: RequestOptions = {},
): Promise<Result> {
  const response = await request(path, options);
  return (response.status === 204 ? undefined : await response.json()) as Result;
}

export async function apiBlob(path: string, options: RequestOptions): Promise<Blob> {
  return (await request(path, options)).blob();
}

export function messageFrom(error: unknown): string {
  return error instanceof ApiError ? error.message : "Something went wrong. Try again.";
}
