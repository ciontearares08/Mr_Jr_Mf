import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";

import { Spinner } from "@/components/ui/spinner";
import {
  getTimeline,
  type DateRange,
  type Timeline,
  type TimelineStage,
} from "@/services/fieldData";

const DAY_MS = 86_400_000;

function parseIsoDay(iso: string): number {
  const [y, m, d] = iso.split("-").map(Number);
  return Date.UTC(y, (m || 1) - 1, d || 1);
}

function formatShortDate(iso: string): string {
  const dt = new Date(parseIsoDay(iso));
  return dt.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
}

function clampPct(pct: number): number {
  if (!Number.isFinite(pct)) return 0;
  return Math.max(0, Math.min(100, pct));
}

function computeAxis(stages: TimelineStage[], asOf: string) {
  const timestamps: number[] = [parseIsoDay(asOf)];
  for (const s of stages) {
    timestamps.push(parseIsoDay(s.start.min), parseIsoDay(s.start.max));
  }
  const minMs = Math.min(...timestamps);
  const maxMs = Math.max(...timestamps);
  const startMs = minMs - 3 * DAY_MS;
  const endMs = Math.max(maxMs + 3 * DAY_MS, startMs + DAY_MS);
  const spanMs = endMs - startMs;

  const toPct = (iso: string) =>
    clampPct(((parseIsoDay(iso) - startMs) / spanMs) * 100);

  return { startMs, endMs, toPct };
}

function statusBadge(status: TimelineStage["status"]): {
  label: string;
  className: string;
} {
  switch (status) {
    case "past":
      return {
        label: "Completed",
        className: "bg-muted text-muted-foreground border-border",
      };
    case "current":
      return {
        label: "Current stage",
        className: "bg-primary/15 text-primary border-primary/40 font-semibold",
      };
    case "upcoming":
    default:
      return {
        label: "Upcoming",
        className:
          "bg-background text-muted-foreground border-dashed border-border",
      };
  }
}

function StageRow({
  stage,
  toPct,
  asOfPct,
  asOfLabel,
}: {
  stage: TimelineStage;
  toPct: (iso: string) => number;
  asOfPct: number;
  // The demo date as the farmer reads it, for the line's tooltip
  asOfLabel: string;
}) {
  const range: DateRange = stage.start;
  const leftPct = toPct(range.min);
  const rightPct = toPct(range.max);
  const medianPct = toPct(range.median);
  const widthPct = Math.max(1.5, rightPct - leftPct);
  const badge = statusBadge(stage.status);

  const barColor =
    stage.status === "current"
      ? "bg-primary/70 border-primary"
      : stage.status === "past"
        ? "border-muted-foreground/60 bg-muted-foreground/40"
        : "border-border bg-secondary";

  return (
    <div
      className={`grid grid-cols-1 gap-3 rounded-lg border p-3 md:grid-cols-[240px_1fr] md:items-center ${
        stage.status === "current"
          ? "border-primary/60 bg-primary/5"
          : "border-border bg-card"
      }`}
    >
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium text-foreground">{stage.name}</span>
          <span className="rounded bg-muted px-1.5 py-0.5 font-mono text-xs text-muted-foreground">
            Zadoks {stage.zadoks}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span
            className={`rounded-full border px-2 py-0.5 ${badge.className}`}
          >
            {badge.label}
          </span>
          <span className="text-muted-foreground">
            {formatShortDate(range.min)} – {formatShortDate(range.max)} (med{" "}
            {formatShortDate(range.median)})
          </span>
        </div>

        {stage.note && (
          <p className="text-xs text-muted-foreground">{stage.note}</p>
        )}
      </div>

      <div className="relative h-9 w-full rounded bg-muted/50">
        <div
          title={`Demo date: ${asOfLabel}`}
          style={{ left: `${asOfPct}%` }}
          className="pointer-events-none absolute top-0 bottom-0 z-20 w-0.5 -translate-x-1/2 bg-amber-500"
        />

        <div
          style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
          title={`Earliest: ${range.min} · Median: ${range.median} · Latest: ${range.max}`}
          className={`absolute top-1/2 z-10 h-4 -translate-y-1/2 rounded border ${barColor}`}
        />

        <div
          style={{ left: `${medianPct}%` }}
          title={`Median date: ${range.median}`}
          className="pointer-events-none absolute top-1 bottom-1 z-20 w-1 -translate-x-1/2 rounded-full bg-foreground"
        />
      </div>
    </div>
  );
}

export default function FieldTimeline() {
  const { id } = useParams();
  const [data, setData] = useState<Timeline | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    getTimeline()
      .then((res) => {
        if (!active) return;
        setError(null);
        setData(res);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setData(null);
        setError(
          err instanceof Error ? err.message : "Failed to load timeline",
        );
      });

    return () => {
      active = false;
    };
  }, [id]);

  const loading = data === null && error === null;

  const axis = useMemo(() => {
    if (!data) return null;
    return computeAxis(data.stages, data.as_of);
  }, [data]);

  return (
    <section className="mx-auto max-w-5xl space-y-5 p-4 md:p-6">
      <header className="flex flex-wrap items-baseline justify-between gap-2 border-b pb-3">
        <div>
          <h1 className="text-3xl font-bold text-primary">Field Timeline</h1>
          <p className="text-sm text-muted-foreground">
            When each growth stage starts, from the earliest to the latest date
          </p>
        </div>

        {data && (
          <div className="text-sm text-muted-foreground">
            Demo date:{" "}
            <span className="font-medium text-foreground">
              {formatShortDate(data.as_of)} ({data.as_of})
            </span>
          </div>
        )}
      </header>

      <div className="flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-3 w-5 rounded border border-muted-foreground/60 bg-muted-foreground/40" />
          Over / past stage
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-3 w-5 rounded border border-primary bg-primary/70" />
          Current stage
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-3 w-5 rounded border border-border bg-secondary" />
          Upcoming stage
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-3.5 w-1 rounded-full bg-foreground" />
          Median date
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-3.5 w-0.5 bg-amber-500" />
          Demo date
        </span>
      </div>

      {loading && (
        <div className="flex min-h-40 items-center justify-center">
          <Spinner className="size-8 text-primary" />
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-destructive/50 bg-destructive/10 p-4 text-sm text-destructive"
        >
          Could not load timeline: {error}
        </div>
      )}

      {!loading && !error && data && axis && (
        <div className="space-y-2.5">
          {data.stages.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No growth stages available.
            </p>
          ) : (
            data.stages.map((stage) => (
              <StageRow
                key={stage.code}
                stage={stage}
                toPct={axis.toPct}
                asOfPct={axis.toPct(data.as_of)}
                asOfLabel={formatShortDate(data.as_of)}
              />
            ))
          )}
        </div>
      )}
    </section>
  );
}
