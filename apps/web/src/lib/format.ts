/* Date formats for the field pages. The API sends two kinds of dates:
  a day ("2026-03-15") and a moment ("2026-03-15T08:00:00Z").

  A day is read as midnight UTC and shown in UTC, so it never moves to the
  day before or after in the user's time zone. */

// "2026-03-15" as milliseconds since 1970, for the time axis of a chart
export function dayToTime(day: string): number {
  const [year, month, date] = day.split("-").map(Number);
  return Date.UTC(year, month - 1, date);
}

// "15 Mar 2026", or "15 March 2026" with month "long"
export function formatDay(
  day: string,
  month: "short" | "long" = "short",
): string {
  return new Date(dayToTime(day)).toLocaleDateString("en-GB", {
    day: "numeric",
    month,
    year: "numeric",
    timeZone: "UTC",
  });
}

// "15 Mar", for a chart axis. time comes from dayToTime.
export function formatAxisDay(time: number): string {
  return new Date(time).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
}

// "15 Mar 2026, 08:00" in the user's own time zone
export function formatMoment(moment: string): string {
  return new Date(moment).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

// The API sends the yield in kg/ha. The cards show t/ha with one decimal,
// for example 7400 -> "7.4 t/ha".
export function formatYield(kgPerHa: number): string {
  return `${(kgPerHa / 1000).toFixed(1)} t/ha`;
}
