import { useEffect, useRef, useState } from "react";

import { getSatellite, type SatelliteSeries } from "@/services/fieldData";
import { ApiError, DEMO_DATE_CHANGED } from "@/services/fields";

/* While complete is false, or after a network or server error, load again
  after this long, at most MAX_RETRIES times */
const RETRY_MS = 15_000;
const MAX_RETRIES = 4;

export type SatelliteLoaded = {
  // The field the answer is for, so another field never shows it
  fieldId: string;
  data?: SatelliteSeries;
  // Set when the last load failed; data, if any, is the last good answer
  error?: string;
  // True while the hook loads again because complete was false or a load
  // failed with a network or server error
  waiting: boolean;
};

/* Load the field's satellite series on its own, so a slow first download
  never holds up the rest of the overview. Loads again when the demo date
  moves, and every RETRY_MS while complete is false, at most MAX_RETRIES
  times. A failed load with a network or server error also loads again. */
export function useSatellite(
  fieldId: string | undefined,
): SatelliteLoaded | null {
  const [loaded, setLoaded] = useState<SatelliteLoaded | null>(null);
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
