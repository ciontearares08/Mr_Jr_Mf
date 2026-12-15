import { useEffect, useState } from "react";
import { Clock } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Popover,
  PopoverContent,
  PopoverTitle,
  PopoverTrigger,
} from "@/components/ui/popover";
import { Spinner } from "@/components/ui/spinner";

import {
  ApiError,
  DEMO_DATE_CHANGED,
  getDemoDate,
  setDemoDate,
} from "@/services/fields";

// The replayed season (S5-33). The API answers 422 outside it.
const MIN_DATE = "2025-09-01";
const MAX_DATE = "2026-08-31";
// How long "Predictions are updating" stays after a move
const UPDATING_MS = 10_000;

function parseIsoDate(iso: string): Date {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(Date.UTC(year, (month || 1) - 1, day || 1));
}

function formatIsoDate(date: Date): string {
  return date.toISOString().slice(0, 10);
}

function clampIsoDate(iso: string): string {
  if (iso < MIN_DATE) return MIN_DATE;
  if (iso > MAX_DATE) return MAX_DATE;
  return iso;
}

function addDaysIso(iso: string, days: number): string {
  const next = parseIsoDate(iso);
  next.setUTCDate(next.getUTCDate() + days);
  return clampIsoDate(formatIsoDate(next));
}

function formatDisplayDate(iso: string): string {
  const parsed = parseIsoDate(iso);
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(parsed);
}

/**
 * The demo date in the navbar, on a field's pages. Every signed-in user sees
 * it. Only a presenter can open the controls to move it, because each move
 * queues a new job for every field in the app.
 */
export default function DemoClock({ isPresenter }: { isPresenter: boolean }) {
  const [demoDate, setDemoDateState] = useState("");
  // What the date input shows. It is sent only when the presenter clicks Set,
  // so typing a date with the keyboard does not send a request per digit.
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [updating, setUpdating] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    getDemoDate()
      .then((dateStr) => {
        if (!active) return;
        setDemoDateState(dateStr);
        setDraft(dateStr);
      })
      .catch((err: unknown) => {
        if (active && err instanceof Error) setErrorMessage(err.message);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!updating) return;
    const timer = window.setTimeout(() => setUpdating(false), UPDATING_MS);
    return () => window.clearTimeout(timer);
  }, [updating]);

  async function applyNewDate(nextDate: string) {
    if (!nextDate || busy) return;
    const clamped = clampIsoDate(nextDate);
    if (clamped === demoDate) {
      setDraft(demoDate);
      return;
    }

    setErrorMessage(null);
    setBusy(true);
    try {
      const saved = await setDemoDate(clamped);
      setDemoDateState(saved);
      setDraft(saved);
      setUpdating(true);
      // The open field page reloads and follows the job this move queued
      window.dispatchEvent(new Event(DEMO_DATE_CHANGED));
    } catch (err: unknown) {
      setDraft(demoDate);
      if (err instanceof ApiError && err.status === 403) {
        setErrorMessage("Only the presenter can move the demo date");
      } else if (err instanceof Error) {
        setErrorMessage(err.message);
      }
    } finally {
      setBusy(false);
    }
  }

  const disabled = busy || !demoDate;
  // A failed first load says so, instead of "Loading..." for good
  const label = demoDate
    ? formatDisplayDate(demoDate)
    : errorMessage
      ? "Unavailable"
      : "Loading...";
  const pill = (
    <>
      {updating ? (
        <Spinner className="size-3" />
      ) : (
        <Clock className="size-3" aria-hidden="true" />
      )}
      <span>
        <span className="hidden sm:inline">Demo date · </span>
        <span className="font-medium text-foreground">{label}</span>
      </span>
    </>
  );
  const pillClass =
    "inline-flex h-6 items-center gap-1.5 rounded-full bg-muted px-2.5 text-xs text-muted-foreground";

  if (!isPresenter) {
    return (
      <div className={pillClass} title={errorMessage ?? undefined}>
        {pill}
      </div>
    );
  }

  // The presenter opens the controls from the pill
  return (
    <Popover>
      <PopoverTrigger
        render={
          <button
            type="button"
            aria-label={`Demo date ${label}, change it`}
            className={`${pillClass} cursor-pointer hover:bg-muted/70 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none`}
          />
        }
      >
        {pill}
      </PopoverTrigger>
      <PopoverContent className="space-y-3">
        <div>
          <PopoverTitle>Demo date</PopoverTitle>
          <p className="text-xs text-muted-foreground">
            Moving it queues a new prediction for every field.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <input
            type="date"
            aria-label="New demo date"
            value={draft}
            min={MIN_DATE}
            max={MAX_DATE}
            disabled={disabled}
            onChange={(e) => setDraft(e.target.value)}
            className="h-8 flex-1 rounded-md border bg-background px-2 text-sm disabled:opacity-60"
          />
          <Button
            size="sm"
            focusableWhenDisabled
            disabled={disabled || !draft || draft === demoDate}
            onClick={() => {
              void applyNewDate(draft);
            }}
          >
            Set
          </Button>
        </div>

        <div className="flex gap-2">
          <Button
            size="sm"
            variant="outline"
            className="flex-1"
            focusableWhenDisabled
            disabled={disabled || demoDate === MAX_DATE}
            onClick={() => {
              void applyNewDate(addDaysIso(demoDate, 7));
            }}
          >
            +7 days
          </Button>
          <Button
            size="sm"
            variant="outline"
            className="flex-1"
            focusableWhenDisabled
            disabled={disabled || demoDate === MAX_DATE}
            onClick={() => {
              void applyNewDate(addDaysIso(demoDate, 30));
            }}
          >
            +30 days
          </Button>
        </div>

        {updating && (
          <p className="text-xs text-muted-foreground">
            Predictions are updating
          </p>
        )}
        {errorMessage && (
          <p className="text-xs text-destructive">{errorMessage}</p>
        )}
      </PopoverContent>
    </Popover>
  );
}
