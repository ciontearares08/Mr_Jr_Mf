import {
  AlertTriangle,
  CheckCircle2,
  HelpCircle,
  Satellite,
  type LucideIcon,
} from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import StaleBadge from "@/components/StaleBadge";
import { Spinner } from "@/components/ui/spinner";
import type { SatelliteLoaded } from "@/hooks/useSatellite";
import { formatMoment } from "@/lib/format";
import { cn } from "cn";
import {
  type ConsistencyStatus,
  type OverviewSatellite,
  type SatelliteObservation,
} from "@/services/fieldData";

// The four indices, with the meaning from the help page (S3-17)
const INDICES: {
  key: keyof Omit<SatelliteObservation, "date">;
  name: string;
  meaning: string;
}[] = [
  {
    key: "ndvi",
    name: "NDVI",
    meaning: "Basic plant health and green biomass.",
  },
  {
    key: "ndre",
    name: "NDRE",
    meaning: "Chlorophyll content inside the leaves.",
  },
  {
    key: "reci",
    name: "RECI",
    meaning: "Chlorophyll amount, higher is more chlorophyll.",
  },
  {
    key: "ndwi",
    name: "NDWI",
    meaning: "Water content inside the leaves (Gao), not open water.",
  },
];

// Same tints as the alert cards, paired with an icon and text label (NFR-05)
const CONSISTENCY_BADGES: Record<
  ConsistencyStatus,
  { label: string; style: string; Icon: LucideIcon; note: string }
> = {
  on_track: {
    label: "On track",
    style: "bg-emerald-500/20 text-emerald-800 dark:text-emerald-200",
    Icon: CheckCircle2,
    note: "Recent satellite greenness matches the simulated canopy growth.",
  },
  behind_model: {
    label: "Behind model",
    style: "bg-amber-500/20 text-amber-800 dark:text-amber-200",
    Icon: AlertTriangle,
    note: "Recent satellite greenness is lower than expected for the simulated canopy.",
  },
  not_enough_data: {
    label: "Not enough data",
    style: "bg-muted text-muted-foreground",
    Icon: HelpCircle,
    note: "Not enough recent clear satellite data or canopy growth to compare against the simulation.",
  },
};

function formatDate(date: string): string {
  return new Date(`${date}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

function consistencyStatus(
  overviewSatellite: OverviewSatellite | null | undefined,
): ConsistencyStatus {
  const status = overviewSatellite?.consistency;
  // hasOwnProperty, so a name like "constructor" is not taken as a status
  return status &&
    Object.prototype.hasOwnProperty.call(CONSISTENCY_BADGES, status)
    ? status
    : "not_enough_data";
}

function ConsistencyBadge({ status }: { status: ConsistencyStatus }) {
  const { label, style, Icon, note } = CONSISTENCY_BADGES[status];
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold",
        style,
      )}
      title={note}
    >
      <Icon className="size-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}

function SatelliteBody({
  loaded,
  selectedDate,
  overviewSatellite,
}: {
  loaded: SatelliteLoaded | null;
  selectedDate: string | null;
  overviewSatellite: OverviewSatellite | null;
}) {
  if (loaded === null) {
    return (
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Spinner className="text-primary" />
        Loading the satellite images. The first time can take a few seconds.
      </div>
    );
  }

  const { data, error, waiting } = loaded;
  // error can be an empty string, for example a 502 over HTTP/2 has no text
  const detail = error && !/[.!?]$/.test(error) ? `${error}.` : error;
  const errorLine = error !== undefined && (
    <p className="text-sm text-destructive">
      Could not load the satellite images.
      {detail && ` ${detail}`}
      {waiting && " Trying again in a few seconds."}
    </p>
  );
  if (!data) return errorLine;

  const newest = data.observations[data.observations.length - 1];
  const shown =
    (selectedDate
      ? data.observations.find((o) => o.date === selectedDate)
      : undefined) ?? newest;
  const isNewest = Boolean(shown && newest && shown.date === newest.date);

  // While a failed load is tried again, the error line says so instead
  const downloading = waiting && error === undefined;
  const downloadNote = !data.complete && (
    <p className="flex items-center gap-2 text-xs text-muted-foreground">
      {downloading && <Spinner />}
      {downloading
        ? "More images are being downloaded."
        : waiting
          ? "Some images are not downloaded yet."
          : "Some images are not downloaded yet. Reload the page later."}
    </p>
  );

  if (!shown) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-muted-foreground">No satellite image yet.</p>
        {downloadNote}
        {errorLine}
      </div>
    );
  }

  // The overview checks only the newest clear image, so an older date that
  // the user picked on the map timeline shows no check.
  const status =
    overviewSatellite && isNewest ? consistencyStatus(overviewSatellite) : null;
  const checkedDate = overviewSatellite?.observed_on ?? null;
  const checkCaption =
    checkedDate && checkedDate !== shown.date
      ? `Checked against ${formatDate(checkedDate)}`
      : "Check against the simulation";
  const staleNote =
    overviewSatellite?.stale && checkedDate
      ? " The latest clear image is more than 21 days old."
      : "";

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-4">
        <div>
          <p className="text-sm text-muted-foreground">Clear image</p>
          <div className="flex items-center gap-2">
            <p className="font-medium">{formatDate(shown.date)}</p>
            {isNewest && (
              <span className="rounded-full bg-primary/10 px-2 py-0.5 text-[11px] font-medium text-primary">
                Newest
              </span>
            )}
          </div>
        </div>
        {status && (
          <div className="flex flex-col items-end gap-1">
            <div className="flex items-center gap-1.5">
              <ConsistencyBadge status={status} />
              {overviewSatellite?.stale && <StaleBadge />}
            </div>
            <p className="text-xs text-muted-foreground">{checkCaption}</p>
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {INDICES.map(({ key, name, meaning }) => {
          const value = shown[key];
          return (
            <div key={key} className="rounded-lg bg-muted/50 p-3">
              <p className="text-sm text-muted-foreground">{name}</p>
              <p className="text-lg font-semibold tabular-nums">
                {value === null ? "No value" : value.toFixed(2)}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">{meaning}</p>
            </div>
          );
        })}
      </div>

      <p className="text-xs text-muted-foreground">
        {status && `${CONSISTENCY_BADGES[status].note}${staleNote} `}
        Means over the field from Sentinel-2.
        {data.updated_at && ` Last updated ${formatMoment(data.updated_at)}.`}
      </p>
      {downloadNote}
      {errorLine}
    </div>
  );
}

export default function SatelliteCard({
  loaded,
  selectedDate,
  overviewSatellite = null,
}: {
  loaded: SatelliteLoaded | null;
  selectedDate: string | null;
  overviewSatellite?: OverviewSatellite | null;
}) {
  return (
    <Card className="h-full">
      <CardHeader>
        <div className="flex items-center gap-2">
          <div className="rounded-lg bg-primary/10 p-2 text-primary">
            <Satellite className="size-5" />
          </div>
          <CardTitle>Satellite Indices</CardTitle>
        </div>
      </CardHeader>

      <CardContent>
        <SatelliteBody
          loaded={loaded}
          selectedDate={selectedDate}
          overviewSatellite={overviewSatellite}
        />
      </CardContent>
    </Card>
  );
}
