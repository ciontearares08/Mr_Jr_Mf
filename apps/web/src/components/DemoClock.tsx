import { useEffect, useState } from "react";

import { ApiError, getDemoDate, setDemoDate } from "@/services/api";

const MIN_DATE = "2025-09-01";
const MAX_DATE = "2026-08-31";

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

export default function DemoClock() {
  const [demoDate, setDemoDateState] = useState<string>("");
  const [readOnly, setReadOnly] = useState<boolean>(false);
  const [updating, setUpdating] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    getDemoDate()
      .then((dateStr) => {
        if (!active) return;
        setDemoDateState(dateStr);
        setReadOnly(false);
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 403) {
          setReadOnly(true);
        } else if (err instanceof Error) {
          setErrorMessage(err.message);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  async function applyNewDate(nextDate: string) {
    const clamped = clampIsoDate(nextDate);
    if (!clamped || clamped === demoDate || readOnly) return;

    setErrorMessage(null);
    try {
      const saved = await setDemoDate(clamped);
      setDemoDateState(saved || clamped);
      setUpdating(true);
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 403) {
        setReadOnly(true);
      } else if (err instanceof Error) {
        setErrorMessage(err.message);
      }
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span>
        Demo date: {demoDate ? formatDisplayDate(demoDate) : "Loading..."}
      </span>

      <input
        type="date"
        aria-label="Demo date"
        value={demoDate}
        min={MIN_DATE}
        max={MAX_DATE}
        disabled={readOnly || !demoDate}
        onChange={(e) => {
          void applyNewDate(e.target.value);
        }}
        className="rounded border px-2 py-1 text-xs disabled:opacity-60"
      />

      <button
        type="button"
        disabled={readOnly || !demoDate}
        onClick={() => {
          void applyNewDate(addDaysIso(demoDate, 7));
        }}
        className="rounded border px-2 py-1 text-xs disabled:opacity-60"
      >
        +7 days
      </button>

      <button
        type="button"
        disabled={readOnly || !demoDate}
        onClick={() => {
          void applyNewDate(addDaysIso(demoDate, 30));
        }}
        className="rounded border px-2 py-1 text-xs disabled:opacity-60"
      >
        +30 days
      </button>

      {readOnly && (
        <span className="text-xs text-muted-foreground">Read only</span>
      )}
      {updating && <span className="text-xs">Predictions are updating</span>}
      {errorMessage && (
        <span className="text-xs text-destructive">{errorMessage}</span>
      )}
    </div>
  );
}