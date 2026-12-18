import type { components } from "@/shared/api-types";
import { apiFetch, errorDetail } from "./auth";
import { ApiError } from "./fields";

// Generated from the API, run `make api-types` after a backend schema change
type Schemas = components["schemas"];
export type FieldRole = Schemas["FieldRole"];
export type FieldRead = Schemas["FieldRead"];
export type FieldUpdate = Schemas["FieldUpdate"];
export type JoinCode = Schemas["JoinCodeRead"];
export type JoinResult = Schemas["JoinResult"];
export type AllowedEmail = Schemas["AllowedEmailRead"];
export type Member = Schemas["MemberRead"];

const JSON_HEADERS = { "Content-Type": "application/json" };

/* Throws ApiError with the API's own message, for example "This code is not
  valid for your account." (400) or "A field needs at least one owner..." (409). */
async function ok(response: Response): Promise<Response> {
  if (!response.ok) {
    const message =
      response.status === 401
        ? "You are logged out. Log in again."
        : await errorDetail(response);
    throw new ApiError(message, response.status);
  }
  return response;
}

async function json<T>(response: Response): Promise<T> {
  return (await ok(response)).json() as Promise<T>;
}

/* Join the field of the code (POST /fields/join). Only works when the
  user's email is on the owner's list. */
export async function joinField(code: string): Promise<JoinResult> {
  return json<JoinResult>(
    await apiFetch("/fields/join", {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ code }),
    }),
  );
}

// The field with the user's role on it (GET /fields/{id})
export async function getField(fieldId: number): Promise<FieldRead> {
  return json<FieldRead>(await apiFetch(`/fields/${fieldId}`));
}

// Owners only (PATCH /fields/{id}). Changing sowing queues a new simulation job.
export async function updateField(
  fieldId: number,
  body: FieldUpdate,
): Promise<FieldRead> {
  return json<FieldRead>(
    await apiFetch(`/fields/${fieldId}`, {
      method: "PATCH",
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    }),
  );
}

// Owners only (PATCH /fields/{id})
export async function renameField(
  fieldId: number,
  name: string,
): Promise<FieldRead> {
  return updateField(fieldId, { name });
}

// Owners only (DELETE /fields/{id}). Deletes the field for every member.
export async function deleteField(fieldId: number): Promise<void> {
  await ok(await apiFetch(`/fields/${fieldId}`, { method: "DELETE" }));
}

// The code that works now, or null (owners only)
export async function getJoinCode(fieldId: number): Promise<JoinCode | null> {
  return json<JoinCode | null>(await apiFetch(`/fields/${fieldId}/join-code`));
}

// A new code. The old one stops working (owners only).
export async function createJoinCode(fieldId: number): Promise<JoinCode> {
  return json<JoinCode>(
    await apiFetch(`/fields/${fieldId}/join-code`, { method: "POST" }),
  );
}

export async function getAllowedEmails(
  fieldId: number,
): Promise<AllowedEmail[]> {
  return json<AllowedEmail[]>(
    await apiFetch(`/fields/${fieldId}/allowed-emails`),
  );
}

export async function addAllowedEmail(
  fieldId: number,
  email: string,
  role: FieldRole,
): Promise<AllowedEmail> {
  return json<AllowedEmail>(
    await apiFetch(`/fields/${fieldId}/allowed-emails`, {
      method: "POST",
      headers: JSON_HEADERS,
      body: JSON.stringify({ email, role }),
    }),
  );
}

export async function removeAllowedEmail(
  fieldId: number,
  email: string,
): Promise<void> {
  await ok(
    await apiFetch(`/fields/${fieldId}/allowed-emails`, {
      method: "DELETE",
      headers: JSON_HEADERS,
      body: JSON.stringify({ email }),
    }),
  );
}

// Everyone on the field, owners first (any member)
export async function getMembers(fieldId: number): Promise<Member[]> {
  return json<Member[]>(await apiFetch(`/fields/${fieldId}/members`));
}

/* Leave the field (the user's own ID) or, as an owner, remove someone. The
  last owner cannot leave or be removed (409). */
export async function removeMember(
  fieldId: number,
  userId: string,
): Promise<void> {
  await ok(
    await apiFetch(`/fields/${fieldId}/members/${encodeURIComponent(userId)}`, {
      method: "DELETE",
    }),
  );
}
