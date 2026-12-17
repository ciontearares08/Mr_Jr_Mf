import { useEffect, useRef, useState } from "react";
import { Satellite } from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { cn } from "cn";
import {
  getSatellite,
  type SatelliteCheck,
  type SatelliteCheckStatus,
  type SatelliteObservation,
  type SatelliteSeries,
} from "@/services/fieldData";
import { ApiError, DEMO_DATE_CHANGED } from "@/services/fields";

/* While complete is false, or after a network or server error, load again
  after this long, at most MAX_RETRIES times */
const RETRY_MS = 15_000;
const MAX_RETRIES = 4;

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

// Same tints as the alert cards, so the badge reads well on both themes
const CHECK_BADGES: Record<
  SatelliteCheckStatus,
  { label: string; style: string }
> = {
  agrees: {
    label: "Agrees",
    style: "bg-emerald-500/20 text-emerald-800 dark:text-emerald-200",
  },
  lower: {
    label: "Lower",
    style: "bg-amber-500/20 text-amber-800 dark:text-amber-200",
  },
  higher: {
    label: "Higher",
    style: "bg-sky-500/20 text-sky-800 dark:text-sky-200",
  },
  no_data: { label: "No data", style: "bg-muted text-muted-foreground" },
};

const CHECK_TEXT: Record<SatelliteCheckStatus, string> = {
  agrees: "The image agrees with the simulation.",
  lower: "The image is lower than the simulation.",
  higher: "The image is higher than the simulation.",
  no_data: "No check against the simulation yet.",
};

function formatDate(date: string): string {
  return new Date(`${date}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

// null, a missing check and an unknown status all count as no data
function checkStatus(
  check: SatelliteCheck | null | undefined,
): SatelliteCheckStatus {
  const status = check?.status;
  // hasOwnProperty, so a name like "constructor" is not taken as a status
  return status && Object.prototype.hasOwnProperty.call(CHECK_BADGES, status)
    ? status
    : "no_data";
}

function CheckBadge({ status }: { status: SatelliteCheckStatus }) {
  const badge = CHECK_BADGES[status];
  return (
    <span
      className={cn(
        "shrink-0 rounded-full px-3 py-1 text-xs font-semibold",
        badge.style,
      )}
      title={CHECK_TEXT[status]}
    >
      {badge.label}
    </span>
  );
}

type Loaded = {
  // The field the answer is for, so another field never shows it
  fieldId: string;
  data?: SatelliteSeries;
  // Set when the last load failed; data, if any, is the last good answer
  error?: string;
  // True while the card loads again because complete was false or a load
  // failed with a network or server error
  waiting: boolean;
};

/* Load the field's satellite series on its own, so a slow first download
  never holds up the rest of the overview. Loads again when the demo date
  moves, and every RETRY_MS while complete is false, at most MAX_RETRIES
  times. A failed load with a network or server error also loads again. */
function useSatellite(fieldId: string | undefined): Loaded | null {
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [reloads, setReloads] = useState(0);
  const retries = useRef(0);

  useEffect(() => {
    retries.current = 0;
  }, [fieldId]);

  useEffect(() => {
    const reload = () => {
      retries.current = 0;
      // Show the spinner, so images after the new demo date never show
      setLoaded(null);
      setReloads((n) => n + 1);
    };
    window.addEventListener(DEMO_DATE_CHANGED, reload);
    return () => window.removeEventListener(DEMO_DATE_CHANGED, reload);
  }, []);

  useEffect(() => {
    if (!fieldId) return;
    let active = true;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const loadAgain = () => {
      retries.current += 1;
      setReloads((n) => n + 1);
    };

    getSatellite(fieldId)
      .then((data) => {
        if (!active) return;
        const waiting = !data.complete && retries.current < MAX_RETRIES;
        setLoaded({ fieldId, data, waiting });
        if (waiting) retry = setTimeout(loadAgain, RETRY_MS);
      })
      .catch((err: unknown) => {
        if (!active) return;
        const error = err instanceof Error ? err.message : "";
        // A network or server error can pass, a 4xx answer will not
        const lasting = err instanceof ApiError && err.status < 500;
        const waiting = !lasting && retries.current < MAX_RETRIES;
        // Keeps the last good answer on screen
        setLoaded((previous) =>
          previous?.fieldId === fieldId
            ? { ...previous, error, waiting }
            : { fieldId, error, waiting },
        );
        if (waiting) retry = setTimeout(loadAgain, RETRY_MS);
      });

    return () => {
      active = false;
      clearTimeout(retry);
    };
  }, [fieldId, reloads]);

  return loaded !== null && loaded.fieldId === fieldId ? loaded : null;
}

function SatelliteBody({ loaded }: { loaded: Loaded | null }) {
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

  if (!newest) {
    return (
      <div className="space-y-3">
        <p className="text-sm text-muted-foreground">No satellite image yet.</p>
        {downloadNote}
        {errorLine}
      </div>
    );
  }

  const status = checkStatus(data.check);
  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-4">
        <div>
          <p className="text-sm text-muted-foreground">Newest clear image</p>
          <p className="font-medium">{formatDate(newest.date)}</p>
        </div>
        <div className="flex flex-col items-end gap-1">
          <CheckBadge status={status} />
          <p className="text-xs text-muted-foreground">
            Check against the simulation
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {INDICES.map(({ key, name, meaning }) => {
          const value = newest[key];
          return (
            <div key={key} className="rounded-lg bg-muted/50 p-3">
              <p className="text-sm text-muted-foreground">{name}</p>
              <p className="text-lg font-semibold">
                {value === null ? "No value" : value.toFixed(2)}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">{meaning}</p>
            </div>
          );
        })}
      </div>

      <p className="text-xs text-muted-foreground">
        {CHECK_TEXT[status]} Means over the field from Sentinel-2.
        {data.updated_at &&
          ` Last updated ${new Date(data.updated_at).toLocaleString("en-GB", {
            day: "numeric",
            month: "short",
            year: "numeric",
            hour: "2-digit",
            minute: "2-digit",
          })}.`}
      </p>
      {downloadNote}
      {errorLine}
    </div>
  );
}

export default function SatelliteCard({
  fieldId,
}: {
  fieldId: string | undefined;
}) {
  const loaded = useSatellite(fieldId);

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
        <SatelliteBody loaded={loaded} />
      </CardContent>
    </Card>
  );
}
