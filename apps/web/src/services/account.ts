import type { components } from "@/shared/api-types";
import { apiFetch, AuthError, clearSessionState, errorDetail } from "./auth";

// Generated from the API, run `make api-types` after a backend schema change
type Schemas = components["schemas"];
export type Account = Schemas["UserRead"];
export type AccountField = Schemas["FieldRead"];
export type SoleOwnedField = Schemas["SoleOwnedField"];
export type AccountDeletionPreview = Schemas["AccountDeletionPreview"];
export type UserDataExport = Schemas["UserDataExport"];
type PasswordChange = Schemas["PasswordChange"];
type EmailChange = Schemas["EmailChange"];
type AccountDeleteRequest = Schemas["AccountDeleteRequest"];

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

/* PATCH /auth/email (GDPR Art. 16 rectification). Resets email_verified and
  sends a confirmation link to the new address. */
export async function changeEmail(body: EmailChange): Promise<Account> {
  const response = await ok(
    await apiFetch("/auth/email", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  );
  return response.json() as Promise<Account>;
}

/* GET /auth/me/export (GDPR Art. 15 & 20 access & data portability). */
export async function exportAccountData(): Promise<UserDataExport> {
  const response = await ok(await apiFetch("/auth/me/export"));
  return response.json() as Promise<UserDataExport>;
}

/* GET /auth/me/deletion-preview. Lists sole-owned fields that deleting the
  account will also permanently delete. */
export async function getDeletionPreview(): Promise<AccountDeletionPreview> {
  const response = await ok(await apiFetch("/auth/me/deletion-preview"));
  return response.json() as Promise<AccountDeletionPreview>;
}

/* DELETE /auth/me (GDPR Art. 17 erasure). Clears the refresh cookie and
  transitions this tab to signed_out. */
export async function deleteAccount(body: AccountDeleteRequest): Promise<void> {
  await ok(
    await apiFetch("/auth/me", {
      method: "DELETE",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  );
  clearSessionState();
}
