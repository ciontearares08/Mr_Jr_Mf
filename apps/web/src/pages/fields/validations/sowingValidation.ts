import type { components } from "@/shared/api-types";

type FieldCreate = components["schemas"]["FieldCreate"];

export type SowingMode = "window" | "date";

/* What the user typed in the sowing step. Dates are the yyyy-mm-dd strings of
  <input type="date">, "" while empty. Both the date and the window are kept,
  so switching between them does not lose what was typed. */
export interface SowingInput {
  mode: SowingMode;
  date: string;
  start: string;
  end: string;
}

// The first and last allowed sowing day, as yyyy-mm-dd
export interface SowingRange {
  min: string;
  max: string;
}

export const emptySowing: SowingInput = {
  mode: "window",
  date: "",
  start: "",
  end: "",
};

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

/* Winter wheat is sown in autumn, and the sim fails a job whose sowing dates
  are outside the weather of the season it runs (1 September to 31 August).
  So the sowing dates must be in the autumn of the season the demo date is in:
  demo date 2026-03-15 is in the 2025/26 season, so 1 September to 30
  November 2025.

  Every member of the ensemble (S5-31) runs on the dates of the 2025/26 season
  (OBSERVED_SEASON in apps/api/src/api/weather/ensemble.py). That is the same
  season as long as the demo date stays between 1 September 2025 and 31 August
  2026, which it does until the demo date can be moved (S5-33). */
export function sowingRangeFor(demoDate: string): SowingRange {
  const year = Number(demoDate.slice(0, 4));
  const month = Number(demoDate.slice(5, 7));
  const firstYear = month >= 9 ? year : year - 1;
  return { min: `${firstYear}-09-01`, max: `${firstYear}-11-30` };
}

// The values the demo seed uses (apps/api/src/api/db/demo_seed.py)
export function defaultSowing(range: SowingRange): SowingInput {
  const year = range.min.slice(0, 4);
  return {
    mode: "window",
    date: `${year}-09-25`,
    start: `${year}-09-15`,
    end: `${year}-10-15`,
  };
}

export function formatDate(date: string): string {
  return new Date(`${date}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

function isInRange(date: string, range: SowingRange): boolean {
  // yyyy-mm-dd strings sort like the dates they stand for
  return ISO_DATE.test(date) && date >= range.min && date <= range.max;
}

/* Why the sowing step cannot go on yet, or null when it can. The API checks
  the same rules again (FieldCreate in apps/api/src/api/schemas/field.py). */
export function sowingError(
  sowing: SowingInput,
  range: SowingRange,
): string | null {
  const between = `between ${formatDate(range.min)} and ${formatDate(range.max)}`;
  if (sowing.mode === "date") {
    if (!ISO_DATE.test(sowing.date)) {
      return "Pick the sowing date.";
    }
    return isInRange(sowing.date, range)
      ? null
      : `Pick a sowing date ${between}.`;
  }
  if (!ISO_DATE.test(sowing.start) || !ISO_DATE.test(sowing.end)) {
    return "Pick the first and the last day of the sowing window.";
  }
  if (!isInRange(sowing.start, range) || !isInRange(sowing.end, range)) {
    return `The sowing window must be ${between}.`;
  }
  if (sowing.end <= sowing.start) {
    return "The last day of the window must be after the first day.";
  }
  return null;
}

// Only the date or only the window, as POST /fields wants
export function sowingBody(
  sowing: SowingInput,
): Pick<FieldCreate, "sowing_date" | "sowing_window"> {
  return sowing.mode === "date"
    ? { sowing_date: sowing.date }
    : { sowing_window: { start: sowing.start, end: sowing.end } };
}

export function describeSowing(sowing: SowingInput): string {
  return sowing.mode === "date"
    ? `Sown on ${formatDate(sowing.date)}`
    : `Sown on a day between ${formatDate(sowing.start)} and ${formatDate(sowing.end)}, picked by the simulation`;
}
