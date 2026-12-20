import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import * as Leaflet from "leaflet";
import {
  ImageOverlay,
  MapContainer,
  Pane,
  Polygon as LeafletPolygon,
  TileLayer,
  useMap,
} from "react-leaflet";
import "leaflet/dist/leaflet.css";
import {
  Crosshair,
  Layers,
  Minus,
  Pause,
  Play,
  Plus,
  Satellite,
} from "lucide-react";

import {
  Popover,
  PopoverContent,
  PopoverTitle,
  PopoverTrigger,
} from "@/components/ui/popover";
import { Spinner } from "@/components/ui/spinner";
import type { FieldState } from "@/hooks/useField";
import { useIsDark } from "@/hooks/useIsDark";
import type { SatelliteLoaded } from "@/hooks/useSatellite";
import {
  DEFAULT_NDVI_RAMP,
  isLightRampColor,
  ndviColor,
  ndviLabel,
  ndviLegendGradient,
  ndviLegendPercent,
} from "@/lib/ndvi";
import {
  getNdviMapBlob,
  type NdviRampStop,
  type SatelliteObservation,
} from "@/services/fieldData";
import { ApiError, type FieldRead } from "@/services/fields";
import { cn } from "cn";

type BasemapMode = "satellite" | "map";

type MapPrefs = {
  basemap: BasemapMode;
  opacity: number;
};

const PREFS_KEY = "ndvi-map-prefs";
const DEFAULT_PREFS: MapPrefs = { basemap: "satellite", opacity: 0.85 };
const PLAY_INTERVAL_MS = 800;

const WORLD_RING: Leaflet.LatLngTuple[] = [
  [-85, -180],
  [-85, 180],
  [85, 180],
  [85, -180],
];

const CORNER_RADIUS_M = 4;

/** Smoothly fillet polygon corners in ground meters for both mask and outline. */
function roundRing(
  ring: Leaflet.LatLngTuple[],
  radiusM: number,
  steps = 5,
): Leaflet.LatLngTuple[] {
  const closed =
    ring.length > 1 &&
    ring[0][0] === ring[ring.length - 1][0] &&
    ring[0][1] === ring[ring.length - 1][1];
  const r0 = closed ? ring.slice(0, -1) : ring;
  if (radiusM <= 0 || r0.length < 3) return ring;

  const kx = 111_320 * Math.cos((r0[0][0] * Math.PI) / 180);
  const ky = 110_574;
  const pts = r0.map(([lat, lng]) => [lng * kx, lat * ky] as const);

  // Skip dense micro-vertices (< 4 m) so fillets apply cleanly to real farm corners.
  const simplified: [number, number][] = [[pts[0][0], pts[0][1]]];
  for (let i = 1; i < pts.length; i++) {
    const prev = simplified[simplified.length - 1];
    if (Math.hypot(pts[i][0] - prev[0], pts[i][1] - prev[1]) >= 4) {
      simplified.push([pts[i][0], pts[i][1]]);
    }
  }
  const n = simplified.length;
  if (n < 3) return ring;

  const out: Leaflet.LatLngTuple[] = [];
  for (let i = 0; i < n; i++) {
    const a = simplified[(i - 1 + n) % n];
    const c = simplified[i];
    const b = simplified[(i + 1) % n];
    const d1 = Math.hypot(a[0] - c[0], a[1] - c[1]);
    const d2 = Math.hypot(b[0] - c[0], b[1] - c[1]);
    if (d1 === 0 || d2 === 0) continue;
    const r = Math.min(radiusM, d1 / 2.2, d2 / 2.2);
    const s = [c[0] + ((a[0] - c[0]) * r) / d1, c[1] + ((a[1] - c[1]) * r) / d1];
    const e = [c[0] + ((b[0] - c[0]) * r) / d2, c[1] + ((b[1] - c[1]) * r) / d2];
    for (let k = 0; k <= steps; k++) {
      const t = k / steps;
      const u = 1 - t;
      out.push([
        (u * u * s[1] + 2 * u * t * c[1] + t * t * e[1]) / ky,
        (u * u * s[0] + 2 * u * t * c[0] + t * t * e[0]) / kx,
      ]);
    }
  }
  return out;
}

const LEGEND_TICKS: { value: number; label: string }[] = [
  { value: 0, label: "0" },
  { value: 0.3, label: "0.3" },
  { value: 0.6, label: "0.6" },
  { value: 0.9, label: "0.9" },
];

const ESRI_SATELLITE_URL =
  "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
const ESRI_ATTRIBUTION = "Tiles &copy; Esri";
/* The same tiles as FieldMap. CARTO tiles need an API key now, and the
  site's Content-Security-Policy only allows images from these two hosts. */
const OSM_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const OSM_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

function loadPrefs(): MapPrefs {
  try {
    const raw = window.localStorage.getItem(PREFS_KEY);
    if (!raw) return DEFAULT_PREFS;
    const parsed = JSON.parse(raw) as Partial<MapPrefs>;
    const basemap: BasemapMode =
      parsed.basemap === "map" ? "map" : "satellite";
    const opacity =
      typeof parsed.opacity === "number" &&
      parsed.opacity >= 0.4 &&
      parsed.opacity <= 1
        ? parsed.opacity
        : DEFAULT_PREFS.opacity;
    return { basemap, opacity };
  } catch {
    return DEFAULT_PREFS;
  }
}

function savePrefs(prefs: MapPrefs): void {
  try {
    window.localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
  } catch {
    // Ignore storage quota or private-browsing errors.
  }
}

function formatLongDate(date: string): string {
  return new Date(`${date}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

function formatShortDate(date: string): string {
  return new Date(`${date}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
  });
}

function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(() =>
    typeof window !== "undefined"
      ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
      : false,
  );
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = () => setReduced(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  return reduced;
}

type ViewportActions = {
  zoomIn: () => void;
  zoomOut: () => void;
  recenter: () => void;
};

function MapViewportController({
  fieldId,
  bounds,
  actionsRef,
}: {
  fieldId: number;
  bounds: Leaflet.LatLngBounds;
  actionsRef: React.MutableRefObject<ViewportActions | null>;
}) {
  const map = useMap();
  const fittedFieldRef = useRef<number | null>(null);
  const boundsRef = useRef(bounds);

  useEffect(() => {
    boundsRef.current = bounds;
  }, [bounds]);

  const fitField = useCallback(() => {
    const compact = map.getContainer().clientWidth < 640;
    map.fitBounds(boundsRef.current, {
      paddingTopLeft: compact ? [16, 136] : [24, 128],
      paddingBottomRight: compact ? [16, 28] : [24, 96],
      maxZoom: 17,
    });
  }, [map]);

  useEffect(() => {
    actionsRef.current = {
      zoomIn: () => map.zoomIn(),
      zoomOut: () => map.zoomOut(),
      recenter: fitField,
    };
    return () => {
      actionsRef.current = null;
    };
  }, [map, fitField, actionsRef]);

  // Fit only once per field so user zoom and pan are preserved across date/opacity changes.
  useEffect(() => {
    if (fittedFieldRef.current === fieldId) return;
    fittedFieldRef.current = fieldId;
    fitField();
  }, [fieldId, fitField]);

  useEffect(() => {
    const container = map.getContainer();
    const observer = new ResizeObserver(() => {
      map.invalidateSize({ animate: false });
    });
    observer.observe(container);
    return () => observer.disconnect();
  }, [map]);

  return null;
}

type RasterState = {
  /** Active or last-good blob URL for smooth transitions without flashing. */
  url: string | null;
  /** True when the currently selected date itself has a loaded raster. */
  hasCurrentRaster: boolean;
  loading: boolean;
  unavailable: boolean;
};

function useNdviRaster(
  fieldId: string | undefined,
  observations: SatelliteObservation[],
  selectedDate: string | null,
  available: boolean,
): RasterState {
  const [urls, setUrls] = useState<Record<string, string>>({});
  const [lastGood, setLastGood] = useState<{
    fieldId: string;
    url: string;
  } | null>(null);
  const fetchedKeysRef = useRef<Set<string>>(new Set());
  const controllersRef = useRef<Map<string, AbortController>>(new Map());
  const createdUrlsRef = useRef<Set<string>>(new Set());
  const [disabled, setDisabled] = useState(false);
  const [failedKeys, setFailedKeys] = useState<Set<string>>(() => new Set());

  // Abort in-flight requests and revoke blob URLs whenever switching fields or
  // unmounting. The state that points at the revoked URLs, and the failed
  // dates, are cleared too, so a return to this field downloads them again
  // instead of showing a revoked blob: URL.
  useEffect(() => {
    const controllers = controllersRef.current;
    const created = createdUrlsRef.current;
    const fetched = fetchedKeysRef.current;
    return () => {
      controllers.forEach((c) => c.abort());
      controllers.clear();
      created.forEach((url) => URL.revokeObjectURL(url));
      created.clear();
      fetched.clear();
      setUrls({});
      setLastGood(null);
      setFailedKeys(new Set());
    };
  }, [fieldId]);

  const makeKey = useCallback(
    (date: string) => `${fieldId ?? ""}:${date}`,
    [fieldId],
  );

  const canFetch = Boolean(fieldId && available && !disabled);

  const fetchOne = useCallback(
    (date: string) => {
      if (!fieldId || !canFetch) return;
      const key = makeKey(date);
      if (fetchedKeysRef.current.has(key) || controllersRef.current.has(key)) {
        return;
      }
      const controller = new AbortController();
      controllersRef.current.set(key, controller);

      getNdviMapBlob(fieldId, date, controller.signal)
        .then((blob) => {
          if (controller.signal.aborted) return;
          const url = URL.createObjectURL(blob);
          createdUrlsRef.current.add(url);
          fetchedKeysRef.current.add(key);
          setUrls((prev) => ({ ...prev, [key]: url }));
          setLastGood({ fieldId, url });
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === "AbortError") return;
          if (err instanceof ApiError && err.status === 503) {
            setDisabled(true);
            return;
          }
          setFailedKeys((prev) => {
            const next = new Set(prev);
            next.add(key);
            return next;
          });
        })
        .finally(() => {
          controllersRef.current.delete(key);
        });
    },
    [fieldId, canFetch, makeKey],
  );

  useEffect(() => {
    if (!canFetch || !selectedDate) return;
    fetchOne(selectedDate);

    // Prefetch immediate neighbors; each keeps its own AbortController so scrubbing never cancels it.
    const idx = observations.findIndex((o) => o.date === selectedDate);
    if (idx > 0) fetchOne(observations[idx - 1].date);
    if (idx >= 0 && idx < observations.length - 1) {
      fetchOne(observations[idx + 1].date);
    }
  }, [canFetch, selectedDate, observations, fetchOne]);

  const activeKey = selectedDate ? makeKey(selectedDate) : null;
  // Keys start with the field id, so a URL of another field never matches
  const currentUrl = activeKey ? (urls[activeKey] ?? null) : null;

  const failed = activeKey ? failedKeys.has(activeKey) : false;
  const loading = Boolean(canFetch && selectedDate && !currentUrl && !failed);
  const unavailable = !available || disabled || failed;

  // Keep showing the previous raster while the next date loads so scrubbing/playback never flashes.
  const displayedUrl =
    currentUrl ??
    (loading && lastGood && lastGood.fieldId === fieldId ? lastGood.url : null);

  return {
    url: displayedUrl,
    hasCurrentRaster: Boolean(currentUrl),
    loading,
    unavailable,
  };
}

export function TimelineScrubber({
  observations,
  selectedDate,
  onSelectDate,
  ramp,
  complete,
  waiting,
  reducedMotion,
  playing,
  onPlayingChange: setPlaying,
  variant = "overlay",
  className,
}: {
  observations: SatelliteObservation[];
  selectedDate: string;
  onSelectDate: (date: string) => void;
  ramp: readonly NdviRampStop[];
  complete: boolean;
  /* True while useSatellite still loads again. After its last try the
    spinner would never stop, so the note says to reload instead. */
  waiting: boolean;
  reducedMotion: boolean;
  /* Owned by NdviHeroMap, so the desktop and the mobile scrubber (both
    mounted, one hidden by CSS) show and control the same playback. */
  playing: boolean;
  onPlayingChange: (playing: boolean) => void;
  variant?: "overlay" | "card";
  className?: string;
}) {
  const selectedIndex = Math.max(
    0,
    observations.findIndex((o) => o.date === selectedDate),
  );

  const positions = useMemo(() => {
    const times = observations.map((o) =>
      new Date(`${o.date}T00:00:00`).getTime(),
    );
    const min = times[0];
    const max = times[times.length - 1];
    const span = max - min;
    return times.map((t, i) =>
      span > 0
        ? 4 + ((t - min) / span) * 92
        : 4 + (i / Math.max(1, observations.length - 1)) * 92,
    );
  }, [observations]);

  const monthTicks = useMemo(() => {
    const seen = new Set<string>();
    const ticks: { label: string; pct: number }[] = [];
    observations.forEach((o, i) => {
      const d = new Date(`${o.date}T00:00:00`);
      const key = `${d.getFullYear()}-${d.getMonth()}`;
      if (!seen.has(key)) {
        seen.add(key);
        ticks.push({
          label: d.toLocaleDateString("en-GB", { month: "short" }),
          pct: positions[i],
        });
      }
    });
    return ticks;
  }, [observations, positions]);

  const current = observations[selectedIndex];
  const isCard = variant === "card";

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      setPlaying(false);
      onSelectDate(observations[Math.max(0, selectedIndex - 1)].date);
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      setPlaying(false);
      onSelectDate(
        observations[Math.min(observations.length - 1, selectedIndex + 1)].date,
      );
    } else if (event.key === "Home") {
      event.preventDefault();
      setPlaying(false);
      onSelectDate(observations[0].date);
    } else if (event.key === "End") {
      event.preventDefault();
      setPlaying(false);
      onSelectDate(observations[observations.length - 1].date);
    }
  };

  const handleTrackClick = (event: React.MouseEvent<HTMLDivElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    if (rect.width <= 0) return;
    const clickPct = ((event.clientX - rect.left) / rect.width) * 100;
    let bestIdx = 0;
    let bestDist = Infinity;
    positions.forEach((pct, idx) => {
      const dist = Math.abs(pct - clickPct);
      if (dist < bestDist) {
        bestDist = dist;
        bestIdx = idx;
      }
    });
    setPlaying(false);
    onSelectDate(observations[bestIdx].date);
  };

  return (
    <div
      className={cn(
        "flex items-center gap-3 rounded-xl border px-3 py-2.5",
        isCard
          ? "border-border bg-card text-card-foreground shadow-sm"
          : "border-white/15 bg-black/50 text-white shadow-lg backdrop-blur-md",
        className,
      )}
    >
      {!reducedMotion && (
        <button
          type="button"
          onClick={() => setPlaying(!playing)}
          aria-label={playing ? "Pause season playback" : "Play season playback"}
          className={cn(
            "flex size-8 shrink-0 items-center justify-center rounded-lg border transition focus-visible:ring-2 focus-visible:outline-none",
            isCard
              ? "border-border bg-muted text-foreground hover:bg-muted/80 focus-visible:ring-ring"
              : "border-white/15 bg-white/10 text-white hover:bg-white/20 focus-visible:ring-white/70",
          )}
        >
          {playing ? (
            <Pause className="size-3.5" />
          ) : (
            <Play className="size-3.5" />
          )}
        </button>
      )}

      <div className="min-w-0 flex-1">
        <div
          role="slider"
          tabIndex={0}
          aria-label="Sentinel-2 observation date"
          aria-valuemin={0}
          aria-valuemax={observations.length - 1}
          aria-valuenow={selectedIndex}
          aria-valuetext={`${formatLongDate(current.date)}, NDVI ${current.ndvi.toFixed(2)}`}
          onKeyDown={handleKeyDown}
          onClick={handleTrackClick}
          className={cn(
            "relative h-6 cursor-pointer rounded focus-visible:ring-2 focus-visible:outline-none",
            isCard ? "focus-visible:ring-ring" : "focus-visible:ring-white/70",
          )}
        >
          <div
            className={cn(
              "absolute inset-x-2 top-1/2 h-0.5 -translate-y-1/2 rounded-full",
              isCard ? "bg-border" : "bg-white/25",
            )}
          />
          {observations.map((obs, idx) => {
            const isSelected = obs.date === selectedDate;
            const color = ndviColor(obs.ndvi, ramp);
            return (
              <span
                key={obs.date}
                onClick={(e) => {
                  e.stopPropagation();
                  setPlaying(false);
                  onSelectDate(obs.date);
                }}
                title={`${formatShortDate(obs.date)} · NDVI ${obs.ndvi.toFixed(2)}`}
                style={{ left: `${positions[idx]}%`, backgroundColor: color }}
                className={cn(
                  "absolute top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full transition-transform",
                  isSelected
                    ? cn(
                        "z-10 size-4 ring-2 shadow-md",
                        isCard ? "ring-foreground" : "ring-white",
                      )
                    : cn(
                        "size-2.5 opacity-95 hover:scale-125 hover:opacity-100",
                        isCard && "ring-1 ring-black/25 dark:ring-white/25",
                      ),
                )}
              />
            );
          })}
        </div>

        <div className="relative mt-0.5 h-3.5 select-none">
          {monthTicks.map((tick) => (
            <span
              key={`${tick.label}-${tick.pct}`}
              style={{ left: `${tick.pct}%` }}
              className={cn(
                "absolute -translate-x-1/2 text-[10px]",
                isCard ? "text-muted-foreground" : "text-white/70",
              )}
            >
              {tick.label}
            </span>
          ))}
        </div>
      </div>

      {!complete && (
        <div
          className={cn(
            "hidden shrink-0 items-center gap-1.5 text-[11px] md:flex",
            isCard ? "text-muted-foreground" : "text-white/75",
          )}
        >
          {waiting && (
            <Spinner className={cn("size-3.5", !isCard && "text-white")} />
          )}
          <span>
            {waiting
              ? "More images downloading"
              : "Some images not downloaded. Reload later"}
          </span>
        </div>
      )}
    </div>
  );
}

function HeroHud({
  field,
  loaded,
  selected,
  previous,
  ramp,
  raster,
  showNdvi,
}: {
  field: FieldRead;
  loaded: SatelliteLoaded | null;
  selected: SatelliteObservation | null;
  previous: SatelliteObservation | null;
  ramp: readonly NdviRampStop[];
  raster: RasterState;
  showNdvi: boolean;
}) {
  const gradient = useMemo(() => ndviLegendGradient(ramp), [ramp]);

  if (loaded === null) {
    return (
      <div className="pointer-events-auto absolute top-4 left-4 z-[1000] max-w-[17rem] rounded-xl border border-white/15 bg-black/50 px-4 py-3 text-white shadow-lg backdrop-blur-md">
        <div className="flex items-center gap-2 text-xs text-white/85">
          <Spinner className="size-3.5 text-white" />
          <span>Downloading Sentinel-2 images…</span>
        </div>
        <div className="mt-2.5 h-8 w-28 animate-pulse rounded bg-white/15" />
        <div className="mt-2 h-2 w-44 animate-pulse rounded-full bg-white/15" />
      </div>
    );
  }

  if (!selected) {
    return (
      <div className="pointer-events-auto absolute top-4 left-4 z-[1000] max-w-[18rem] rounded-xl border border-white/15 bg-black/50 px-4 py-3 text-white shadow-lg backdrop-blur-md">
        <p className="text-xs font-medium tracking-wider text-white/70 uppercase">
          NDVI · {field.name}
        </p>
        <p className="mt-1 text-base font-semibold">No clear image yet</p>
        <p className="mt-1 text-xs leading-relaxed text-white/75">
          Sentinel-2 passes every few days, and cloudy days are left out.
        </p>
        <p className="mt-2 text-[11px] text-white/65">
          {field.area_ha.toFixed(1)} ha
        </p>
      </div>
    );
  }

  const swatch = ndviColor(selected.ndvi, ramp);
  const label = ndviLabel(selected.ndvi);
  const lightPill = isLightRampColor(swatch);
  const delta = previous ? selected.ndvi - previous.ndvi : null;
  const caretPct = ndviLegendPercent(selected.ndvi);

  return (
    <div className="pointer-events-auto absolute top-4 left-4 z-[1000] rounded-xl border border-white/15 bg-black/50 px-4 py-3 text-white shadow-lg backdrop-blur-md">
      <p className="hidden text-[11px] font-medium tracking-wider text-white/70 uppercase sm:block">
        NDVI · {formatLongDate(selected.date)}
      </p>

      <div className="mt-0.5 flex items-baseline gap-2.5">
        <span className="text-3xl font-semibold tracking-tight tabular-nums sm:text-4xl">
          {selected.ndvi.toFixed(2)}
        </span>
        <span
          style={{ backgroundColor: swatch }}
          className={cn(
            "rounded-full px-2.5 py-0.5 text-xs font-semibold shadow-sm",
            lightPill ? "text-stone-950" : "text-white",
          )}
        >
          {label}
        </span>
      </div>

      {delta !== null && previous && (
        <div className="mt-1.5 hidden sm:block">
          <span
            className={cn(
              "inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium tabular-nums",
              delta >= 0
                ? "bg-emerald-500/25 text-emerald-200"
                : "bg-amber-500/25 text-amber-200",
            )}
          >
            {delta >= 0 ? "+" : ""}
            {delta.toFixed(2)} since {formatShortDate(previous.date)}
          </span>
        </div>
      )}

      <div className="mt-3 w-44">
        <div
          className="relative h-2 w-full rounded-full shadow-inner"
          style={{ background: gradient }}
        >
          <span
            style={{ left: `${caretPct}%` }}
            aria-hidden="true"
            className="absolute -top-1 size-4 -translate-x-1/2 rounded-full border-2 border-white bg-black/60 shadow"
          />
        </div>
        <div className="relative mt-1 h-3.5 text-[10px] text-white/70 tabular-nums">
          {LEGEND_TICKS.map((tick) => (
            <span
              key={tick.label}
              style={{ left: `${tick.value * 100}%` }}
              className={cn(
                "absolute",
                tick.value === 0 ? "translate-x-0" : "-translate-x-1/2",
              )}
            >
              {tick.label}
            </span>
          ))}
        </div>
      </div>

      <p className="mt-2 hidden text-[11px] text-white/70 sm:block">
        {field.area_ha.toFixed(1)} ha ·{" "}
        {raster.hasCurrentRaster && showNdvi
          ? "Field mean · 10 m Sentinel-2"
          : "Sentinel-2"}
      </p>

      {showNdvi && raster.loading && (
        <div className="mt-1.5 hidden items-center gap-1.5 rounded-full bg-white/10 px-2 py-0.5 text-[11px] text-white/85 sm:inline-flex">
          <Spinner className="size-3 text-white" />
          <span>Rendering 10 m map…</span>
        </div>
      )}

      {showNdvi && !raster.loading && raster.unavailable && (
        <div className="mt-1.5 hidden rounded-full bg-white/10 px-2 py-0.5 text-[10px] text-white/75 sm:inline-block">
          Field mean · per-pixel map unavailable
        </div>
      )}
    </div>
  );
}

export default function NdviHeroMap({
  fieldId,
  fieldState,
  loaded,
  selectedDate,
  onSelectDate,
}: {
  fieldId: string | undefined;
  fieldState: FieldState;
  loaded: SatelliteLoaded | null;
  selectedDate: string | null;
  onSelectDate: (date: string) => void;
}) {
  const isDark = useIsDark();
  const reducedMotion = usePrefersReducedMotion();
  const actionsRef = useRef<ViewportActions | null>(null);

  const [prefs, setPrefs] = useState<MapPrefs>(loadPrefs);
  const [showNdvi, setShowNdvi] = useState(true);

  const updatePrefs = useCallback((patch: Partial<MapPrefs>) => {
    setPrefs((prev) => {
      const next = { ...prev, ...patch };
      savePrefs(next);
      return next;
    });
  }, []);

  const observations = useMemo(
    () => loaded?.data?.observations ?? [],
    [loaded?.data?.observations],
  );
  const ramp = loaded?.data?.ndvi_ramp ?? DEFAULT_NDVI_RAMP;
  const effectiveDate =
    selectedDate && observations.some((o) => o.date === selectedDate)
      ? selectedDate
      : observations.length > 0
        ? observations[observations.length - 1].date
        : null;

  const selectedIndex = effectiveDate
    ? observations.findIndex((o) => o.date === effectiveDate)
    : -1;
  const selected = selectedIndex >= 0 ? observations[selectedIndex] : null;
  const previous = selectedIndex > 0 ? observations[selectedIndex - 1] : null;

  /* Playback belongs to one field: the field id is stored, so a switch to
    another field stops it without an effect. */
  const [playingField, setPlayingField] = useState<string | null>(null);
  const playing = fieldId !== undefined && playingField === fieldId;
  const setPlaying = useCallback(
    (next: boolean) => setPlayingField(next && fieldId ? fieldId : null),
    [fieldId],
  );

  const raster = useNdviRaster(
    fieldId,
    observations,
    effectiveDate,
    Boolean(loaded?.data?.ndvi_map_available),
  );

  // One timer for both scrubbers. It advances only after the current raster
  // finishes loading.
  useEffect(() => {
    if (!playing || reducedMotion || raster.loading) return;
    if (observations.length < 2) return;
    const timer = setTimeout(() => {
      const next = (Math.max(0, selectedIndex) + 1) % observations.length;
      onSelectDate(observations[next].date);
    }, PLAY_INTERVAL_MS);
    return () => clearTimeout(timer);
  }, [
    playing,
    reducedMotion,
    raster.loading,
    selectedIndex,
    observations,
    onSelectDate,
  ]);

  const field = fieldState.status === "ready" ? fieldState.field : null;

  const geometry = useMemo(() => {
    if (!field) return null;
    const rings: Leaflet.LatLngTuple[][] = field.geometry.coordinates.map(
      (ring) => ring.map(([lon, lat]) => [lat, lon] as Leaflet.LatLngTuple),
    );
    const roundedRings = rings.map((ring) => roundRing(ring, CORNER_RADIUS_M));
    const outerRing = rings[0] ?? [];
    const bounds = Leaflet.latLngBounds(outerRing);
    const maxBounds = bounds.pad(3);
    return { rings, roundedRings, outerRing, bounds, maxBounds };
  }, [field]);

  // Geometry loading skeleton
  if (fieldState.status === "loading") {
    return (
      <div
        aria-label="Loading field map"
        className="relative flex h-[clamp(22rem,55vh,36rem)] w-full items-center justify-center overflow-hidden rounded-2xl border bg-muted shadow-sm ring-1 ring-black/5 dark:ring-white/10"
      >
        <div className="flex flex-col items-center gap-2 text-muted-foreground/50">
          <Satellite className="size-10 animate-pulse" />
          <span className="text-xs font-medium">Loading field map…</span>
        </div>
      </div>
    );
  }

  if (!field || !geometry) {
    return null;
  }

  const { rings, roundedRings, outerRing, bounds, maxBounds } = geometry;

  const tileUrl =
    prefs.basemap === "satellite" ? ESRI_SATELLITE_URL : OSM_URL;
  const tileAttribution =
    prefs.basemap === "satellite" ? ESRI_ATTRIBUTION : OSM_ATTRIBUTION;

  const fallbackColor = selected ? ndviColor(selected.ndvi, ramp) : "#276b35";
  const hasRaster = Boolean(raster.url);
  const isSatellite = prefs.basemap === "satellite";
  const ndviOn = Boolean(selected && showNdvi);
  const opacityScale = prefs.opacity / DEFAULT_PREFS.opacity;
  const colorOpacity = Math.min(1, 0.92 * opacityScale);
  const tintOpacity = Math.min(
    1,
    (isSatellite ? 0.45 : 0.85) * opacityScale,
  );
  const maskRings = [WORLD_RING, ...roundedRings];

  const glassButton =
    "flex size-9 items-center justify-center rounded-xl border border-white/15 bg-black/50 text-white shadow-lg backdrop-blur-md transition hover:bg-black/65 focus-visible:ring-2 focus-visible:ring-white/70 focus-visible:outline-none";

  return (
    <div className="space-y-3">
      <div className="ndvi-hero relative isolate h-[clamp(22rem,55vh,36rem)] w-full overflow-hidden rounded-2xl border bg-muted shadow-sm ring-1 ring-black/5 dark:ring-white/10">
        <MapContainer
          key={field.id}
          bounds={bounds}
          maxBounds={maxBounds}
          maxBoundsViscosity={0.75}
          maxZoom={18}
          zoomControl={false}
          scrollWheelZoom={false}
          className="h-full w-full"
        >
          <TileLayer
            key={prefs.basemap}
            url={tileUrl}
            attribution={tileAttribution}
            maxZoom={19}
          />

          <MapViewportController
            fieldId={field.id}
            bounds={bounds}
            actionsRef={actionsRef}
          />

          {/* Survey Plate surroundings: mostly desaturated with dark multiply or warm paper wash */}
          <Pane name="ndvi-desat" style={{ zIndex: 250 }}>
            {outerRing.length > 0 && (
              <LeafletPolygon
                positions={maskRings}
                pathOptions={{
                  stroke: false,
                  fillColor: "#808080",
                  fillOpacity: isDark ? 0.92 : 0.82,
                  interactive: false,
                }}
              />
            )}
          </Pane>
          <Pane name="ndvi-veil" style={{ zIndex: 260 }}>
            {outerRing.length > 0 && (
              <LeafletPolygon
                positions={maskRings}
                pathOptions={{
                  stroke: false,
                  fillColor: isDark ? "#131714" : "#f1ebdd",
                  fillOpacity: isDark ? 0.48 : 0.36,
                  interactive: false,
                }}
              />
            )}
          </Pane>

          {/* Dual-layer NDVI blend: strong color mode preserves aerial texture, normal tint anchors legend */}
          <Pane name="ndvi-color" style={{ zIndex: 410 }}>
            {ndviOn &&
              isSatellite &&
              (hasRaster && raster.url ? (
                <ImageOverlay
                  key={`color-${raster.url}`}
                  url={raster.url}
                  bounds={bounds}
                  opacity={colorOpacity}
                />
              ) : (
                <LeafletPolygon
                  positions={rings}
                  pathOptions={{
                    stroke: false,
                    fillColor: fallbackColor,
                    fillOpacity: colorOpacity,
                    interactive: false,
                  }}
                />
              ))}
          </Pane>
          <Pane name="ndvi-tint" style={{ zIndex: 420 }}>
            {ndviOn &&
              (hasRaster && raster.url ? (
                <ImageOverlay
                  key={`tint-${raster.url}`}
                  url={raster.url}
                  bounds={bounds}
                  opacity={tintOpacity}
                />
              ) : (
                <LeafletPolygon
                  positions={rings}
                  pathOptions={{
                    stroke: false,
                    fillColor: fallbackColor,
                    fillOpacity: tintOpacity,
                    interactive: false,
                  }}
                />
              ))}
          </Pane>

          {/* Survey Plate cadastral boundary: rounded ink casing with warm-paper dashes */}
          <Pane name="ndvi-edge" style={{ zIndex: 455 }}>
            <LeafletPolygon
              positions={roundedRings}
              pathOptions={{
                color: "#17130d",
                weight: 6.5,
                opacity: 0.85,
                lineJoin: "round",
                lineCap: "round",
                fill: false,
                interactive: false,
              }}
            />
            <LeafletPolygon
              positions={roundedRings}
              pathOptions={{
                color: "#f3ecdc",
                weight: 3,
                opacity: 1,
                dashArray: "12 6",
                lineJoin: "round",
                lineCap: "butt",
                fill: false,
                interactive: false,
              }}
            />
          </Pane>
        </MapContainer>

        <div className="ndvi-hero-vignette" aria-hidden="true" />

        <HeroHud
          field={field}
          loaded={loaded}
          selected={selected}
          previous={previous}
          ramp={ramp}
          raster={raster}
          showNdvi={showNdvi}
        />

        {/* Top-right floating controls */}
        <div className="pointer-events-auto absolute top-4 right-4 z-[1000] flex flex-col gap-1.5">
          <button
            type="button"
            onClick={() => actionsRef.current?.zoomIn()}
            aria-label="Zoom in"
            title="Zoom in"
            className={glassButton}
          >
            <Plus className="size-4" />
          </button>
          <button
            type="button"
            onClick={() => actionsRef.current?.zoomOut()}
            aria-label="Zoom out"
            title="Zoom out"
            className={glassButton}
          >
            <Minus className="size-4" />
          </button>
          <button
            type="button"
            onClick={() => actionsRef.current?.recenter()}
            aria-label="Recenter on field"
            title="Recenter on field"
            className={glassButton}
          >
            <Crosshair className="size-4" />
          </button>

          <Popover>
            <PopoverTrigger
              aria-label="Map layers and opacity"
              title="Map layers"
              className={glassButton}
            >
              <Layers className="size-4" />
            </PopoverTrigger>
            <PopoverContent align="end" side="left" className="w-64 space-y-4">
              <PopoverTitle>Map Layers</PopoverTitle>

              <div className="space-y-1.5">
                <p className="text-xs font-medium text-muted-foreground">
                  Basemap
                </p>
                <div className="grid grid-cols-2 gap-1 rounded-lg bg-muted p-1">
                  {(["satellite", "map"] as const).map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => updatePrefs({ basemap: mode })}
                      className={cn(
                        "rounded-md px-2.5 py-1.5 text-xs font-medium capitalize transition",
                        prefs.basemap === mode
                          ? "bg-background text-foreground shadow-sm"
                          : "text-muted-foreground hover:text-foreground",
                      )}
                    >
                      {mode}
                    </button>
                  ))}
                </div>
              </div>

              <div className="flex items-center justify-between">
                <label
                  htmlFor="ndvi-layer-toggle"
                  className="text-xs font-medium text-foreground"
                >
                  NDVI overlay
                </label>
                <input
                  id="ndvi-layer-toggle"
                  type="checkbox"
                  checked={showNdvi}
                  onChange={(e) => setShowNdvi(e.target.checked)}
                  className="size-4 accent-primary"
                />
              </div>

              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-xs">
                  <label
                    htmlFor="ndvi-opacity-slider"
                    className="font-medium text-muted-foreground"
                  >
                    Overlay opacity
                  </label>
                  <span className="tabular-nums text-foreground">
                    {Math.round(prefs.opacity * 100)}%
                  </span>
                </div>
                <input
                  id="ndvi-opacity-slider"
                  type="range"
                  min={40}
                  max={100}
                  step={5}
                  disabled={!showNdvi}
                  value={Math.round(prefs.opacity * 100)}
                  onChange={(e) =>
                    updatePrefs({ opacity: Number(e.target.value) / 100 })
                  }
                  className="w-full accent-primary disabled:opacity-40"
                />
              </div>
            </PopoverContent>
          </Popover>
        </div>

        {/* Desktop timeline scrubber overlaid at bottom of map */}
        {observations.length > 1 && effectiveDate && (
          <TimelineScrubber
            observations={observations}
            selectedDate={effectiveDate}
            onSelectDate={onSelectDate}
            ramp={ramp}
            complete={Boolean(loaded?.data?.complete)}
            waiting={Boolean(loaded?.waiting)}
            reducedMotion={reducedMotion}
            playing={playing}
            onPlayingChange={setPlaying}
            variant="overlay"
            className="pointer-events-auto absolute inset-x-4 bottom-4 z-[1000] hidden sm:flex"
          />
        )}
      </div>

      {/* Mobile timeline scrubber below the map frame */}
      {observations.length > 1 && effectiveDate && (
        <TimelineScrubber
          observations={observations}
          selectedDate={effectiveDate}
          onSelectDate={onSelectDate}
          ramp={ramp}
          complete={Boolean(loaded?.data?.complete)}
          waiting={Boolean(loaded?.waiting)}
          reducedMotion={reducedMotion}
          playing={playing}
          onPlayingChange={setPlaying}
          variant="card"
          className="flex sm:hidden"
        />
      )}
    </div>
  );
}
