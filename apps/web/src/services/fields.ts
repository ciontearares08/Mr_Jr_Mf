import type { components } from "@/shared/api-types";
import { apiFetch, errorDetail } from "./auth";

// Generated from the API, run `make api-types` after a backend schema change
type Schemas = components["schemas"];
export type FieldCreate = Schemas["FieldCreate"];
export type FieldCreated = Schemas["FieldCreated"];
export type JobRead = Schemas["JobRead"];
export type FieldRead = Schemas["FieldRead"];

/* An answer of the API that is not 2xx. message is the API's own detail, for
  example "The field is outside Denmark..." (422) or "Job not found" (404). */
export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function json<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const message =
      response.status === 401
        ? "You are logged out. Log in again."
        : await errorDetail(response);
    throw new ApiError(message, response.status);
  }
  return response.json() as Promise<T>;
}

/* The demo date, the app's "today" (GET /settings/demo-date), as yyyy-mm-dd.
  The sowing step works out the allowed sowing days from it. */
export async function getDemoDate(): Promise<string> {
  return json<string>(await apiFetch("/settings/demo-date"));
}

/* Sent on window after the demo date moved. The field pages load their data
  again, then follow the job the move queued (useFieldResults). */
export const DEMO_DATE_CHANGED = "demo-date-changed";

/* Moves the demo date (PUT /settings/demo-date) and returns the new one. Only
  a presenter can do it (403 for everyone else). The API queues a new job for
  every field, so send one request per change. */
export async function setDemoDate(demoDate: string): Promise<string> {
  return json<string>(
    await apiFetch("/settings/demo-date", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ demo_date: demoDate }),
    }),
  );
}

// Creates the field and queues its first simulation job
export async function createField(body: FieldCreate): Promise<FieldCreated> {
  return json<FieldCreated>(
    await apiFetch("/fields", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  );
}

// One field the user is a member of (GET /fields/{id}), 404 for any other
export async function getField(fieldId: string): Promise<FieldRead> {
  return json<FieldRead>(
    await apiFetch(`/fields/${encodeURIComponent(fieldId)}`),
  );
}

export async function getJob(jobId: string): Promise<JobRead> {
  return json<JobRead>(await apiFetch(`/jobs/${encodeURIComponent(jobId)}`));
}

/* Queue the field's job again after it failed. The API returns the job that
  runs now, which is a new one after a failure (owners only). */
export async function queueFieldJob(fieldId: number): Promise<JobRead> {
  return json<JobRead>(
    await apiFetch(`/fields/${fieldId}/jobs`, { method: "POST" }),
  );
}
