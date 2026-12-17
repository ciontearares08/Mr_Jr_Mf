import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import {
  CheckCircle2,
  CircleAlert,
  Droplets,
  Sprout,
  Trash2,
} from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useJob } from "@/hooks/useJob";
import {
  createFieldEvent,
  deleteFieldEvent,
  listFieldEvents,
  type EventType,
  type FieldEventRead,
} from "@/services/events";
import {
  DEMO_DATE_CHANGED,
  getDemoDate,
  getField,
  type FieldRead,
} from "@/services/fields";

const SEASON_START = "2025-09-01";
const LIMITS: Record<EventType, { max: number; unit: string; label: string }> =
  {
    irrigation: { max: 100, unit: "mm", label: "Irrigation" },
    fertiliser: { max: 300, unit: "kg N/ha", label: "Fertiliser" },
  };

function formatDate(iso: string): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

type LoadedState =
  | { status: "loading"; fieldId?: string }
  | { status: "error"; fieldId: string; message: string }
  | {
      status: "ready";
      fieldId: string;
      field: FieldRead;
      events: FieldEventRead[];
      demoDate: string;
    };

export default function FieldActions() {
  const { id } = useParams();
  // Key by field id so switching fields resets activeJobId, form inputs, and errors
  return <FieldActionsView key={id ?? ""} id={id} />;
}

function FieldActionsView({ id }: { id: string | undefined }) {
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);
  const [loaded, setLoaded] = useState<LoadedState>({ status: "loading" });
  const [reloads, setReloads] = useState(0);

  // Form state (owner only)
  const [type, setType] = useState<EventType>("irrigation");
  const [date, setDate] = useState("");
  const [amount, setAmount] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  // Track the simulation job queued by the latest add/delete (NFR-07)
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const { job } = useJob(activeJobId);

  useEffect(() => {
    const bump = () => setReloads((n) => n + 1);
    window.addEventListener(DEMO_DATE_CHANGED, bump);
    return () => window.removeEventListener(DEMO_DATE_CHANGED, bump);
  }, []);

  const numericId = Number(id);
  const validId = Boolean(id) && Number.isInteger(numericId);

  useEffect(() => {
    if (!id || !validId) return;
    let active = true;
    Promise.all([getField(id), listFieldEvents(id), getDemoDate()])
      .then(([field, events, demoDate]) => {
        if (!active) return;
        setLoaded({ status: "ready", fieldId: id, field, events, demoDate });
        setDate((prev) => prev || demoDate);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setLoaded({
          status: "error",
          fieldId: id,
          message:
            err instanceof Error
              ? err.message
              : "Could not load recorded actions.",
        });
      });
    return () => {
      active = false;
    };
  }, [id, numericId, validId, reloads]);

  const currentLoaded: LoadedState = !validId
    ? {
        status: "error",
        fieldId: id ?? "",
        message: "This is not a valid field address.",
      }
    : loaded.fieldId === id
      ? loaded
      : { status: "loading" };

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!id || currentLoaded.status !== "ready") return;
    setFormError(null);

    const parsedAmount = Number(amount);
    const limit = LIMITS[type];
    if (!Number.isFinite(parsedAmount) || parsedAmount <= 0) {
      setFormError("Enter a positive amount.");
      return;
    }
    if (parsedAmount > limit.max) {
      setFormError(
        `${limit.label} amount cannot exceed ${limit.max} ${limit.unit}.`,
      );
      return;
    }
    if (!date || date < SEASON_START || date > currentLoaded.demoDate) {
      setFormError(
        `Date must be between ${formatDate(SEASON_START)} and the demo date (${formatDate(currentLoaded.demoDate)}).`,
      );
      return;
    }

    setSubmitting(true);
    try {
      const created = await createFieldEvent(id, {
        type,
        date,
        amount: parsedAmount,
      });
      if (!mountedRef.current) return;
      setAmount("");
      setActiveJobId(created.job_id);
      setReloads((n) => n + 1);
    } catch (err) {
      if (!mountedRef.current) return;
      setFormError(
        err instanceof Error ? err.message : "Could not record action.",
      );
    } finally {
      if (mountedRef.current) setSubmitting(false);
    }
  }

  async function handleDelete(eventId: number) {
    if (!id) return;
    setFormError(null);
    setDeletingId(eventId);
    try {
      const deleted = await deleteFieldEvent(id, eventId);
      if (!mountedRef.current) return;
      setActiveJobId(deleted.job_id);
      setReloads((n) => n + 1);
    } catch (err) {
      if (!mountedRef.current) return;
      setFormError(
        err instanceof Error ? err.message : "Could not delete action.",
      );
    } finally {
      if (mountedRef.current) setDeletingId(null);
    }
  }

  const isOwner =
    currentLoaded.status === "ready" && currentLoaded.field.role === "owner";
  const limit = LIMITS[type];

  return (
    <section className="mx-auto max-w-4xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-3xl font-bold text-primary">
            Agricultural Actions
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Recorded irrigation and fertiliser applications used by APSIM to
            update crop predictions.
          </p>
        </div>
        {id && (
          <Link
            to={`/fields/${encodeURIComponent(id)}`}
            className={buttonVariants({ variant: "outline", size: "sm" })}
          >
            Back to Overview
          </Link>
        )}
      </div>

      {/* Live simulation status after recording/deleting an action (NFR-07) */}
      {job && (job.status === "queued" || job.status === "running") && (
        <Alert>
          <Spinner />
          <AlertTitle>Updating predictions</AlertTitle>
          <AlertDescription>
            A new APSIM simulation is running with your updated actions.
            Previous predictions are not marked as updated until it finishes.
          </AlertDescription>
        </Alert>
      )}
      {job && job.status === "done" && (
        <Alert>
          <CheckCircle2 className="text-primary" />
          <AlertTitle>Predictions updated</AlertTitle>
          <AlertDescription>
            The simulation finished with your latest actions.{" "}
            {id && (
              <Link
                to={`/fields/${encodeURIComponent(id)}`}
                className="font-medium underline underline-offset-4"
              >
                View updated overview
              </Link>
            )}
          </AlertDescription>
        </Alert>
      )}
      {job && job.status === "failed" && (
        <Alert variant="destructive">
          <CircleAlert />
          <AlertTitle>Simulation update failed</AlertTitle>
          <AlertDescription>
            {job.error ? `${job.error} ` : ""}Previous results have not been
            replaced.
          </AlertDescription>
        </Alert>
      )}

      {currentLoaded.status === "loading" && (
        <div className="flex min-h-40 items-center justify-center">
          <Spinner className="size-8 text-primary" />
        </div>
      )}

      {currentLoaded.status === "error" && (
        <Alert variant="destructive">
          <CircleAlert />
          <AlertTitle>Could not load actions</AlertTitle>
          <AlertDescription>{currentLoaded.message}</AlertDescription>
        </Alert>
      )}

      {currentLoaded.status === "ready" && (
        <>
          {isOwner && (
            <Card>
              <CardHeader>
                <CardTitle>Log an action</CardTitle>
                <CardDescription>
                  Saving an action queues a new APSIM simulation up to the
                  current demo date ({formatDate(currentLoaded.demoDate)}).
                  {currentLoaded.field.sowing_window &&
                    " Actions logged before sowing are added directly to the soil."}
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form
                  onSubmit={handleSubmit}
                  className="grid grid-cols-1 gap-4 sm:grid-cols-4 sm:items-end"
                >
                  <div className="space-y-1.5">
                    <label
                      htmlFor="action-type"
                      className="text-sm font-medium"
                    >
                      Action type
                    </label>
                    <select
                      id="action-type"
                      value={type}
                      onChange={(e) => setType(e.target.value as EventType)}
                      className="h-8 w-full min-w-0 rounded-lg border border-input bg-transparent px-2.5 py-1 text-base transition-colors outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:text-sm dark:bg-input/30"
                    >
                      <option
                        value="irrigation"
                        className="bg-popover text-popover-foreground"
                      >
                        Irrigation (mm)
                      </option>
                      <option
                        value="fertiliser"
                        className="bg-popover text-popover-foreground"
                      >
                        Fertiliser (kg N/ha)
                      </option>
                    </select>
                  </div>

                  <div className="space-y-1.5">
                    <label
                      htmlFor="action-date"
                      className="text-sm font-medium"
                    >
                      Date
                    </label>
                    <Input
                      id="action-date"
                      type="date"
                      min={SEASON_START}
                      max={currentLoaded.demoDate}
                      value={date}
                      onChange={(e) => setDate(e.target.value)}
                      required
                    />
                  </div>

                  <div className="space-y-1.5">
                    <label
                      htmlFor="action-amount"
                      className="text-sm font-medium"
                    >
                      Amount ({limit.unit})
                    </label>
                    <Input
                      id="action-amount"
                      type="number"
                      min="0.01"
                      max={limit.max}
                      step="0.01"
                      placeholder={type === "irrigation" ? "e.g. 25" : "e.g. 80"}
                      value={amount}
                      onChange={(e) => setAmount(e.target.value)}
                      required
                    />
                  </div>

                  <Button type="submit" disabled={submitting}>
                    {submitting ? "Saving..." : "Save action"}
                  </Button>
                </form>

                {formError && (
                  <p className="mt-3 text-sm text-destructive" role="alert">
                    {formError}
                  </p>
                )}

                <p className="mt-3 text-xs text-muted-foreground">
                  Logging a spring fertiliser application (from 1 Feb onwards)
                  replaces the model&apos;s default 150 kg N/ha spring dose.
                  Irrigation is added to the daily water balance on the logged
                  date.
                </p>
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle>Recorded actions</CardTitle>
              <CardDescription>
                {currentLoaded.events.length === 0
                  ? "No actions recorded for this field yet."
                  : `${currentLoaded.events.length} action${currentLoaded.events.length === 1 ? "" : "s"} recorded for this field.`}
              </CardDescription>
            </CardHeader>
            {currentLoaded.events.length > 0 && (
              <CardContent>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Date</TableHead>
                      <TableHead>Action</TableHead>
                      <TableHead>Amount</TableHead>
                      <TableHead>Logged by</TableHead>
                      {isOwner && (
                        <TableHead className="text-right">
                          <span className="sr-only">Delete</span>
                        </TableHead>
                      )}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {currentLoaded.events.map((ev) => {
                      const afterDemo = ev.date > currentLoaded.demoDate;
                      return (
                        <TableRow key={ev.id}>
                          <TableCell className="whitespace-nowrap">
                            {formatDate(ev.date)}
                            {afterDemo && (
                              <span className="ml-2 rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                                After demo date
                              </span>
                            )}
                          </TableCell>
                          <TableCell>
                            <span className="inline-flex items-center gap-1.5 font-medium">
                              {ev.type === "irrigation" ? (
                                <Droplets
                                  className="size-4 text-sky-600 dark:text-sky-400"
                                  aria-hidden="true"
                                />
                              ) : (
                                <Sprout
                                  className="size-4 text-emerald-600 dark:text-emerald-400"
                                  aria-hidden="true"
                                />
                              )}
                              {LIMITS[ev.type].label}
                            </span>
                          </TableCell>
                          <TableCell className="font-mono">
                            {ev.amount} {ev.unit}
                          </TableCell>
                          <TableCell className="text-muted-foreground">
                            {ev.created_by_email ?? "Former member"}
                          </TableCell>
                          {isOwner && (
                            <TableCell className="text-right">
                              <Button
                                type="button"
                                variant="ghost"
                                size="sm"
                                disabled={deletingId === ev.id}
                                onClick={() => handleDelete(ev.id)}
                                aria-label={`Delete ${ev.type} on ${ev.date}`}
                              >
                                <Trash2 className="size-4 text-destructive" />
                              </Button>
                            </TableCell>
                          )}
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              </CardContent>
            )}
          </Card>
        </>
      )}
    </section>
  );
}
