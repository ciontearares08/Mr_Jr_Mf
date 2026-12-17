import type { components } from "@/shared/api-types";
import { API_URL } from "./config";

type Token = components["schemas"]["Token"];
type AuthProviders = components["schemas"]["AuthProviders"];
type VerifyEmailResult = components["schemas"]["VerifyEmailResult"];

/*
The sign-in state of this browser tab, in one place.

The access token (15 minutes) lives only in memory, never in localStorage, so a
script on the page cannot read a long-lived secret. The refresh token is an
httpOnly cookie that the browser sends to /auth/* only. After a page reload the
tab starts signed out; call restoreSession() once to trade the cookie for a new
access token.

  signed_out -- login() or a refresh --> signed_in
  signed_in  -- token runs out or 401 --> one refresh --> signed_in
                                          (signed_out if the refresh gets a 401,
                                           unchanged on a 5xx or network error)
  any state  -- logout() --> signed_out

Only one refresh runs at a time. The server rotates the refresh token on every
refresh, and a token that comes back more than 30 seconds after it was replaced
counts as stolen and ends the session (REFRESH_REUSE_GRACE in
apps/api/src/api/routers/auth.py). So parallel requests that all get a 401 must
wait for the same refresh instead of each sending the old cookie.
*/
export type AuthState =
  | { status: "signed_out" }
  | { status: "signed_in"; accessToken: string; expiresAt: number };

// Refresh this long before the access token runs out, so a request does not
// leave with a token that expires on the way
const REFRESH_MARGIN_MS = 30_000;

let state: AuthState = { status: "signed_out" };
let refreshing: Promise<string | null> | null = null;
const listeners = new Set<(state: AuthState) => void>();

export class AuthError extends Error {}

export function getAuthState(): AuthState {
  return state;
}

/** Calls the listener on every change. Returns a function that stops it. */
export function onAuthChange(listener: (state: AuthState) => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function setState(next: AuthState): void {
  state = next;
  listeners.forEach((listener) => listener(next));
}

function signedIn(token: Token): void {
  setState({
    status: "signed_in",
    accessToken: token.access_token,
    expiresAt: Date.now() + token.expires_in * 1000,
  });
}

export async function errorDetail(response: Response): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body.detail === "string") {
      return body.detail;
    }
    // A 422 from FastAPI lists the problems: [{ loc, msg, type }, ...]
    const first = Array.isArray(body.detail) ? body.detail[0] : undefined;
    if (typeof first?.msg === "string") {
      return first.msg.replace(/^Value error, /, "");
    }
    return response.statusText;
  } catch {
    return response.statusText;
  }
}

/**
 * Create an account. Does not sign in, so call login() after it.
 * Throws AuthError with the API's message, for example "Email already
 * registered" (400) or "String should have at least 12 characters" (422).
 */
export async function register(email: string, password: string): Promise<void> {
  const response = await fetch(`${API_URL}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!response.ok) {
    throw new AuthError(await errorDetail(response));
  }
}

/** Sign in with email and password. Throws AuthError with the API's message. */
export async function login(email: string, password: string): Promise<void> {
  const response = await fetch(`${API_URL}/auth/token`, {
    method: "POST",
    credentials: "include",
    body: new URLSearchParams({ username: email, password }),
  });
  if (!response.ok) {
    setState({ status: "signed_out" });
    throw new AuthError(await errorDetail(response));
  }
  signedIn((await response.json()) as Token);
}

/**
 * Get a new access token with the refresh cookie, or null when that fails.
 *
 * Every caller during a refresh gets the same promise, so the cookie is sent
 * once. Only a rejected cookie (401) signs the tab out. A server error (for
 * example a 500 after a short database error) or a network error keeps the
 * state as it is, because the cookie may still be valid, so the next request
 * can try again.
 */
export function refreshAccessToken(): Promise<string | null> {
  refreshing ??= (async () => {
    try {
      const response = await fetch(`${API_URL}/auth/refresh`, {
        method: "POST",
        credentials: "include",
      });
      if (response.status === 401) {
        setState({ status: "signed_out" });
        return null;
      }
      if (!response.ok) {
        return null;
      }
      const token = (await response.json()) as Token;
      signedIn(token);
      return token.access_token;
    } catch {
      return null;
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

/**
 * Where the browser goes to sign in with Google. A full page visit, not a
 * fetch: Google shows its own sign-in page, then sends the browser back to the
 * API, which sets the refresh cookie and opens /login/google in the web app.
 */
export const GOOGLE_LOGIN_URL = `${API_URL}/auth/google/login`;

let providers: Promise<AuthProviders> | null = null;

/**
 * Which other ways to sign in are on (GET /auth/providers). Only an answer is
 * kept for the page load. When the API cannot be reached (for example while
 * it starts on the cloud), nothing extra is shown, and the next login or
 * sign-up page asks again.
 */
export function authProviders(): Promise<AuthProviders> {
  providers ??= fetch(`${API_URL}/auth/providers`)
    .then((response) => {
      if (!response.ok) {
        throw new Error(`GET /auth/providers answered ${response.status}`);
      }
      return response.json() as Promise<AuthProviders>;
    })
    .catch(() => {
      providers = null;
      return { google: false };
    });
  return providers;
}

/** After a page reload: true when the refresh cookie still signs this tab in. */
export async function restoreSession(): Promise<boolean> {
  return (await refreshAccessToken()) !== null;
}

/** Mark this tab signed out locally (e.g. after DELETE /auth/me). */
export function clearSessionState(): void {
  setState({ status: "signed_out" });
}

/** Sign out on the server and in this tab, even if the call fails. */
export async function logout(): Promise<void> {
  const headers = new Headers();
  if (state.status === "signed_in") {
    headers.set("Authorization", `Bearer ${state.accessToken}`);
  }
  try {
    await fetch(`${API_URL}/auth/logout`, {
      method: "POST",
      credentials: "include",
      headers,
    });
  } finally {
    setState({ status: "signed_out" });
  }
}

/**
 * End every session of this account (POST /auth/logout-all): every device and
 * browser, this tab included, and the refresh cookie. Unlike logout(), the tab
 * only signs out when that worked, and a failure throws AuthError, so the page
 * can say that the other devices are still logged in.
 */
export async function logoutEverywhere(): Promise<void> {
  const headers = new Headers();
  if (state.status === "signed_in") {
    headers.set("Authorization", `Bearer ${state.accessToken}`);
  }
  const response = await fetch(`${API_URL}/auth/logout-all`, {
    method: "POST",
    credentials: "include",
    headers,
  });
  // A 401 means no session of this tab was left to end
  if (!response.ok && response.status !== 401) {
    throw new AuthError(await errorDetail(response));
  }
  setState({ status: "signed_out" });
}

async function currentToken(): Promise<string | null> {
  if (
    state.status === "signed_in" &&
    state.expiresAt - Date.now() > REFRESH_MARGIN_MS
  ) {
    return state.accessToken;
  }
  // No token yet (for example after a reload), or it is about to run out
  return refreshAccessToken();
}

function send(
  path: string,
  init: RequestInit,
  token: string | null,
): Promise<Response> {
  const headers = new Headers(init.headers);
  if (token !== null) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return fetch(`${API_URL}${path}`, { ...init, headers });
}

/**
 * fetch() for routes that need a signed-in user, such as /fields/{id}/overview.
 *
 * Adds the access token, and on a 401 refreshes once and sends the request once
 * more. Returns the last response, so a 401 after that means signed out. A
 * request body that can only be read once (a stream) cannot be sent again; use
 * a string, FormData or URLSearchParams body.
 */
export async function apiFetch(
  path: string,
  init: RequestInit = {},
): Promise<Response> {
  const response = await send(path, init, await currentToken());
  if (response.status !== 401) {
    return response;
  }
  const token = await refreshAccessToken();
  if (token === null) {
    return response;
  }
  return send(path, init, token);
}

export type ResendResult = "sent" | "already_confirmed" | "too_many" | "failed";

/**
 * Ask for a new confirmation email (POST /auth/verify-email/resend, S9-04).
 * The API allows 3 per user per hour and answers 409 when the address is
 * already confirmed, for example in another tab.
 */
export async function resendVerificationEmail(): Promise<ResendResult> {
  try {
    const response = await apiFetch("/auth/verify-email/resend", {
      method: "POST",
    });
    if (response.ok) return "sent";
    if (response.status === 409) return "already_confirmed";
    if (response.status === 429) return "too_many";
    return "failed";
  } catch {
    return "failed";
  }
}

export type ConfirmResult = "ok" | "expired" | "invalid" | "failed";

/**
 * Confirm the email address with the token from the link in the email
 * (POST /auth/verify-email, S9-04). Needs no sign-in: the token proves that
 * the user got the email. "failed" when the API cannot be reached.
 */
export async function confirmEmail(token: string): Promise<ConfirmResult> {
  try {
    const response = await fetch(`${API_URL}/auth/verify-email`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    });
    if (!response.ok) return "failed";
    const body = (await response.json()) as VerifyEmailResult;
    return body.result;
  } catch {
    return "failed";
  }
}
