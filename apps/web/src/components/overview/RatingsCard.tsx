import type { Overview, Rating } from "@/services/fieldData";
import { ChartNoAxesColumnIncreasing } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

interface RatingsCardProps {
  metrics: Overview["metrics"];
}

const RATING_STYLES: Record<Rating, string> = {
  worst: "bg-red-500/20 text-red-800 dark:text-red-200",
  poor: "bg-orange-500/20 text-orange-800 dark:text-orange-200",
  fair: "bg-yellow-500/20 text-yellow-800 dark:text-yellow-200",
  good: "bg-green-500/20 text-green-800 dark:text-green-200",
  great: "bg-emerald-500/20 text-emerald-800 dark:text-emerald-200",
};

function formatMetricValue(
  value: Overview["metrics"]["lai"]["value"],
  unit: string,
  digits = 1,
): string {
  if (!value) return "Unavailable";
  if (unit === "kg/ha") {
    return `${(value.median / 1000).toFixed(1)} t/ha`;
  }
  return `${value.median.toFixed(digits)} ${unit}`;
}

function RatingIndicator({ rating }: { rating: Rating | null }) {
  if (rating === null) {
    return (
      <span className="rounded-full bg-muted px-3 py-1 text-sm font-medium text-muted-foreground">
        Not rated
      </span>
    );
  }

  return (
    <span
      className={`rounded-full px-3 py-1 text-sm font-medium ${RATING_STYLES[rating]}`}
    >
      {rating.charAt(0).toUpperCase() + rating.slice(1)}
    </span>
  );
}

export default function RatingsCard({ metrics }: RatingsCardProps) {
  const stale =
    metrics.lai.stale || metrics.paw.stale || metrics.predicted_yield.stale;
  const ratings = [
    {
      name: "Leaf Area Index (LAI)",
      rating: metrics.lai.rating,
      valueText: formatMetricValue(metrics.lai.value, metrics.lai.unit, 2),
      description: "APSIM-simulated crop canopy development",
    },
    {
      name: "Plant Available Water (PAW)",
      rating: metrics.paw.rating,
      valueText: formatMetricValue(metrics.paw.value, metrics.paw.unit, 0),
      description: "APSIM-estimated root-zone water (not a soil sensor reading)",
    },
    {
      name: "Predicted Yield",
      rating: metrics.predicted_yield.rating,
      valueText: formatMetricValue(
        metrics.predicted_yield.value,
        metrics.predicted_yield.unit,
        1,
      ),
      description: "APSIM-simulated harvest yield estimate",
    },
  ];

  return (
    <Card className="h-full">
      <CardHeader>
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="rounded-lg bg-primary/10 p-2 text-primary">
              <ChartNoAxesColumnIncreasing className="size-5" />
            </div>
            <div>
              <CardTitle>Crop Condition</CardTitle>
              <p className="text-xs text-muted-foreground">
                APSIM model estimates
              </p>
            </div>
          </div>
          {stale && (
            <span className="rounded-full bg-amber-500/20 px-2.5 py-0.5 text-xs font-medium text-amber-800 dark:text-amber-200">
              Outdated
            </span>
          )}
        </div>
      </CardHeader>

      <CardContent className="space-y-5">
        {ratings.map((item, index) => (
          <div key={item.name}>
            <div className="flex items-center justify-between gap-4">
              <div>
                <p className="font-medium">
                  {item.name}{" "}
                  <span className="font-semibold text-primary">
                    · {item.valueText}
                  </span>
                </p>
                <p className="text-sm text-muted-foreground">
                  {item.description}
                </p>
              </div>

              <RatingIndicator rating={item.rating} />
            </div>

            {index < ratings.length - 1 && <div className="mt-5 border-b" />}
          </div>
        ))}
      </CardContent>
    </Card>
  );
}
