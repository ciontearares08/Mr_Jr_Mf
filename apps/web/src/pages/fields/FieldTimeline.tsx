import { useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { ChevronDown, ChevronRight } from "lucide-react";

import {
  PendingJobNote,
  ReloadErrorNote,
  ResultsPlaceholder,
} from "@/components/overview/ResultsStatus";
import StaleBadge from "@/components/StaleBadge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useFieldResults } from "@/hooks/useFieldResults";
import { dayToTime, formatAxisDay, formatDay } from "@/lib/format";
import {
  getTimeline,
  type DateRange,
  type TimelineStage,
} from "@/services/fieldData";

const DAY_MS = 86_400_000;
// Empty days before the first and after the last date on the axis, so the
// dots and labels at the ends are not cut off
const PAD_BEFORE_DAYS = 10;
const PAD_AFTER_DAYS = 14;
// Month labels nearer to the ends than this (in % of the axis) are left out,
// because they would overlap the edge
const MONTH_LABEL_MIN_PCT = 2;
const MONTH_LABEL_MAX_PCT = 96;
// A date label further right than this (in %) goes on the left of its dot,
// so it stays inside the row
const FLIP_LABEL_PCT = 82;
// The narrowest range bar, in %, so a range of one or two days stays visible
const MIN_BAR_PCT = 0.8;

// "15 Mar", from a day such as "2026-03-15"
function formatShortDate(day: string): string {
  return formatAxisDay(dayToTime(day));
}

function clampPct(pct: number): number {
  if (!Number.isFinite(pct)) return 0;
  return Math.max(0, Math.min(100, pct));
}

type MonthTick = {
  key: string;
  label: string;
  pct: number;
};

function computeAxis(stages: TimelineStage[], asOf: string) {
  const timestamps: number[] = [dayToTime(asOf)];
  for (const s of stages) {
    timestamps.push(dayToTime(s.start.min), dayToTime(s.start.max));
  }
  const minMs = Math.min(...timestamps);
  const maxMs = Math.max(...timestamps);
  const startMs = minMs - PAD_BEFORE_DAYS * DAY_MS;
  const endMs = maxMs + PAD_AFTER_DAYS * DAY_MS;
  const spanMs = endMs - startMs;

  const toPct = (iso: string) =>
    clampPct(((dayToTime(iso) - startMs) / spanMs) * 100);

  // A tick on the 1st of every month on the axis. Date.UTC carries a month
  // past December into the next year, so month can count on past 11.
  const months: MonthTick[] = [];
  const first = new Date(startMs);
  const year = first.getUTCFullYear();
  let month =
    first.getUTCDate() === 1 ? first.getUTCMonth() : first.getUTCMonth() + 1;
  let tick = Date.UTC(year, month, 1);
  while (tick <= endMs) {
    const pct = ((tick - startMs) / spanMs) * 100;
    if (pct >= MONTH_LABEL_MIN_PCT && pct <= MONTH_LABEL_MAX_PCT) {
      const label = new Date(tick).toLocaleDateString("en-GB", {
        month: "short",
        timeZone: "UTC",
      });
      months.push({ key: String(tick), label, pct });
    }
    month += 1;
    tick = Date.UTC(year, month, 1);
  }

  return { startMs, endMs, toPct, months };
}

function statusStyle(status: TimelineStage["status"]) {
  switch (status) {
    case "past":
      return {
        label: "Completed",
        dot: "bg-muted-foreground/70",
        bar: "bg-muted-foreground/30 border-muted-foreground/50",
        medianDot: "bg-muted-foreground",
        badge: "bg-muted text-muted-foreground border-border",
      };
    case "current":
      return {
        label: "Current stage",
        dot: "bg-primary ring-2 ring-primary/30",
        bar: "bg-primary/25 border-primary",
        medianDot: "bg-primary",
        badge: "bg-primary/15 text-primary border-primary/40 font-semibold",
      };
    case "upcoming":
    default:
      return {
        label: "Upcoming",
        dot: "border border-muted-foreground/60 bg-background",
        bar: "bg-sky-500/20 border-sky-600/50 dark:border-sky-400/50",
        medianDot: "bg-sky-600 dark:bg-sky-400",
        badge: "bg-background text-muted-foreground border-dashed border-border",
      };
  }
}

function StageRow({
  stage,
  toPct,
  months,
  expanded,
  onToggle,
}: {
  stage: TimelineStage;
  toPct: (iso: string) => number;
  months: MonthTick[];
  expanded: boolean;
  onToggle: () => void;
}) {
  const range: DateRange = stage.start;
  const leftPct = toPct(range.min);
  const rightPct = toPct(range.max);
  const medianPct = toPct(range.median);
  const isPoint = range.min === range.max;
  const widthPct = Math.max(MIN_BAR_PCT, rightPct - leftPct);
  const style = statusStyle(stage.status);
  const labelOnLeft = (isPoint ? medianPct : rightPct) > FLIP_LABEL_PCT;

  return (
    <div
      className={
        stage.status === "current"
          ? "bg-primary/[0.04] transition-colors"
          : "transition-colors hover:bg-muted/30"
      }
    >
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={expanded}
        className="grid w-full grid-cols-1 items-center gap-2 px-3 py-2 text-left md:grid-cols-[210px_1fr] md:gap-4"
      >
        {/* Left: compact stage label */}
        <div className="flex min-w-0 items-center gap-2">
          <span
            className="text-muted-foreground"
            aria-hidden="true"
          >
            {expanded ? (
              <ChevronDown className="size-3.5 shrink-0" />
            ) : (
              <ChevronRight className="size-3.5 shrink-0" />
            )}
          </span>
          <span
            className={`size-2 shrink-0 rounded-full ${style.dot}`}
            aria-hidden="true"
          />
          <span
            className={`truncate text-sm ${
              stage.status === "current"
                ? "font-semibold text-primary"
                : "font-medium text-foreground"
            }`}
          >
            {stage.name}
          </span>
          <span className="ml-auto shrink-0 rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
            Z{stage.zadoks}
          </span>
        </div>

        {/* Right: compact timeline track */}
        <div className="relative h-7 w-full">
          {/* Subtle month gridlines */}
          {months.map((m) => (
            <div
              key={m.key}
              style={{ left: `${m.pct}%` }}
              className="pointer-events-none absolute top-0 bottom-0 w-px bg-border/50"
            />
          ))}

          {/* Range bar (only when min !== max) */}
          {!isPoint && (
            <div
              style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
              title={`Earliest: ${range.min} · Median: ${range.median} · Latest: ${range.max}`}
              className={`absolute top-1/2 z-10 h-3.5 -translate-y-1/2 rounded-full border ${style.bar}`}
            />
          )}

          {/* Median / exact date dot */}
          <div
            style={{ left: `${medianPct}%` }}
            title={`Median date: ${range.median}`}
            className={`absolute top-1/2 z-20 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ${style.medianDot}`}
          />

          {/* Compact inline date label */}
          <span
            style={
              labelOnLeft
                ? { right: `${100 - (isPoint ? medianPct : leftPct) + 1.5}%` }
                : { left: `${(isPoint ? medianPct : rightPct) + 1.5}%` }
            }
            className="pointer-events-none absolute top-1/2 z-10 -translate-y-1/2 whitespace-nowrap text-[11px] text-muted-foreground"
          >
            {formatShortDate(range.median)}
          </span>
        </div>
      </button>

      {/* Expandable details drawer */}
      {expanded && (
        <div className="border-t border-border/60 bg-muted/25 px-4 py-3 text-xs md:pl-10">
          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`rounded-full border px-2 py-0.5 ${style.badge}`}
            >
              {style.label}
            </span>
            <span className="rounded bg-muted px-2 py-0.5 font-mono text-muted-foreground">
              Zadoks {stage.zadoks}
            </span>
            <span className="rounded bg-muted px-2 py-0.5 text-muted-foreground">
              {stage.basis === "simulated_observed"
                ? "Simulated observed"
                : "Predicted"}
            </span>
            {stage.runs_total > 1 && (
              <span className="text-muted-foreground">
                Reached in {stage.runs_reached}/{stage.runs_total} ensemble runs
              </span>
            )}
          </div>

          <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-muted-foreground">
            {isPoint ? (
              <span>
                Date:{" "}
                <strong className="font-medium text-foreground">
                  {formatDay(range.median)}
                </strong>
              </span>
            ) : (
              <>
                <span>
                  Earliest:{" "}
                  <strong className="font-medium text-foreground">
                    {formatDay(range.min)}
                  </strong>
                </span>
                <span>
                  Median:{" "}
                  <strong className="font-medium text-foreground">
                    {formatDay(range.median)}
                  </strong>
                </span>
                <span>
                  Latest:{" "}
                  <strong className="font-medium text-foreground">
                    {formatDay(range.max)}
                  </strong>
                </span>
              </>
            )}
          </div>

          {stage.note && (
            <p className="mt-2 max-w-3xl leading-relaxed text-foreground/90">
              {stage.note}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

export default function FieldTimeline() {
  const { id } = useParams();
  const result = useFieldResults(id, getTimeline);
  const data = result.status === "ready" ? result.data : null;
  const [expandedCodes, setExpandedCodes] = useState<Record<string, boolean>>(
    {},
  );

  const axis = useMemo(() => {
    if (!data) return null;
    return computeAxis(data.stages, data.as_of);
  }, [data]);

  const allExpanded =
    data !== null &&
    data.stages.length > 0 &&
    data.stages.every((s) => expandedCodes[s.code]);

  function toggleStage(code: string) {
    setExpandedCodes((prev) => ({ ...prev, [code]: !prev[code] }));
  }

  function toggleAll() {
    if (!data) return;
    if (allExpanded) {
      setExpandedCodes({});
    } else {
      const next: Record<string, boolean> = {};
      for (const s of data.stages) next[s.code] = true;
      setExpandedCodes(next);
    }
  }

  const asOfPct = data && axis ? axis.toPct(data.as_of) : null;

  return (
    <section className="mx-auto max-w-5xl space-y-4">
      <header className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-3xl font-bold text-primary">Field Timeline</h1>
          <p className="text-sm text-muted-foreground">
            Crop growth stages across the season. Click any stage to inspect
            date ranges and management notes.
          </p>
        </div>

        {data && (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <span>
              Demo date:{" "}
              <span className="font-medium text-foreground">
                {formatDay(data.as_of)}
              </span>
            </span>
            {data.stale && <StaleBadge />}
          </div>
        )}
      </header>

      <ResultsPlaceholder result={result} what="timeline" fieldId={id} />

      {result.status === "ready" && (
        <>
          <ReloadErrorNote message={result.reloadError} />
          <PendingJobNote job={result.data.pending_job} fieldId={id} />
        </>
      )}

      {data && axis && (
        <>
          {data.stages.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No growth stages available.
            </p>
          ) : (
            <Card className="overflow-hidden py-0 gap-0">
              {/* Compact legend & expand-all toolbar */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-b bg-muted/30 px-3 py-2 text-xs text-muted-foreground">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="size-2 rounded-full bg-muted-foreground/70" />
                    Completed
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="size-2 rounded-full bg-primary" />
                    Current
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="inline-block h-2.5 w-4 rounded-full border border-sky-600/50 bg-sky-500/20" />
                    Predicted range
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="inline-block h-3 w-0.5 bg-amber-500" />
                    Demo date
                  </span>
                </div>

                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="h-6 px-2 text-xs"
                  onClick={toggleAll}
                >
                  {allExpanded ? "Collapse all" : "Expand all"}
                </Button>
              </div>

              {/* Shared month axis header (desktop) */}
              <div className="hidden grid-cols-[210px_1fr] items-center gap-4 border-b bg-muted/15 px-3 py-1.5 text-[11px] font-medium text-muted-foreground md:grid">
                <span>Growth stage</span>
                <div className="relative h-5 w-full">
                  {axis.months.map((m) => (
                    <span
                      key={m.key}
                      style={{ left: `${m.pct}%` }}
                      className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2 whitespace-nowrap"
                    >
                      {m.label}
                    </span>
                  ))}
                  {asOfPct !== null && (
                    <span
                      style={{ left: `${asOfPct}%` }}
                      className="absolute top-1/2 z-20 -translate-x-1/2 -translate-y-1/2 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800 dark:text-amber-200 whitespace-nowrap"
                    >
                      {formatShortDate(data.as_of)}
                    </span>
                  )}
                </div>
              </div>

              {/* Rows container with single continuous Demo date line */}
              <div className="relative divide-y divide-border/70">
                {asOfPct !== null && (
                  <div className="pointer-events-none absolute inset-0 hidden grid-cols-[210px_1fr] gap-4 px-3 md:grid">
                    <div />
                    <div className="relative h-full w-full">
                      <div
                        style={{ left: `${asOfPct}%` }}
                        className="absolute top-0 bottom-0 z-10 w-0.5 -translate-x-1/2 bg-amber-500/80"
                      />
                    </div>
                  </div>
                )}

                {data.stages.map((stage) => (
                  <StageRow
                    key={stage.code}
                    stage={stage}
                    toPct={axis.toPct}
                    months={axis.months}
                    expanded={Boolean(expandedCodes[stage.code])}
                    onToggle={() => toggleStage(stage.code)}
                  />
                ))}
              </div>
            </Card>
          )}
        </>
      )}
    </section>
  );
}
