import { CloudRain, CloudSun, Droplets, Thermometer, Wind } from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { Overview } from "@/services/fieldData";

interface WeatherCardProps {
  weather: Overview["weather"];
  asOf: string;
}

function formatDate(iso: string): string {
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function formatTimestamp(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function WeatherCard({ weather, asOf }: WeatherCardProps) {
  return (
    <Card className="h-full">
      <CardHeader>
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="rounded-lg bg-primary/10 p-2 text-primary">
              <CloudSun className="size-5" />
            </div>
            <div>
              <CardTitle>Weather</CardTitle>
              <p className="text-xs text-muted-foreground">
                DMI meteorological data
              </p>
            </div>
          </div>
          {weather?.stale && (
            <span className="rounded-full bg-amber-500/20 px-2.5 py-0.5 text-xs font-medium text-amber-800 dark:text-amber-200">
              Outdated ({formatDate(weather.date)})
            </span>
          )}
        </div>
      </CardHeader>

      <CardContent>
        {weather === null ? (
          <p className="text-sm text-muted-foreground">
            No DMI weather data is available for {formatDate(asOf)} yet.
          </p>
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-lg bg-muted/50 p-3">
                <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <Thermometer className="size-3.5" aria-hidden="true" />
                  Temperature
                </p>
                <p className="mt-1 text-lg font-semibold">
                  {weather.temp_c.toFixed(1)} °C
                </p>
                <p className="text-xs text-muted-foreground">
                  {weather.temp_min_c.toFixed(1)}° / {weather.temp_max_c.toFixed(1)}°
                </p>
              </div>

              <div className="rounded-lg bg-muted/50 p-3">
                <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <CloudRain className="size-3.5" aria-hidden="true" />
                  Rainfall
                </p>
                <p className="mt-1 text-lg font-semibold">
                  {weather.rain_mm.toFixed(1)} mm
                </p>
              </div>

              <div className="rounded-lg bg-muted/50 p-3">
                <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <Wind className="size-3.5" aria-hidden="true" />
                  Wind
                </p>
                <p className="mt-1 text-lg font-semibold">
                  {weather.wind_ms !== null
                    ? `${weather.wind_ms.toFixed(1)} m/s`
                    : "Unavailable"}
                </p>
              </div>

              <div className="rounded-lg bg-muted/50 p-3">
                <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <Droplets className="size-3.5" aria-hidden="true" />
                  Humidity
                </p>
                <p className="mt-1 text-lg font-semibold">
                  {weather.humidity_pct !== null
                    ? `${Math.round(weather.humidity_pct)} %`
                    : "Unavailable"}
                </p>
              </div>
            </div>

            <p className="text-xs text-muted-foreground">
              Observation date: {formatDate(weather.date)} · Last updated{" "}
              {formatTimestamp(weather.updated_at)}
            </p>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
