import { useEffect, useState, type ReactNode } from "react";
import { useParams } from "react-router-dom";
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ReferenceLine,
  XAxis,
  YAxis,
} from "recharts";
import {
  CloudSun,
  Droplets,
  FlaskConical,
  Leaf,
  Wheat,
  type LucideIcon,
} from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import {
  ReloadErrorNote,
  ResultsPlaceholder,
} from "@/components/overview/ResultsStatus";
import { useDemoDateReloads } from "@/hooks/useDemoDateReloads";
import { useFieldResults } from "@/hooks/useFieldResults";
import { useFieldRoute } from "@/hooks/useFieldRoute";
import { dayToTime, formatAxisDay, formatDay } from "@/lib/format";
import {
  getSatellite,
  getTrendsPage,
  type SatelliteObservation,
  type TimelineDay,
} from "@/services/fieldData";

/* The root zone: the top 5 of the 7 soil layers (ROOT_ZONE_LAYERS in the
  API). The depths come from the layer thicknesses in the sim's
  dk_soils_7layer.json: 150, 150, 300, 300 and 300 mm. */
const ROOT_ZONE_LAYERS = [
  "Layer 1 (0–15 cm)",
  "Layer 2 (15–30 cm)",
  "Layer 3 (30–60 cm)",
  "Layer 4 (60–90 cm)",
  "Layer 5 (90–120 cm)",
];

const laiNdviConfig = {
  lai: { label: "APSIM LAI (m²/m²)", color: "var(--chart-1)" },
  ndvi: { label: "Sentinel-2 NDVI", color: "var(--chart-2)" },
} satisfies ChartConfig;

const biomassConfig = {
  biomass: { label: "Biomass (g/m²)", color: "var(--chart-1)" },
  grain_yield: { label: "Grain yield (kg/ha)", color: "var(--chart-3)" },
} satisfies ChartConfig;

const nitrogenConfig = {
  biomass_n: { label: "Biomass N (g/m²)", color: "var(--chart-1)" },
  grain_n: { label: "Grain N (g/m²)", color: "var(--chart-4)" },
} satisfies ChartConfig;

const weatherConfig = {
  temp_c: { label: "Mean temp (°C)", color: "var(--chart-1)" },
  rain_mm: { label: "Rainfall (mm)", color: "var(--chart-2)" },
} satisfies ChartConfig;

// One colour per layer, layer_0 to layer_4, as the chart rows name them
const soilConfig: ChartConfig = Object.fromEntries(
  ROOT_ZONE_LAYERS.map((label, i) => [
    `layer_${i}`,
    { label, color: `var(--chart-${i + 1})` },
  ]),
);

// One point of every chart: the medians of one day over the weather runs
type Row = {
  time: number;
  lai: number;
  ndvi: number | null;
  biomass: number;
  grain_yield: number;
  biomass_n: number | null;
  grain_n: number | null;
  temp_c: number | null;
  rain_mm: number | null;
  // layer_0 to layer_4: plant available water of each root-zone layer, mm
  [layer: `layer_${number}`]: number | undefined;
};

function buildRows(
  days: TimelineDay[],
  observations: SatelliteObservation[],
): Row[] {
  const ndviByDate = new Map(observations.map((o) => [o.date, o.ndvi]));
  return days.map((day) => {
    const row: Row = {
      time: dayToTime(day.date),
      lai: day.lai.median,
      ndvi: ndviByDate.get(day.date) ?? null,
      biomass: day.biomass.median,
      grain_yield: day.grain_yield.median,
      biomass_n: day.biomass_n?.median ?? null,
      grain_n: day.grain_n?.median ?? null,
      temp_c: day.temp_c ?? null,
      rain_mm: day.rain_mm ?? null,
    };
    day.paw_layers?.slice(0, ROOT_ZONE_LAYERS.length).forEach((range, i) => {
      row[`layer_${i}`] = range.median;
    });
    return row;
  });
}

/* The clear Sentinel-2 dates of the field, for the NDVI line. They load
  apart from the page, because the first call can take several seconds
  while the API downloads the season. error is set when they did not load. */
function useSatellitePoints(fieldId: string | null) {
  const reloads = useDemoDateReloads();
  const [loaded, setLoaded] = useState<{
    fieldId: string;
    observations: SatelliteObservation[];
    error: boolean;
  } | null>(null);

  useEffect(() => {
    if (fieldId === null) return;
    let active = true;
    getSatellite(fieldId)
      .then((series) => {
        if (active)
          setLoaded({
            fieldId,
            observations: series.observations,
            error: false,
          });
      })
      .catch(() => {
        if (active) setLoaded({ fieldId, observations: [], error: true });
      });
    return () => {
      active = false;
    };
  }, [fieldId, reloads]);

  return loaded?.fieldId === fieldId
    ? loaded
    : { observations: [], error: false };
}

/* A card with an icon, a title and a line that says where the data comes
  from. */
function TrendCard({
  icon: Icon,
  title,
  source,
  children,
}: {
  icon: LucideIcon;
  title: string;
  source: string;
  children: ReactNode;
}) {
  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <div className="rounded-lg bg-primary/10 p-2 text-primary">
            <Icon className="size-5" />
          </div>
          <div>
            <CardTitle>{title}</CardTitle>
            <p className="text-xs text-muted-foreground">{source}</p>
          </div>
        </div>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

/* The frame that every chart on this page shares: a time axis over the
  season, a tooltip with the day, a legend, and a dashed line on the demo
  date. children are the axes and series of one chart. Every chart names
  its left axis "left", so the demo date line knows which axis to use. */
function SeasonChart({
  config,
  rows,
  asOf,
  children,
}: {
  config: ChartConfig;
  rows: Row[];
  asOf: number;
  children: ReactNode;
}) {
  return (
    <ChartContainer config={config} className="h-72 w-full">
      <ComposedChart data={rows}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis
          dataKey="time"
          type="number"
          scale="time"
          domain={["dataMin", "dataMax"]}
          tickFormatter={formatAxisDay}
        />
        <ChartTooltip
          content={
            <ChartTooltipContent
              labelFormatter={(_, payload) => {
                const time = payload?.[0]?.payload?.time;
                return typeof time === "number" ? formatAxisDay(time) : "";
              }}
            />
          }
        />
        <Legend />
        <ReferenceLine
          x={asOf}
          yAxisId="left"
          stroke="var(--muted-foreground)"
          strokeDasharray="4 4"
        />
        {children}
      </ComposedChart>
    </ChartContainer>
  );
}

function axisLabel(value: string, side: "left" | "right") {
  return side === "left"
    ? { value, angle: -90, position: "insideLeft" as const }
    : { value, angle: 90, position: "insideRight" as const };
}

function NoData({ children }: { children: ReactNode }) {
  return <p className="text-sm text-muted-foreground">{children}</p>;
}

export default function FieldTrends() {
  const { id } = useParams();
  const result = useFieldResults(id, getTrendsPage);
  const satellite = useSatellitePoints(useFieldRoute());

  const details = result.status === "ready" ? result.data.details : null;
  const rows = details ? buildRows(details.days, satellite.observations) : [];
  const asOf = details ? dayToTime(details.as_of) : 0;
  const hasNitrogen = rows.some((r) => r.biomass_n !== null);
  const hasWeather = rows.some((r) => r.temp_c !== null || r.rain_mm !== null);
  const layerCount = Math.min(
    details?.days.find((day) => day.paw_layers)?.paw_layers?.length ?? 0,
    ROOT_ZONE_LAYERS.length,
  );

  return (
    <section className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold text-primary">Field Trends</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          The season of this field: APSIM crop and soil estimates, Sentinel-2
          NDVI and DMI weather.
          {details && ` As of ${formatDay(details.as_of, "long")}.`}
        </p>
      </div>

      <ResultsPlaceholder result={result} what="field trends" fieldId={id} />

      {result.status === "ready" && (
        <ReloadErrorNote message={result.reloadError} />
      )}

      {details && (
        <div className="grid grid-cols-1 gap-6">
          {/* FR-14, UC-08 */}
          <TrendCard
            icon={Leaf}
            title="Modelled LAI vs Sentinel-2 NDVI"
            source="APSIM Leaf Area Index (m²/m²) next to clear-sky Sentinel-2 NDVI"
          >
            <SeasonChart config={laiNdviConfig} rows={rows} asOf={asOf}>
              <YAxis yAxisId="left" label={axisLabel("LAI (m²/m²)", "left")} />
              <YAxis
                yAxisId="right"
                orientation="right"
                domain={[0, 1]}
                label={axisLabel("NDVI", "right")}
              />
              <Line
                yAxisId="left"
                dataKey="lai"
                name={laiNdviConfig.lai.label}
                stroke="var(--color-lai)"
                strokeWidth={2}
                dot={false}
              />
              {/* NDVI exists only on clear days: connect the dots over the
                cloudy days in between */}
              <Line
                yAxisId="right"
                dataKey="ndvi"
                name={laiNdviConfig.ndvi.label}
                stroke="var(--color-ndvi)"
                strokeWidth={2}
                connectNulls
                dot={{ r: 3 }}
              />
            </SeasonChart>
            {satellite.error ? (
              <p className="mt-2 text-xs text-muted-foreground">
                The Sentinel-2 data did not load, so only the APSIM LAI shows.
              </p>
            ) : (
              satellite.observations.length === 0 && (
                <p className="mt-2 text-xs text-muted-foreground">
                  No clear Sentinel-2 day is stored for this field yet, so only
                  the APSIM LAI shows.
                </p>
              )
            )}
          </TrendCard>

          {/* FR-13, UC-08 */}
          <TrendCard
            icon={Wheat}
            title="Biomass and Grain Yield"
            source="APSIM estimates, the median over the weather runs"
          >
            <SeasonChart config={biomassConfig} rows={rows} asOf={asOf}>
              <YAxis
                yAxisId="left"
                label={axisLabel("Biomass (g/m²)", "left")}
              />
              <YAxis
                yAxisId="right"
                orientation="right"
                label={axisLabel("Yield (kg/ha)", "right")}
              />
              <Line
                yAxisId="left"
                dataKey="biomass"
                name={biomassConfig.biomass.label}
                stroke="var(--color-biomass)"
                strokeWidth={2}
                dot={false}
              />
              <Line
                yAxisId="right"
                dataKey="grain_yield"
                name={biomassConfig.grain_yield.label}
                stroke="var(--color-grain_yield)"
                strokeWidth={2}
                dot={false}
              />
            </SeasonChart>
          </TrendCard>

          {/* UC-08 */}
          <TrendCard
            icon={FlaskConical}
            title="Nitrogen"
            source="APSIM nitrogen in the biomass and in the grain (g/m²)"
          >
            {hasNitrogen ? (
              <SeasonChart config={nitrogenConfig} rows={rows} asOf={asOf}>
                <YAxis
                  yAxisId="left"
                  label={axisLabel("Nitrogen (g/m²)", "left")}
                />
                <Line
                  yAxisId="left"
                  dataKey="biomass_n"
                  name={nitrogenConfig.biomass_n.label}
                  stroke="var(--color-biomass_n)"
                  strokeWidth={2}
                  dot={false}
                />
                <Line
                  yAxisId="left"
                  dataKey="grain_n"
                  name={nitrogenConfig.grain_n.label}
                  stroke="var(--color-grain_n)"
                  strokeWidth={2}
                  dot={false}
                />
              </SeasonChart>
            ) : (
              <NoData>This simulation has no nitrogen data.</NoData>
            )}
          </TrendCard>

          {/* UC-08, NFR-06 */}
          <TrendCard
            icon={Droplets}
            title="Soil Water in the Root Zone"
            source="APSIM estimate of the plant available water in each layer (mm), not a sensor reading"
          >
            {layerCount > 0 ? (
              <SeasonChart config={soilConfig} rows={rows} asOf={asOf}>
                <YAxis yAxisId="left" label={axisLabel("PAW (mm)", "left")} />
                {ROOT_ZONE_LAYERS.slice(0, layerCount).map((label, i) => (
                  <Line
                    key={label}
                    yAxisId="left"
                    dataKey={`layer_${i}`}
                    name={label}
                    stroke={`var(--color-layer_${i})`}
                    strokeWidth={2}
                    dot={false}
                  />
                ))}
              </SeasonChart>
            ) : (
              <NoData>This simulation has no soil water per layer.</NoData>
            )}
          </TrendCard>

          {/* FR-13 */}
          <TrendCard
            icon={CloudSun}
            title="Weather History"
            source="DMI daily mean temperature (°C) and rain (mm) up to the demo date"
          >
            {hasWeather ? (
              <SeasonChart config={weatherConfig} rows={rows} asOf={asOf}>
                <YAxis
                  yAxisId="left"
                  label={axisLabel("Temp (°C)", "left")}
                />
                <YAxis
                  yAxisId="right"
                  orientation="right"
                  label={axisLabel("Rain (mm)", "right")}
                />
                <Bar
                  yAxisId="right"
                  dataKey="rain_mm"
                  name={weatherConfig.rain_mm.label}
                  fill="var(--color-rain_mm)"
                  opacity={0.45}
                />
                <Line
                  yAxisId="left"
                  dataKey="temp_c"
                  name={weatherConfig.temp_c.label}
                  stroke="var(--color-temp_c)"
                  strokeWidth={2}
                  dot={false}
                />
              </SeasonChart>
            ) : (
              <NoData>
                No DMI weather is stored for this field&apos;s season yet.
              </NoData>
            )}
          </TrendCard>
        </div>
      )}
    </section>
  );
}
