import { useEffect, useMemo, useState } from "react";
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
import { CloudSun, Droplets, FlaskConical, Leaf, Wheat } from "lucide-react";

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
import { useFieldResults } from "@/hooks/useFieldResults";
import { useFieldRoute } from "@/hooks/useFieldRoute";
import {
  getSatellite,
  getTimelineDetails,
  type SatelliteObservation,
  type TimelineDay,
} from "@/services/fieldData";
import { DEMO_DATE_CHANGED } from "@/services/fields";

function dayTime(iso: string): number {
  const [y, m, d] = iso.split("-").map(Number);
  return Date.UTC(y, (m || 1) - 1, d || 1);
}

function shortDate(time: number): string {
  return new Date(time).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
}

function formatDate(iso: string): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

const LAYER_COLORS = [
  "var(--chart-1)",
  "var(--chart-2)",
  "var(--chart-3)",
  "var(--chart-4)",
  "var(--chart-5)",
];

const LAYER_LABELS = [
  "Layer 1 (0–15 cm)",
  "Layer 2 (15–30 cm)",
  "Layer 3 (30–60 cm)",
  "Layer 4 (60–90 cm)",
  "Layer 5 (90–120 cm)",
];

function useSatellitePoints(fieldId: string | undefined, enabled: boolean) {
  const [observations, setObservations] = useState<SatelliteObservation[]>([]);
  const [reloads, setReloads] = useState(0);

  useEffect(() => {
    const bump = () => setReloads((n) => n + 1);
    window.addEventListener(DEMO_DATE_CHANGED, bump);
    return () => window.removeEventListener(DEMO_DATE_CHANGED, bump);
  }, []);

  useEffect(() => {
    if (!fieldId || !enabled) return;
    let active = true;
    getSatellite(fieldId)
      .then((res) => {
        if (active) setObservations(res.observations);
      })
      .catch(() => {
        if (active) setObservations([]);
      });
    return () => {
      active = false;
    };
  }, [fieldId, enabled, reloads]);

  return observations;
}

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

function buildSoilConfig(count: number): ChartConfig {
  const cfg: ChartConfig = {};
  for (let i = 0; i < count; i++) {
    cfg[`layer_${i}`] = {
      label: LAYER_LABELS[i] ?? `Layer ${i + 1}`,
      color: LAYER_COLORS[i % LAYER_COLORS.length],
    };
  }
  return cfg;
}

function buildRows(
  days: TimelineDay[],
  observations: SatelliteObservation[],
) {
  const ndviByDate = new Map(observations.map((o) => [o.date, o.ndvi]));
  const rows = days.map((day) => {
    const layers: Record<string, number | undefined> = {};
    if (day.paw_layers) {
      day.paw_layers.slice(0, 5).forEach((r, idx) => {
        layers[`layer_${idx}`] = Number(r.median.toFixed(1));
      });
    }
    return {
      time: dayTime(day.date),
      date: day.date,
      lai: Number(day.lai.median.toFixed(2)),
      ndvi: ndviByDate.has(day.date)
        ? Number(ndviByDate.get(day.date)!.toFixed(2))
        : null,
      biomass: Number(day.biomass.median.toFixed(1)),
      grain_yield: Number(day.grain_yield.median.toFixed(0)),
      biomass_n:
        day.biomass_n != null ? Number(day.biomass_n.median.toFixed(2)) : null,
      grain_n:
        day.grain_n != null ? Number(day.grain_n.median.toFixed(2)) : null,
      temp_c: day.temp_c ?? null,
      rain_mm: day.rain_mm ?? null,
      ...layers,
    };
  });
  return rows;
}

export default function FieldTrends() {
  const { id } = useParams();
  const validFieldId = useFieldRoute();
  const result = useFieldResults(id, getTimelineDetails);
  const ready = result.status === "ready" ? result : null;
  const observations = useSatellitePoints(id, validFieldId !== null);

  const rows = useMemo(
    () => (ready ? buildRows(ready.data.days, observations) : []),
    [ready, observations],
  );

  const hasNitrogen = useMemo(
    () => rows.some((r) => r.biomass_n !== null || r.grain_n !== null),
    [rows],
  );

  const layerCount = useMemo(() => {
    if (!ready) return 0;
    const sample = ready.data.days.find((d) => d.paw_layers?.length);
    return sample?.paw_layers ? Math.min(sample.paw_layers.length, 5) : 0;
  }, [ready]);

  const soilConfig = useMemo(() => buildSoilConfig(layerCount), [layerCount]);

  const hasWeather = useMemo(
    () => rows.some((r) => r.temp_c !== null || r.rain_mm !== null),
    [rows],
  );

  const asOfMs = ready ? dayTime(ready.data.as_of) : null;

  return (
    <section className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold text-primary">Field Trends</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Historical and simulated season trends across APSIM crop/soil
          estimates, Sentinel-2 satellite NDVI, and DMI weather.
          {ready && ` As of ${formatDate(ready.data.as_of)}.`}
        </p>
      </div>

      <ResultsPlaceholder result={result} what="field trends" fieldId={id} />

      {ready && (
        <>
          <ReloadErrorNote message={ready.reloadError} />

          <div className="grid grid-cols-1 gap-6">
            {/* 1. LAI vs Satellite NDVI (FR-14, UC-08) */}
            <Card>
              <CardHeader>
                <div className="flex items-center gap-2">
                  <div className="rounded-lg bg-primary/10 p-2 text-primary">
                    <Leaf className="size-5" />
                  </div>
                  <div>
                    <CardTitle>Modelled LAI vs Sentinel-2 NDVI</CardTitle>
                    <p className="text-xs text-muted-foreground">
                      APSIM Leaf Area Index (m²/m²) compared with clear-sky
                      Sentinel-2 NDVI observations
                    </p>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                {rows.length === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    No simulation data available for this field.
                  </p>
                ) : (
                  <>
                    <ChartContainer
                      config={laiNdviConfig}
                      className="h-72 w-full"
                    >
                      <ComposedChart data={rows}>
                        <CartesianGrid strokeDasharray="3 3" />
                        <XAxis
                          dataKey="time"
                          type="number"
                          scale="time"
                          domain={["dataMin", "dataMax"]}
                          tickFormatter={shortDate}
                        />
                        <YAxis
                          yAxisId="lai"
                          label={{
                            value: "LAI (m²/m²)",
                            angle: -90,
                            position: "insideLeft",
                          }}
                        />
                        <YAxis
                          yAxisId="ndvi"
                          orientation="right"
                          domain={[0, 1]}
                          label={{
                            value: "NDVI",
                            angle: 90,
                            position: "insideRight",
                          }}
                        />
                        <ChartTooltip
                          content={
                            <ChartTooltipContent
                              labelFormatter={(_, payload) => {
                                const t = payload?.[0]?.payload?.time;
                                return typeof t === "number"
                                  ? shortDate(t)
                                  : "";
                              }}
                            />
                          }
                        />
                        <Legend />
                        {asOfMs !== null && (
                          <ReferenceLine
                            x={asOfMs}
                            yAxisId="lai"
                            stroke="var(--muted-foreground)"
                            strokeDasharray="4 4"
                          />
                        )}
                        <Line
                          yAxisId="lai"
                          type="monotone"
                          dataKey="lai"
                          name="APSIM LAI (m²/m²)"
                          stroke="var(--color-lai)"
                          strokeWidth={2}
                          dot={false}
                        />
                        <Line
                          yAxisId="ndvi"
                          type="monotone"
                          dataKey="ndvi"
                          name="Sentinel-2 NDVI"
                          stroke="var(--color-ndvi)"
                          strokeWidth={2}
                          connectNulls
                          dot={{ r: 3 }}
                        />
                      </ComposedChart>
                    </ChartContainer>
                    {observations.length === 0 && (
                      <p className="mt-2 text-xs text-muted-foreground">
                        No clear Sentinel-2 NDVI observations are stored yet for
                        this field; showing APSIM LAI only.
                      </p>
                    )}
                  </>
                )}
              </CardContent>
            </Card>

            {/* 2. Biomass & Yield (FR-13, UC-08) */}
            <Card>
              <CardHeader>
                <div className="flex items-center gap-2">
                  <div className="rounded-lg bg-primary/10 p-2 text-primary">
                    <Wheat className="size-5" />
                  </div>
                  <div>
                    <CardTitle>Biomass &amp; Grain Yield Development</CardTitle>
                    <p className="text-xs text-muted-foreground">
                      APSIM model estimates (median across weather ensemble)
                    </p>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                <ChartContainer config={biomassConfig} className="h-72 w-full">
                  <ComposedChart data={rows}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis
                      dataKey="time"
                      type="number"
                      scale="time"
                      domain={["dataMin", "dataMax"]}
                      tickFormatter={shortDate}
                    />
                    <YAxis
                      yAxisId="biomass"
                      label={{
                        value: "Biomass (g/m²)",
                        angle: -90,
                        position: "insideLeft",
                      }}
                    />
                    <YAxis
                      yAxisId="yield"
                      orientation="right"
                      label={{
                        value: "Yield (kg/ha)",
                        angle: 90,
                        position: "insideRight",
                      }}
                    />
                    <ChartTooltip
                      content={
                        <ChartTooltipContent
                          labelFormatter={(_, payload) => {
                            const t = payload?.[0]?.payload?.time;
                            return typeof t === "number" ? shortDate(t) : "";
                          }}
                        />
                      }
                    />
                    <Legend />
                    {asOfMs !== null && (
                      <ReferenceLine
                        x={asOfMs}
                        yAxisId="biomass"
                        stroke="var(--muted-foreground)"
                        strokeDasharray="4 4"
                      />
                    )}
                    <Line
                      yAxisId="biomass"
                      type="monotone"
                      dataKey="biomass"
                      name="Biomass (g/m²)"
                      stroke="var(--color-biomass)"
                      strokeWidth={2}
                      dot={false}
                    />
                    <Line
                      yAxisId="yield"
                      type="monotone"
                      dataKey="grain_yield"
                      name="Grain yield (kg/ha)"
                      stroke="var(--color-grain_yield)"
                      strokeWidth={2}
                      dot={false}
                    />
                  </ComposedChart>
                </ChartContainer>
              </CardContent>
            </Card>

            {/* 3. Nitrogen Evolution (UC-08) */}
            <Card>
              <CardHeader>
                <div className="flex items-center gap-2">
                  <div className="rounded-lg bg-primary/10 p-2 text-primary">
                    <FlaskConical className="size-5" />
                  </div>
                  <div>
                    <CardTitle>Nitrogen Evolution</CardTitle>
                    <p className="text-xs text-muted-foreground">
                      APSIM simulated biomass and grain nitrogen (g/m²)
                    </p>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                {!hasNitrogen ? (
                  <p className="text-sm text-muted-foreground">
                    Nitrogen data is not available in this simulation run.
                  </p>
                ) : (
                  <ChartContainer
                    config={nitrogenConfig}
                    className="h-72 w-full"
                  >
                    <ComposedChart data={rows}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis
                        dataKey="time"
                        type="number"
                        scale="time"
                        domain={["dataMin", "dataMax"]}
                        tickFormatter={shortDate}
                      />
                      <YAxis
                        label={{
                          value: "Nitrogen (g/m²)",
                          angle: -90,
                          position: "insideLeft",
                        }}
                      />
                      <ChartTooltip
                        content={
                          <ChartTooltipContent
                            labelFormatter={(_, payload) => {
                              const t = payload?.[0]?.payload?.time;
                              return typeof t === "number" ? shortDate(t) : "";
                            }}
                          />
                        }
                      />
                      <Legend />
                      {asOfMs !== null && (
                        <ReferenceLine
                          x={asOfMs}
                          stroke="var(--muted-foreground)"
                          strokeDasharray="4 4"
                        />
                      )}
                      <Line
                        type="monotone"
                        dataKey="biomass_n"
                        name="Biomass N (g/m²)"
                        stroke="var(--color-biomass_n)"
                        strokeWidth={2}
                        dot={false}
                      />
                      <Line
                        type="monotone"
                        dataKey="grain_n"
                        name="Grain N (g/m²)"
                        stroke="var(--color-grain_n)"
                        strokeWidth={2}
                        dot={false}
                      />
                    </ComposedChart>
                  </ChartContainer>
                )}
              </CardContent>
            </Card>

            {/* 4. Soil Water by Layer (UC-08, NFR-06) */}
            <Card>
              <CardHeader>
                <div className="flex items-center gap-2">
                  <div className="rounded-lg bg-primary/10 p-2 text-primary">
                    <Droplets className="size-5" />
                  </div>
                  <div>
                    <CardTitle>Soil Water Across Root-Zone Layers</CardTitle>
                    <p className="text-xs text-muted-foreground">
                      APSIM-estimated plant available water per soil layer (mm;
                      model estimate, not a direct sensor measurement)
                    </p>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                {layerCount === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    Per-layer soil water data is not available in this
                    simulation run.
                  </p>
                ) : (
                  <ChartContainer config={soilConfig} className="h-72 w-full">
                    <ComposedChart data={rows}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis
                        dataKey="time"
                        type="number"
                        scale="time"
                        domain={["dataMin", "dataMax"]}
                        tickFormatter={shortDate}
                      />
                      <YAxis
                        label={{
                          value: "PAW (mm)",
                          angle: -90,
                          position: "insideLeft",
                        }}
                      />
                      <ChartTooltip
                        content={
                          <ChartTooltipContent
                            labelFormatter={(_, payload) => {
                              const t = payload?.[0]?.payload?.time;
                              return typeof t === "number" ? shortDate(t) : "";
                            }}
                          />
                        }
                      />
                      <Legend />
                      {asOfMs !== null && (
                        <ReferenceLine
                          x={asOfMs}
                          stroke="var(--muted-foreground)"
                          strokeDasharray="4 4"
                        />
                      )}
                      {Array.from({ length: layerCount }, (_, i) => (
                        <Line
                          key={i}
                          type="monotone"
                          dataKey={`layer_${i}`}
                          name={LAYER_LABELS[i] ?? `Layer ${i + 1}`}
                          stroke={`var(--color-layer_${i})`}
                          strokeWidth={2}
                          dot={false}
                        />
                      ))}
                    </ComposedChart>
                  </ChartContainer>
                )}
              </CardContent>
            </Card>

            {/* 5. Weather Trends (FR-13) */}
            <Card>
              <CardHeader>
                <div className="flex items-center gap-2">
                  <div className="rounded-lg bg-primary/10 p-2 text-primary">
                    <CloudSun className="size-5" />
                  </div>
                  <div>
                    <CardTitle>Weather History</CardTitle>
                    <p className="text-xs text-muted-foreground">
                      DMI daily mean temperature (°C) and rainfall (mm) up to
                      the demo date
                    </p>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                {!hasWeather ? (
                  <p className="text-sm text-muted-foreground">
                    No DMI weather observations are stored for this field&apos;s
                    season yet.
                  </p>
                ) : (
                  <ChartContainer
                    config={weatherConfig}
                    className="h-72 w-full"
                  >
                    <ComposedChart data={rows}>
                      <CartesianGrid strokeDasharray="3 3" />
                      <XAxis
                        dataKey="time"
                        type="number"
                        scale="time"
                        domain={["dataMin", "dataMax"]}
                        tickFormatter={shortDate}
                      />
                      <YAxis
                        yAxisId="temp"
                        label={{
                          value: "Temp (°C)",
                          angle: -90,
                          position: "insideLeft",
                        }}
                      />
                      <YAxis
                        yAxisId="rain"
                        orientation="right"
                        label={{
                          value: "Rain (mm)",
                          angle: 90,
                          position: "insideRight",
                        }}
                      />
                      <ChartTooltip
                        content={
                          <ChartTooltipContent
                            labelFormatter={(_, payload) => {
                              const t = payload?.[0]?.payload?.time;
                              return typeof t === "number" ? shortDate(t) : "";
                            }}
                          />
                        }
                      />
                      <Legend />
                      <Bar
                        yAxisId="rain"
                        dataKey="rain_mm"
                        name="Rainfall (mm)"
                        fill="var(--color-rain_mm)"
                        opacity={0.45}
                      />
                      <Line
                        yAxisId="temp"
                        type="monotone"
                        dataKey="temp_c"
                        name="Mean temp (°C)"
                        stroke="var(--color-temp_c)"
                        strokeWidth={2}
                        dot={false}
                      />
                    </ComposedChart>
                  </ChartContainer>
                )}
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </section>
  );
}
