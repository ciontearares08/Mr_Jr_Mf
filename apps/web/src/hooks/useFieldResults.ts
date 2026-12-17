import { useEffect, useState } from "react";

import { useJob } from "@/hooks/useJob";
import { getFieldRuns, type PendingJob } from "@/services/fieldData";
import { ApiError, DEMO_DATE_CHANGED } from "@/services/fields";

/* What a field page shows:
    loading:    the first answer is not in yet
    ready:      results of the newest finished job (data). reloadError is
                set when loading again failed: data is the last good answer
    no_results: the field has no finished job yet (409), message from the
                API. waiting is true while a job is followed, so the page
                fills in by itself
    error:      anything else, the page shows message */
export type FieldResults<T> =
  | { status: "loading" }
  | { status: "ready"; data: T; reloadError?: string }
  | { status: "no_results"; message: string; waiting: boolean }
  | { status: "error"; message: string };

// After a failed reload, how long until the hook tries again
const RETRY_MS = 10_000;

// Sent after the user starts a simulation, so every field page loads again
// and starts to follow the new job
const RESULTS_RELOAD_EVENT = "field-results-reload";

export function triggerFieldResultsReload(): void {
  window.dispatchEvent(new Event(RESULTS_RELOAD_EVENT));
}

// What a page loads: its data, with the pending_job of the overview or the
// timeline. A page without one (trends) sets pending_job to null.
type MaybePending = { pending_job?: PendingJob | null };

// A job from pending_job or from the field's runs
type JobState = Pick<PendingJob, "id" | "status">;

type Loaded<T> = {
  // The field the result is for, so another field never shows it
  fieldId: string;
  result: FieldResults<T>;
  // The job to wait for while the field has no results yet (409)
  firstJobId: string | null;
};

function runningJobId(job: JobState | null | undefined): string | null {
  return job && (job.status === "queued" || job.status === "running")
    ? job.id
    : null;
}

/**
 * Load one of a field's result routes and keep it up to date.
 *
 * It loads again when the demo date moves (DEMO_DATE_CHANGED). While a job
 * for the field is queued or running, it follows that job with useJob and
 * loads again once the job is done or failed. The job comes from pending_job,
 * or, while the field has no finished job yet (409), from the field's newest
 * run. A reload keeps showing the last data until the new answer is in. If
 * it fails with a network or server error, the data stays, reloadError says
 * why, and it tries again after RETRY_MS.
 *
 * load must be a function defined outside the component (getOverview, ...),
 * so it is the same on every render.
 */
export function useFieldResults<T extends MaybePending>(
  fieldId: string | undefined,
  load: (fieldId: string) => Promise<T>,
): FieldResults<T> {
  const [loaded, setLoaded] = useState<Loaded<T> | null>(null);
  // Bumped to load again: the demo date moved, the user started a job, or a
  // followed job finished
  const [reloads, setReloads] = useState(0);
  // The last followed job that finished, so each one reloads only once
  const [lastFinished, setLastFinished] = useState<string | null>(null);

  useEffect(() => {
    const reload = () => setReloads((n) => n + 1);
    window.addEventListener(DEMO_DATE_CHANGED, reload);
    window.addEventListener(RESULTS_RELOAD_EVENT, reload);
    return () => {
      window.removeEventListener(DEMO_DATE_CHANGED, reload);
      window.removeEventListener(RESULTS_RELOAD_EVENT, reload);
    };
  }, []);

  const current = loaded !== null && loaded.fieldId === fieldId ? loaded : null;
  const followed =
    current === null
      ? null
      : current.result.status === "ready"
        ? runningJobId(current.result.data.pending_job)
        : current.firstJobId;
  const { job } = useJob(followed);
  const finishedJobId =
    job !== null && (job.status === "done" || job.status === "failed")
      ? job.id
      : null;
  if (finishedJobId !== null && finishedJobId !== lastFinished) {
    // Set while rendering, so React renders again at once with both values
    setLastFinished(finishedJobId);
    setReloads((n) => n + 1);
  }

  useEffect(() => {
    if (!fieldId) return;
    let active = true;
    let retry: ReturnType<typeof setTimeout> | undefined;

    load(fieldId)
      .then((data) => {
        if (!active) return;
        const result = { status: "ready" as const, data };
        setLoaded({ fieldId, result, firstJobId: null });
      })
      .catch(async (err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 409) {
          const message = err.message;
          const result = {
            status: "no_results" as const,
            message,
            waiting: false,
          };
          // Keeps following the same job while the runs load again
          setLoaded((previous) => ({
            fieldId,
            result,
            firstJobId:
              previous?.fieldId === fieldId ? previous.firstJobId : null,
          }));
          // Follow the newest run, so the page fills in when it is done
          try {
            const runs = await getFieldRuns(fieldId);
            if (!active) return;
            // A run that finished since the 409 is followed too: useJob
            // sees it is done and the page loads again once
            const newest = runs[0];
            const firstJobId =
              newest && newest.status !== "failed" ? newest.id : null;
            setLoaded({ fieldId, result, firstJobId });
          } catch {
            // Without the runs the page only misses the automatic reload
          }
          return;
        }
        const message =
          err instanceof Error ? err.message : "Could not load.";
        // Keeps the last good data, and its pending job, on screen
        setLoaded((previous) =>
          previous?.fieldId === fieldId && previous.result.status === "ready"
            ? {
                ...previous,
                result: { ...previous.result, reloadError: message },
              }
            : {
                fieldId,
                result: { status: "error", message },
                firstJobId: null,
              },
        );
        // A network or server error can pass, a 4xx answer will not
        const lasting = err instanceof ApiError && err.status < 500;
        if (!lasting) {
          retry = setTimeout(() => setReloads((n) => n + 1), RETRY_MS);
        }
      });

    return () => {
      active = false;
      clearTimeout(retry);
    };
  }, [fieldId, load, reloads]);

  if (!fieldId) {
    return { status: "error", message: "No field in the address." };
  }
  if (current === null) return { status: "loading" };
  if (current.result.status === "no_results") {
    return { ...current.result, waiting: current.firstJobId !== null };
  }
  return current.result;
}
