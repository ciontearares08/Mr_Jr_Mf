import { Droplets, Leaf, Wheat, type LucideIcon } from "lucide-react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  XAxis,
  YAxis,
} from "recharts";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  ChartContainer,
  ChartTooltip,
  type ChartConfig,
} from "@/components/ui/chart";
import type { TimelineDay, TimelineDetails } from "@/services/fieldData";

// The TimelineDay columns drawn here, each with its own chart
type Column = "grain_yield" | "lai" | "paw";

// Titles and decimals as on the overview cards (YieldCard, RatingsCard)
const CHARTS: {
  column: Column;
  title: string;
  icon: LucideIcon;
  digits: number;
}[] = [
  { column: "grain_yield", title: "Predicted Yield", icon: Wheat, digits: 2 },
  { column: "lai", title: "Leaf Area Index (LAI)", icon: Leaf, digits: 2 },
  {
    column: "paw",
    title: "Plant Available Water (PAW)",
    icon: Droplets,
    digits: 2,
  },
];

// One colour for every chart: each chart has one series
const chartConfig = {
  median: { label: "Median", color: "var(--chart-1)" },
} satisfies ChartConfig;

type Point = {
  // Midnight UTC of the day, so the x axis can be a time scale
  time: number;
  band: [number, number];
  median: number;
};

function dayTime(iso: string): number {
  const [y, m, d] = iso.split("-").map(Number);
  return Date.UTC(y, (m || 1) - 1, d || 1);
}

function longDate(time: number): string {
  return new Date(time).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

function shortDate(time: number): string {
  return new Date(time).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
}

function points(days: TimelineDay[], column: Column): Point[] {
  return days.map((day) => {
    const range = day[column];
    return {
      time: dayTime(day.date),
      band: [range.min, range.max],
      median: range.median,
    };
  });
}

/* ChartTooltipContent shows one value per series, so it cannot show the
  band's lowest and highest run. Same box as ChartTooltipContent. */
function BandTooltip({
  active,
  payload,
  unit,
  digits,
}: {
  active?: boolean;
  payload?: { payload?: Point }[];
  unit: string;
  digits: number;
}) {
  const point = payload?.[0]?.payload;
  if (!active || !point) return null;
  const format = (n: number) => n.toFixed(digits);
  return (
    <div className="rounded-lg border border-border/50 bg-background px-2.5 py-1.5 text-xs shadow-xl">
      <p className="font-medium">{longDate(point.time)}</p>
      <p className="text-muted-foreground">
        Median{" "}
        <span className="font-mono font-medium text-foreground tabular-nums">
          {format(point.median)} {unit}
        </span>
      </p>
      <p className="text-muted-foreground">
        Range{" "}
        <span className="font-mono text-foreground tabular-nums">
          {format(point.band[0])} – {format(point.band[1])} {unit}
        </span>
      </p>
    </div>
  );
}

function BandChart({
  title,
  icon: Icon,
  unit,
  digits,
  data,
  asOf,
}: {
  title: string;
  icon: LucideIcon;
  unit: string;
  digits: number;
  data: Point[];
  // null when the demo date is outside the season
  asOf: number | null;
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
            <p className="text-xs text-muted-foreground">{unit}</p>
          </div>
        </div>
      </CardHeader>
      <CardContent>
        <ChartContainer config={chartConfig} className="h-56 w-full">
          <ComposedChart
            accessibilityLayer
            data={data}
            margin={{ left: 12, right: 12, top: 12, bottom: 12 }}
          >
            <CartesianGrid vertical={false} />
            <XAxis
              dataKey="time"
              type="number"
              scale="time"
              domain={["dataMin", "dataMax"]}
              minTickGap={40}
              tickFormatter={shortDate}
              tickLine={false}
              axisLine={false}
            />
            <YAxis
              width={48}
              tickLine={false}
              axisLine={false}
              tickFormatter={(value: number) =>
                value.toFixed(value >= 100 ? 0 : 1)
              }
            />
            <ChartTooltip
              cursor={{ strokeDasharray: "3 3" }}
              content={<BandTooltip unit={unit} digits={digits} />}
            />
            <Area
              dataKey="band"
              type="monotone"
              fill="var(--color-median)"
              fillOpacity={0.2}
              stroke="none"
              isAnimationActive={false}
              activeDot={false}
            />
            <Line
              dataKey="median"
              type="monotone"
              stroke="var(--color-median)"
              strokeWidth={2}
              dot={false}
              isAnimationActive={false}
            />
            {asOf !== null && (
              <ReferenceLine
                x={asOf}
                stroke="var(--color-amber-500)"
                strokeWidth={2}
                label={{
                  value: "Demo date",
                  position: "insideTopLeft",
                  fontSize: 11,
                  fill: "var(--color-muted-foreground)",
                }}
              />
            )}
          </ComposedChart>
        </ChartContainer>
      </CardContent>
    </Card>
  );
}

/* Yield, LAI and soil water through the season, from every weather run of
  the newest job: the line is the median run, the band goes from the lowest
  to the highest run. Before the demo date the runs share the real weather,
  so the band is narrow; after it each run has its own weather year. */
export default function SeasonCharts({
  details,
}: {
  details: TimelineDetails;
}) {
  if (details.days.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        The newest run has no daily values to draw.
      </p>
    );
  }
  const asOfTime = dayTime(details.as_of);
  // The demo date line is only drawn when it is inside the season
  const first = dayTime(details.days[0].date);
  const last = dayTime(details.days[details.days.length - 1].date);
  const asOf = asOfTime >= first && asOfTime <= last ? asOfTime : null;

  return (
    <section className="space-y-4">
      <div>
        <h2 className="text-xl font-semibold">Through the Season</h2>
        <p className="text-sm text-muted-foreground">
          Line: median of the weather runs. Band: lowest to highest run.
          {asOf !== null && " The amber line is the demo date."}
        </p>
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {CHARTS.map(({ column, title, icon, digits }) => (
          <BandChart
            key={column}
            title={title}
            icon={icon}
            unit={details.units[column] ?? ""}
            digits={digits}
            data={points(details.days, column)}
            asOf={asOf}
          />
        ))}
      </div>
    </section>
  );
}
