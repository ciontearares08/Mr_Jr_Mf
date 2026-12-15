import { useEffect, useState, type ReactNode } from "react";
import { useParams } from "react-router-dom";
import { CircleAlert, Info } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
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
  getTechnicalDetails,
  type JobSummary,
  type Overview,
  type RunRead,
  type SourceInfo,
  type TechnicalDetails,
} from "@/services/technical";

function formatDate(date: string | null | undefined): string {
  if (!date) return "None";
  return new Date(`${date}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function formatDateTime(value: string | null | undefined): string {
  if (!value) return "None";
  return new Date(value).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatRuntime(ms: number | null | undefined): string {
  return ms == null ? "None" : `${(ms / 1000).toFixed(1)} s`;
}

function formatYield(kgHa: number | null): string {
  return kgHa == null ? "None" : `${Math.round(kgHa).toLocaleString("en-GB")}`;
}

// One label and value row of a details list
function Detail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-1 gap-1 py-2 sm:grid-cols-3 sm:gap-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="text-sm break-words sm:col-span-2">{children}</dd>
    </div>
  );
}

function sowingText(overview: Overview): string {
  const { sowing } = overview.field;
  if (sowing.window_start && sowing.window_end) {
    const median = sowing.date
      ? `, APSIM sowed on ${formatDate(sowing.date)} (median over the runs)`
      : "";
    return `Window ${formatDate(sowing.window_start)} to ${formatDate(sowing.window_end)}${median}`;
  }
  return `Fixed date ${formatDate(sowing.date)}`;
}

function JobCard({
  summary,
  runs,
  overview,
}: {
  summary: JobSummary;
  runs: RunRead[];
  overview: Overview | null;
}) {
  const finished = runs.filter((run) => run.status === "done").length;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Prediction job</CardTitle>
        <CardDescription>
          The newest finished simulation of this field and its inputs.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <dl className="divide-y">
          <Detail label="Job id">
            <span className="font-mono text-xs">{summary.id}</span>
          </Detail>
          <Detail label="Demo date">{formatDate(summary.demo_date)}</Detail>
          {overview && (
            <>
              <Detail label="Sowing">{sowingText(overview)}</Detail>
              <Detail label="Weather cell (DMI 10 km grid)">
                {overview.field.cell_id ?? "None"}
              </Detail>
              <Detail label="Field area">
                {overview.field.area_ha.toFixed(2)} ha
              </Detail>
            </>
          )}
          <Detail label="Ensemble runs">
            {finished} of {summary.n_runs} finished
          </Detail>
          <Detail label="Longest APSIM run">
            {formatRuntime(summary.runtime_ms)}
          </Detail>
          <Detail label="Queued">{formatDateTime(summary.created_at)}</Detail>
          <Detail label="Finished">
            {formatDateTime(summary.finished_at)}
          </Detail>
          {overview && (
            <Detail label="Results stale">
              {overview.stage.stale
                ? "Yes, they are from another demo date or an older sim output"
                : "No"}
            </Detail>
          )}
        </dl>
      </CardContent>
    </Card>
  );
}

function RunsCard({ runs }: { runs: RunRead[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Runs of the job</CardTitle>
        <CardDescription>
          One APSIM run per past weather season. Each run uses the observed
          weather up to the demo date, then the weather of its season.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Weather season</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Sowing date (APSIM)</TableHead>
              <TableHead className="text-right">Final yield (kg/ha)</TableHead>
              <TableHead className="text-right">Run time</TableHead>
              <TableHead>Error</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {runs.map((run) => (
              <TableRow key={run.season}>
                <TableCell>{run.season}</TableCell>
                <TableCell>{run.status}</TableCell>
                <TableCell>{formatDate(run.sowing_date)}</TableCell>
                <TableCell className="text-right">
                  {formatYield(run.final_yield)}
                </TableCell>
                <TableCell className="text-right">
                  {formatRuntime(run.runtime_ms)}
                </TableCell>
                <TableCell
                  className="max-w-64 truncate"
                  title={run.error ?? ""}
                >
                  {run.error ?? ""}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function ModelCard({
  overview,
  runs,
}: {
  overview: Overview;
  runs: RunRead[];
}) {
  const yieldRange = overview.metrics.predicted_yield.value;
  const seasons = runs.map((run) => run.season).sort();
  return (
    <Card>
      <CardHeader>
        <CardTitle>Model</CardTitle>
        <CardDescription>What the API returns about the model.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <dl className="divide-y">
          <Detail label="Crop">{overview.field.crop}</Detail>
          <Detail label="Ensemble seasons">
            {seasons.length > 0
              ? `${seasons[0]} to ${seasons[seasons.length - 1]} (${seasons.length})`
              : "None"}
          </Detail>
          <Detail label="Predicted yield (min, median, max)">
            {yieldRange
              ? `${formatYield(yieldRange.min)}, ${formatYield(yieldRange.median)}, ${formatYield(yieldRange.max)} ${overview.metrics.predicted_yield.unit}`
              : "None"}
          </Detail>
        </dl>
        <Alert>
          <Info />
          <AlertDescription>
            The API does not return the APSIM version, the cultivar or the soil
            profile yet, so they are not shown here.
          </AlertDescription>
        </Alert>
      </CardContent>
    </Card>
  );
}

function SourcesCard({ overview }: { overview: Overview }) {
  const sources: [string, SourceInfo | null, string][] = [
    ["APSIM results: stages", overview.stage, "No data"],
    ["APSIM results: yield", overview.metrics.predicted_yield, "No data"],
    ["APSIM results: leaf area index", overview.metrics.lai, "No data"],
    ["APSIM results: soil water", overview.metrics.paw, "No data"],
    ["Alerts", overview.alerts, "No data"],
    ["DMI weather", overview.weather, "No stored day for the demo date"],
    ["Satellite (Sentinel-2)", overview.satellite, "Not available yet"],
  ];
  return (
    <Card>
      <CardHeader>
        <CardTitle>Data sources</CardTitle>
        <CardDescription>
          When each source was last updated, and whether it is too old to trust
          on {formatDate(overview.as_of)}.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Source</TableHead>
              <TableHead>Updated</TableHead>
              <TableHead>Stale</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {sources.map(([name, info, missing]) => (
              <TableRow key={name}>
                <TableCell>{name}</TableCell>
                <TableCell>
                  {info ? formatDateTime(info.updated_at) : missing}
                </TableCell>
                <TableCell>{info ? (info.stale ? "Yes" : "No") : ""}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function HistoryCard({ history }: { history: JobSummary[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Run history</CardTitle>
        <CardDescription>
          The last 20 jobs of this field, newest first.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Queued</TableHead>
              <TableHead>Demo date</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Runs</TableHead>
              <TableHead className="text-right">Longest run</TableHead>
              <TableHead>Finished</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {history.map((job) => (
              <TableRow key={job.id}>
                <TableCell>{formatDateTime(job.created_at)}</TableCell>
                <TableCell>{formatDate(job.demo_date)}</TableCell>
                <TableCell>{job.status}</TableCell>
                <TableCell className="text-right">{job.n_runs}</TableCell>
                <TableCell className="text-right">
                  {formatRuntime(job.runtime_ms)}
                </TableCell>
                <TableCell>{formatDateTime(job.finished_at)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

export default function FieldTechnical() {
  const { id } = useParams();
  // The result is kept with the field id it is for, so a new id shows the spinner
  const [result, setResult] = useState<{
    id: string | undefined;
    data?: TechnicalDetails;
    error?: string;
  } | null>(null);

  useEffect(() => {
    let cancelled = false;
    const fieldId = Number(id);
    const load = Number.isInteger(fieldId)
      ? getTechnicalDetails(fieldId)
      : Promise.reject(new Error("This is not a field address."));
    load
      .then((data) => {
        if (!cancelled) setResult({ id, data });
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setResult({
            id,
            error:
              err instanceof Error ? err.message : "Failed to load the details",
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [id]);

  const current = result?.id === id ? result : null;
  const error = current?.error;
  const data = current?.data;

  if (error) {
    return (
      <Alert variant="destructive">
        <CircleAlert />
        <AlertTitle>Error loading the technical details: {error}</AlertTitle>
      </Alert>
    );
  }

  if (!data) {
    return (
      <div className="flex min-h-50 items-center justify-center">
        <Spinner className="size-8 text-primary" />
      </div>
    );
  }

  const { history, summary, job, overview, noResults } = data;

  return (
    <section className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold text-primary">Technical details</h1>
        <p className="mt-2 text-base text-muted-foreground">
          How the prediction
          {overview ? ` for ${overview.field.name}` : ""} was made.
          {overview ? ` As of ${formatDate(overview.as_of)}.` : ""}
        </p>
      </div>

      {(noResults || !summary || !job) && (
        <Alert>
          <CircleAlert />
          <AlertTitle>No finished simulation yet</AlertTitle>
          <AlertDescription>
            {noResults ?? "This field has no finished simulation yet."}
          </AlertDescription>
        </Alert>
      )}

      {overview?.pending_job && (
        <Alert>
          <Info />
          <AlertTitle>A newer job is {overview.pending_job.status}</AlertTitle>
          <AlertDescription>
            {overview.pending_job.error ??
              "The details below are from the newest finished job."}
          </AlertDescription>
        </Alert>
      )}

      {summary && job && (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
          <JobCard summary={summary} runs={job.runs} overview={overview} />
          {overview && <ModelCard overview={overview} runs={job.runs} />}
        </div>
      )}

      {job && <RunsCard runs={job.runs} />}

      {overview && <SourcesCard overview={overview} />}

      {history.length > 0 && <HistoryCard history={history} />}
    </section>
  );
}
