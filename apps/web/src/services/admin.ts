import type { components } from "@/shared/api-types";
import { apiFetch, errorDetail } from "./auth";
import { ApiError } from "./fields";

// Generated from the API, run `make api-types` after a backend schema change
type Schemas = components["schemas"];
export type AdminOverview = Schemas["AdminOverview"];
export type AdminJob = Schemas["AdminJob"];
export type AdminError = Schemas["AdminError"];
export type AdminField = Schemas["AdminField"];

async function get<T>(path: string): Promise<T> {
  const response = await apiFetch(path);
  if (!response.ok) {
    throw new ApiError(await errorDetail(response), response.status);
  }
  return response.json() as Promise<T>;
}

/* Everything the admin page shows. Only the admin (the presenter) gets it,
  everyone else gets 403. The field list exists only in demo mode, so it is
  null when demo mode is off. */
export async function getAdminPage(): Promise<{
  overview: AdminOverview;
  jobs: AdminJob[];
  errors: AdminError[];
  fields: AdminField[] | null;
}> {
  const [overview, jobs, errors] = await Promise.all([
    get<AdminOverview>("/admin/overview"),
    get<AdminJob[]>("/admin/jobs"),
    get<AdminError[]>("/admin/errors"),
  ]);
  const fields = overview.demo_mode
    ? await get<AdminField[]>("/admin/fields")
    : null;
  return { overview, jobs, errors, fields };
}
