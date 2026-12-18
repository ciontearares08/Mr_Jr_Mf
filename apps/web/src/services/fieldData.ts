import type { components } from "@/shared/api-types";
import { apiFetch, errorDetail } from "./auth";
import { ApiError } from "./fields";

// Generated from the API, run `make api-types` after a backend schema change
type Schemas = components["schemas"];
export type Overview = Schemas["Overview"];
export type HealthSummary = Schemas["HealthSummary"];
export type Timeline = Schemas["Timeline"];
export type TimelineStage = Schemas["TimelineStage"];
export type TimelineDetails = Schemas["TimelineDetails"];
export type TimelineDay = Schemas["TimelineDay"];
export type FloatRange = Schemas["FloatRange"];
export type DateRange = Schemas["DateRange"];
export type Rating = Schemas["Rating"];
export type PendingJob = Schemas["PendingJob"];
export type JobSummary = Schemas["JobSummary"];

/* An answer that is not 2xx throws ApiError with the API's own message, so a
  page can tell a 409 (no finished job yet) from a real error. */
async function getJson<T>(path: string): Promise<T> {
  const response = await apiFetch(path);
  if (!response.ok) {
    const message =
      response.status === 401
        ? "You are logged out. Log in again."
        : await errorDetail(response);
    throw new ApiError(message, response.status);
  }
  return response.json() as Promise<T>;
}

function fieldPath(fieldId: string): string {
  return `/fields/${encodeURIComponent(fieldId)}`;
}

/* The overview from the field's newest finished job. 409 when the field has
  no finished job yet; the message says how its newest run is doing. */
export function getOverview(fieldId: string): Promise<Overview> {
  return getJson<Overview>(`${fieldPath(fieldId)}/overview`);
}

// The stage dates from the field's newest finished job, 409 as above
export function getTimeline(fieldId: string): Promise<Timeline> {
  return getJson<Timeline>(`${fieldPath(fieldId)}/timeline`);
}

// One row per day of the season, for the charts, 409 as above
export function getTimelineDetails(fieldId: string): Promise<TimelineDetails> {
  return getJson<TimelineDetails>(`${fieldPath(fieldId)}/timeline/details`);
}

// The field's last 20 jobs, newest first
export function getFieldRuns(fieldId: string): Promise<JobSummary[]> {
  return getJson<JobSummary[]>(`${fieldPath(fieldId)}/runs`);
}

/* The overview page's data: the overview and the daily values for its
  charts, loaded and reloaded together. pending_job is the overview's, so
  useFieldResults can follow it. */
export type OverviewPage = {
  overview: Overview;
  details: TimelineDetails;
  pending_job: PendingJob | null;
};

export async function getOverviewPage(fieldId: string): Promise<OverviewPage> {
  const [overview, details] = await Promise.all([
    getOverview(fieldId),
    getTimelineDetails(fieldId),
  ]);
  return { overview, details, pending_job: overview.pending_job ?? null };
}

/* The trends page's data: the daily values for its charts. The page follows
  no job, so pending_job is always null (see useFieldResults). */
export type TrendsPage = {
  details: TimelineDetails;
  pending_job: null;
};

export async function getTrendsPage(fieldId: string): Promise<TrendsPage> {
  return { details: await getTimelineDetails(fieldId), pending_job: null };
}

export type SatelliteObservation = Schemas["SatelliteObservationRead"];
export type ConsistencyStatus = Schemas["ConsistencyStatus"];
export type OverviewSatellite = Schemas["Satellite"];
export type SatelliteSeries = Schemas["SatelliteSeries"];
export type NdviRampStop = Schemas["NdviRampStop"];

/* The field's clear Sentinel-2 dates up to the demo date, oldest first. The
  first call for a field can take several seconds, because the API downloads
  the season first. complete is false while some days are not downloaded. */
export function getSatellite(fieldId: string): Promise<SatelliteSeries> {
  return getJson<SatelliteSeries>(`${fieldPath(fieldId)}/satellite`);
}

/* Per-pixel Sentinel-2 NDVI PNG for one clear date. Uses apiFetch so the
  in-memory Bearer token and 401 refresh flow work just like JSON calls. */
export async function getNdviMapBlob(
  fieldId: string,
  date: string,
  signal?: AbortSignal,
): Promise<Blob> {
  const response = await apiFetch(
    `${fieldPath(fieldId)}/satellite/ndvi-map?date=${encodeURIComponent(date)}`,
    { signal },
  );
  if (!response.ok) {
    const message =
      response.status === 401
        ? "You are logged out. Log in again."
        : await errorDetail(response);
    throw new ApiError(message, response.status);
  }
  return response.blob();
}
