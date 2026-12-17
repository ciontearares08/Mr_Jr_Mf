import { useEffect, useState } from "react";
import { CircleAlert, Hourglass, Play } from "lucide-react";
import { Link } from "react-router-dom";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import {
  triggerFieldResultsReload,
  type FieldResults,
} from "@/hooks/useFieldResults";
import { formatDay } from "@/lib/format";
import type { PendingJob } from "@/services/fieldData";
import { getField, queueFieldJob } from "@/services/fields";

/* True when the current user owns the field. Only the owner can start a
  simulation (POST /fields/{id}/jobs), so viewers do not see the button. */
function useIsFieldOwner(fieldId: string): boolean {
  const [owner, setOwner] = useState<{ fieldId: string; isOwner: boolean }>();

  useEffect(() => {
    let active = true;
    getField(fieldId)
      .then((field) => {
        if (active) setOwner({ fieldId, isOwner: field.role === "owner" });
      })
      // Without the field, the button stays hidden. The page shows the error.
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [fieldId]);

  return owner?.fieldId === fieldId && owner.isOwner;
}

/* Starts a new simulation of the field. The field pages then load again and
  follow the new job until it is done. */
function StartSimulationButton({
  fieldId,
  label,
}: {
  fieldId: string;
  label: string;
}) {
  const isOwner = useIsFieldOwner(fieldId);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleStart() {
    setStarting(true);
    setError(null);
    try {
      await queueFieldJob(Number(fieldId));
      triggerFieldResultsReload();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not start the simulation.",
      );
    } finally {
      setStarting(false);
    }
  }

  if (!isOwner) return null;
  return (
    <div className="mt-3 flex flex-col items-start gap-2">
      <Button
        type="button"
        size="sm"
        variant="outline"
        disabled={starting}
        onClick={handleStart}
      >
        <Play className="size-3.5" aria-hidden="true" />
        {starting ? "Starting..." : label}
      </Button>
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}

/* What a field page shows instead of its data: a spinner while loading, a
  note while the field has no finished job yet (409), or the error. Returns
  null when the data is ready. */
export function ResultsPlaceholder({
  result,
  what,
  fieldId,
}: {
  result: FieldResults<unknown>;
  // "overview", "timeline", for the error title
  what: string;
  fieldId?: string;
}) {
  switch (result.status) {
    case "ready":
      return null;
    case "loading":
      return (
        <div className="flex min-h-50 items-center justify-center">
          <Spinner className="size-8 text-primary" />
        </div>
      );
    case "no_results":
      return (
        <Alert>
          <Hourglass />
          <AlertTitle>No predictions for this field yet</AlertTitle>
          <AlertDescription>
            <p>
              {result.message}
              {result.waiting &&
                " This page fills in by itself when the run is done."}
            </p>
            {fieldId && !result.waiting && (
              <StartSimulationButton
                fieldId={fieldId}
                label="Start simulation"
              />
            )}
          </AlertDescription>
        </Alert>
      );
    case "error":
      return (
        <Alert variant="destructive">
          <CircleAlert />
          <AlertTitle>Could not load the {what}</AlertTitle>
          <AlertDescription>
            <p>{result.message}</p>
            <div className="mt-3">
              <Link
                to="/fields"
                className={buttonVariants({ variant: "outline", size: "sm" })}
              >
                Back to My Fields
              </Link>
            </div>
          </AlertDescription>
        </Alert>
      );
  }
}

/* A note above the data when loading it again failed. The data is the last
  answer that worked, and the hook tries again by itself. */
export function ReloadErrorNote({ message }: { message?: string }) {
  if (!message) return null;
  return (
    <Alert variant="destructive">
      <CircleAlert />
      <AlertTitle>Could not update this page</AlertTitle>
      <AlertDescription>
        {message} This page shows the last data that loaded and tries again in
        a few seconds.
      </AlertDescription>
    </Alert>
  );
}

/* A note above the data when a newer job than the one shown is queued,
  running or failed. The page reloads by itself once a running job is done. */
export function PendingJobNote({
  job,
  fieldId,
}: {
  job: PendingJob | null | undefined;
  fieldId?: string;
}) {
  if (!job) return null;
  const forDate = job.demo_date
    ? ` for ${formatDay(job.demo_date, "long")}`
    : "";
  if (job.status === "failed") {
    return (
      <Alert variant="destructive">
        <CircleAlert />
        <AlertTitle>The newest run{forDate} failed</AlertTitle>
        <AlertDescription>
          <p>
            {job.error ? `${job.error} ` : ""}This page shows the last run that
            finished.
          </p>
          {fieldId && (
            <StartSimulationButton fieldId={fieldId} label="Retry simulation" />
          )}
        </AlertDescription>
      </Alert>
    );
  }
  if (job.status === "queued" || job.status === "running") {
    return (
      <Alert>
        <Spinner />
        <AlertTitle>Updating the predictions{forDate}</AlertTitle>
        <AlertDescription>
          This page shows the last run that finished and updates by itself when
          the new one is done.
        </AlertDescription>
      </Alert>
    );
  }
  return null;
}
