import type { components } from "@/shared/api-types";
import { apiFetch, AuthError, errorDetail } from "./auth";

// Generated from the API, run `make api-types` after a backend schema change
type Schemas = components["schemas"];
export type Account = Schemas["UserRead"];
export type AccountField = Schemas["FieldRead"];
type PasswordChange = Schemas["PasswordChange"];

/* Throws AuthError with the API's own message, for example "Current password
  is incorrect" (400) or "String should have at least 12 characters" (422). */
async function ok(response: Response): Promise<Response> {
  if (!response.ok) {
    const message =
      response.status === 401
        ? "You are logged out. Log in again."
        : await errorDetail(response);
    throw new AuthError(message);
  }
  return response;
}

/* The logged-in user (GET /auth/me) */
export async function getAccount(): Promise<Account> {
  const response = await ok(await apiFetch("/auth/me"));
  return response.json() as Promise<Account>;
}

/* The fields the user is a member of, newest first, with their role
  (GET /fields) */
export async function getAccountFields(): Promise<AccountField[]> {
  const response = await ok(await apiFetch("/fields"));
  return response.json() as Promise<AccountField[]>;
}

/* PATCH /auth/password. The API logs out the user's other devices and keeps
  this one. */
export async function changePassword(body: PasswordChange): Promise<void> {
  await ok(
    await apiFetch("/auth/password", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  );
}
