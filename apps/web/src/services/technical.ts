import type { components } from "@/shared/api-types";
import { apiFetch, errorDetail } from "./auth";
import { ApiError, getJob } from "./fields";

// Generated from the API, run `make api-types` after a backend schema change
type Schemas = components["schemas"];
export type JobSummary = Schemas["JobSummary"];
export type JobRead = Schemas["JobRead"];
export type RunRead = Schemas["RunRead"];
export type Overview = Schemas["Overview"];
// The freshness fields every source card has (SourceInfo in the API)
export type SourceInfo = Pick<Schemas["Metric"], "updated_at" | "stale">;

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

// The field's last 20 jobs, newest first (GET /fields/{id}/runs)
export async function getFieldRuns(fieldId: number): Promise<JobSummary[]> {
  return json<JobSummary[]>(await apiFetch(`/fields/${fieldId}/runs`));
}

// The overview of the field's newest finished job (GET /fields/{id}/overview)
export async function getFieldOverview(fieldId: number): Promise<Overview> {
  return json<Overview>(await apiFetch(`/fields/${fieldId}/overview`));
}

/* Everything the technical page shows. job is the newest done job in the run
  history with its runs. overview is null when the field has no finished job
  yet (409), and noResults is then the API's reason. */
export interface TechnicalDetails {
  history: JobSummary[];
  summary: JobSummary | null;
  job: JobRead | null;
  overview: Overview | null;
  noResults: string | null;
}

export async function getTechnicalDetails(
  fieldId: number,
): Promise<TechnicalDetails> {
  const [history, overview] = await Promise.all([
    getFieldRuns(fieldId),
    getFieldOverview(fieldId).catch((error: unknown) => {
      if (error instanceof ApiError && error.status === 409) return error;
      throw error;
    }),
  ]);
  const summary = history.find((job) => job.status === "done") ?? null;
  const job = summary ? await getJob(summary.id) : null;
  if (overview instanceof ApiError) {
    return {
      history,
      summary,
      job,
      overview: null,
      noResults: overview.message,
    };
  }
  return { history, summary, job, overview, noResults: null };
}
