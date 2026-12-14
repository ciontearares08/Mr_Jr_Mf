import { useEffect, useState } from "react";

import { ApiError, getJob, type JobRead } from "@/services/fields";

// How often a job that is not finished yet is asked for again
export const JOB_POLL_MS = 3000;

export interface JobPoll {
  // The last answer of GET /jobs/{id}, null until the first one
  job: JobRead | null;
  // Why the job cannot be followed, or why the last ask did not work
  error: string | null;
  /* true when asking stopped for good without a finished job: the job does
    not exist for this user (404) or the user is logged out (401) */
  stopped: boolean;
}

/**
 * Follow a simulation job: ask GET /jobs/{id} every 3 seconds until it is done
 * or failed. Pass null to follow nothing.
 *
 * The next ask only starts when the previous answer is in, so a slow server
 * never gets two asks at once. A network or server error keeps the last
 * answer and tries again at the next tick, because the job keeps running on
 * the server. Only a 404 (the job does not exist, or is not this user's) or a
 * 401 (logged out) stops for good.
 */
export function useJob(
  jobId: string | null,
  intervalMs: number = JOB_POLL_MS,
): JobPoll {
  // Tagged with its job id, so a new job id never shows the old job's answer
  const [poll, setPoll] = useState<JobPoll & { jobId: string | null }>({
    jobId: null,
    job: null,
    error: null,
    stopped: false,
  });

  useEffect(() => {
    if (jobId === null) {
      return;
    }
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function ask(id: string) {
      try {
        const job = await getJob(id);
        if (cancelled) return;
        setPoll({ jobId: id, job, error: null, stopped: false });
        if (job.status === "done" || job.status === "failed") {
          return;
        }
      } catch (err) {
        if (cancelled) return;
        // A fetch that never got an answer throws a TypeError ("Failed to fetch")
        const message =
          err instanceof ApiError ? err.message : "Could not reach the server.";
        const final =
          err instanceof ApiError && (err.status === 404 || err.status === 401);
        setPoll((previous) => ({
          jobId: id,
          job: previous.jobId === id ? previous.job : null,
          error: final
            ? message
            : `${message} Trying again in ${intervalMs / 1000} seconds.`,
          stopped: final,
        }));
        if (final) {
          return;
        }
      }
      timer = setTimeout(() => void ask(id), intervalMs);
    }

    void ask(jobId);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [jobId, intervalMs]);

  return poll.jobId === jobId && jobId !== null
    ? { job: poll.job, error: poll.error, stopped: poll.stopped }
    : { job: null, error: null, stopped: false };
}
