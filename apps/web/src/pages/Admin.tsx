import { useCallback, useEffect, useState } from "react";
import { CircleAlert, RefreshCw } from "lucide-react";
import { Link } from "react-router-dom";

import DemoClock from "@/components/DemoClock";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  getAdminPage,
  type AdminError,
  type AdminField,
  type AdminJob,
  type AdminOverview,
} from "@/services/admin";
import { ApiError, DEMO_DATE_CHANGED } from "@/services/fields";

type Data = Awaited<ReturnType<typeof getAdminPage>>;

type Loaded =
  | { status: "loading" }
  | { status: "ready"; data: Data }
  | { status: "error"; message: string };

// A waiting run older than this means the worker is stuck or stopped
const STUCK_MINUTES = 15;

function formatDateTime(value: string | null | undefined): string {
  if (!value) return "Never";
  return new Date(value).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatDate(value: string | null | undefined): string {
  if (!value) return "";
  return new Date(`${value}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function minutesSince(value: string | null | undefined): number | null {
  if (!value) return null;
  return (Date.now() - new Date(value).getTime()) / 60_000;
}

function fieldLabel(id: number, name: string | null | undefined): string {
  return name ? `${name} (#${id})` : `Field #${id}`;
}

/**
 * The admin page (/admin): counts, the worker, the jobs and their errors, and
 * in demo mode every field. Only the presenter gets the data. Everyone else
 * sees the 403 message of the API.
 */
export default function Admin() {
  const [loaded, setLoaded] = useState<Loaded>({ status: "loading" });

  const load = useCallback(() => {
    getAdminPage()
      .then((data) => setLoaded({ status: "ready", data }))
      .catch((error: unknown) =>
        setLoaded({
          status: "error",
          message:
            error instanceof ApiError && error.status === 403
              ? "Only the admin can open this page."
              : error instanceof Error
                ? error.message
                : "The admin page could not be loaded.",
        }),
      );
  }, []);

  useEffect(() => {
    load();
    // A demo date move queues a job for every field, so show the new jobs
    window.addEventListener(DEMO_DATE_CHANGED, load);
    return () => window.removeEventListener(DEMO_DATE_CHANGED, load);
  }, [load]);

  if (loaded.status === "loading") {
    return (
      <div className="flex justify-center py-12">
        <Spinner />
      </div>
    );
  }
  if (loaded.status === "error") {
    return (
      <Alert variant="destructive">
        <CircleAlert />
        <AlertTitle>No admin page</AlertTitle>
        <AlertDescription>{loaded.message}</AlertDescription>
      </Alert>
    );
  }

  const { overview, jobs, errors, fields } = loaded.data;
  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold text-primary">Admin</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {overview.demo_mode
              ? "Demo mode is on: you can open every field as a viewer."
              : "Demo mode is off: you see counts and errors, but not other people's fields."}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <DemoClock isPresenter />
          <Button variant="outline" onClick={load}>
            <RefreshCw /> Reload
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <CountsCard overview={overview} />
        <WorkerCard overview={overview} />
      </div>
      <JobsCard jobs={jobs} />
      <ErrorsCard errors={errors} />
      {fields && <FieldsCard fields={fields} />}
    </section>
  );
}

function Detail({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex justify-between gap-4 py-2 text-sm">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right font-medium">{children}</dd>
    </div>
  );
}

function CountsCard({ overview }: { overview: AdminOverview }) {
  const { jobs } = overview;
  return (
    <Card>
      <CardHeader>
        <CardTitle>The app</CardTitle>
        <CardDescription>Counts over every user and field.</CardDescription>
      </CardHeader>
      <CardContent>
        <dl className="divide-y">
          <Detail label="Demo date">{formatDate(overview.demo_date)}</Detail>
          <Detail label="Users">
            {overview.users} ({overview.verified_users} confirmed)
          </Detail>
          <Detail label="Fields">{overview.fields}</Detail>
          <Detail label="Jobs">
            {jobs.queued} queued, {jobs.running} running, {jobs.done} done,{" "}
            {jobs.failed} failed
          </Detail>
        </dl>
      </CardContent>
    </Card>
  );
}

function WorkerCard({ overview }: { overview: AdminOverview }) {
  const { worker } = overview;
  const waited = minutesSince(worker.oldest_queued_at);
  const stuck = waited !== null && waited > STUCK_MINUTES;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Worker</CardTitle>
        <CardDescription>
          The worker runs the simulations. These times come from its runs.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {stuck && (
          <Alert variant="destructive">
            <CircleAlert />
            <AlertTitle>The worker looks stopped</AlertTitle>
            <AlertDescription>
              A run has waited {Math.round(waited)} minutes. Look at the
              worker's log.
            </AlertDescription>
          </Alert>
        )}
        <dl className="divide-y">
          <Detail label="Runs waiting">{worker.queued_runs}</Detail>
          <Detail label="Runs running">{worker.running_runs}</Detail>
          <Detail label="Oldest waiting run">
            {worker.oldest_queued_at
              ? formatDateTime(worker.oldest_queued_at)
              : "None waiting"}
          </Detail>
          <Detail label="Last run started">
            {formatDateTime(worker.last_started_at)}
          </Detail>
          <Detail label="Last run finished">
            {formatDateTime(worker.last_finished_at)}
          </Detail>
        </dl>
      </CardContent>
    </Card>
  );
}

function FieldLink({ id, name }: { id: number; name?: string | null }) {
  const label = fieldLabel(id, name);
  // Without a name, demo mode is off and the admin cannot open the field
  return name ? (
    <Link to={`/fields/${id}`} className="underline underline-offset-2">
      {label}
    </Link>
  ) : (
    <>{label}</>
  );
}

function JobsCard({ jobs }: { jobs: AdminJob[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Newest jobs</CardTitle>
        <CardDescription>
          The last {jobs.length} simulation jobs of every field.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Field</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Demo date</TableHead>
              <TableHead className="text-right">Runs</TableHead>
              <TableHead>Queued</TableHead>
              <TableHead>Finished</TableHead>
              <TableHead>Error</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {jobs.map((job) => (
              <TableRow key={job.id}>
                <TableCell>
                  <FieldLink id={job.field_id} name={job.field_name} />
                </TableCell>
                <TableCell>{job.status}</TableCell>
                <TableCell>{formatDate(job.demo_date)}</TableCell>
                <TableCell className="text-right">
                  {job.n_runs}
                  {job.n_failed > 0 && ` (${job.n_failed} failed)`}
                </TableCell>
                <TableCell>{formatDateTime(job.created_at)}</TableCell>
                <TableCell>
                  {job.finished_at ? formatDateTime(job.finished_at) : ""}
                </TableCell>
                <TableCell
                  className="max-w-64 truncate"
                  title={job.error ?? ""}
                >
                  {job.error ?? ""}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function ErrorsCard({ errors }: { errors: AdminError[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Errors</CardTitle>
        <CardDescription>
          The newest failed runs. The full logs are in Cloud Logging.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {errors.length === 0 ? (
          <p className="text-sm text-muted-foreground">No failed runs.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>When</TableHead>
                <TableHead>Field</TableHead>
                <TableHead>Season</TableHead>
                <TableHead className="text-right">Attempts</TableHead>
                <TableHead>Error</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {errors.map((error, index) => (
                <TableRow key={`${error.job_id}-${error.season}-${index}`}>
                  <TableCell>{formatDateTime(error.finished_at)}</TableCell>
                  <TableCell>
                    <FieldLink id={error.field_id} name={error.field_name} />
                  </TableCell>
                  <TableCell>{error.season}</TableCell>
                  <TableCell className="text-right">{error.attempts}</TableCell>
                  <TableCell
                    className="max-w-96 whitespace-normal"
                    title={error.error}
                  >
                    {error.error}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function FieldsCard({ fields }: { fields: AdminField[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Every field</CardTitle>
        <CardDescription>
          Only in demo mode. You open other people's fields as a viewer.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Field</TableHead>
              <TableHead>Owners</TableHead>
              <TableHead className="text-right">Members</TableHead>
              <TableHead className="text-right">Area (ha)</TableHead>
              <TableHead>Last job</TableHead>
              <TableHead>Created</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {fields.map((field) => (
              <TableRow key={field.id}>
                <TableCell>
                  <FieldLink id={field.id} name={field.name} />
                </TableCell>
                <TableCell>{field.owners.join(", ")}</TableCell>
                <TableCell className="text-right">{field.members}</TableCell>
                <TableCell className="text-right">
                  {field.area_ha.toFixed(1)}
                </TableCell>
                <TableCell>{field.last_job_status ?? "No job"}</TableCell>
                <TableCell>{formatDateTime(field.created_at)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}
