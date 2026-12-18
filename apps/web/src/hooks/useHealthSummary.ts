import { useEffect, useState } from "react";

import {
  getOverview,
  type HealthSummary,
  type Overview,
} from "@/services/fieldData";

/* While the API reports summary.pending === true, the worker is generating or
  waiting to generate the LLM summary (S6-13). The worker runs summaries
  between simulation jobs and a cold Cloud Run LLM can take a couple of
  minutes, so re-check on a sparse schedule covering ~3.8 minutes. */
const RECHECK_DELAYS_MS = [5_000, 15_000, 30_000, 60_000, 120_000];

type Updated = {
  // Tied to the initial summary reference from useFieldResults so any fresh
  // overview reload (field switch, demo-date change, job finish, or retry)
  // cleanly supersedes an older background update and restarts rechecks.
  base: HealthSummary;
  summary: HealthSummary;
};

/**
 * Returns the latest health summary for the loaded overview, polling with
 * backoff only while `summary.pending` is true until the worker finishes or
 * fails.
 */
export function useHealthSummary(
  fieldId: string | undefined,
  overview: Overview | null,
): HealthSummary | null {
  const [updated, setUpdated] = useState<Updated | null>(null);

  const initial = overview?.summary ?? null;
  const asOf = overview?.as_of ?? null;
  const jobId = overview?.job_id ?? null;

  const current =
    initial !== null && updated !== null && updated.base === initial
      ? updated.summary
      : initial;

  const jobRunning =
    overview?.pending_job?.status === "queued" ||
    overview?.pending_job?.status === "running";

  const shouldRecheck =
    fieldId !== undefined &&
    initial !== null &&
    asOf !== null &&
    current?.pending === true &&
    !jobRunning;

  useEffect(() => {
    if (!shouldRecheck || fieldId === undefined || initial === null || asOf === null) {
      return;
    }

    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let removeVisibilityListener: (() => void) | undefined;
    let attempt = 0;

    const runCheck = async () => {
      if (!active) return;
      if (document.visibilityState === "hidden") {
        const onVisible = () => {
          if (document.visibilityState === "visible") {
            document.removeEventListener("visibilitychange", onVisible);
            removeVisibilityListener = undefined;
            void runCheck();
          }
        };
        document.addEventListener("visibilitychange", onVisible);
        removeVisibilityListener = () =>
          document.removeEventListener("visibilitychange", onVisible);
        return;
      }

      attempt += 1;
      try {
        const fresh = await getOverview(fieldId);
        if (!active) return;
        if (
          fresh.as_of === asOf &&
          (fresh.job_id ?? null) === jobId &&
          fresh.summary !== null &&
          !fresh.summary.pending
        ) {
          setUpdated({ base: initial, summary: fresh.summary });
          return;
        }
      } catch {
        // Transient error: keep showing the template summary and try later.
      }
      schedule();
    };

    const schedule = () => {
      if (!active || attempt >= RECHECK_DELAYS_MS.length) return;
      timer = setTimeout(() => {
        void runCheck();
      }, RECHECK_DELAYS_MS[attempt]);
    };

    schedule();
    return () => {
      active = false;
      clearTimeout(timer);
      removeVisibilityListener?.();
    };
  }, [shouldRecheck, fieldId, initial, asOf, jobId]);

  return current;
}
