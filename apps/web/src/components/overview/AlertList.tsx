import { AlertCircle } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "cn";
import type { Overview } from "@/services/fieldData";

interface AlertListProps {
  alerts: Overview["alerts"]["items"];
}

type Severity = Overview["alerts"]["items"][number]["severity"];

// Each severity has a light and a dark version. The card is a see-through
// tint of the colour, so it sits well on the light and on the dark page; the
// title and icon use a stronger shade, and the text keeps the theme colours.
const severityStyles: Record<
  Severity,
  { card: string; accent: string; badge: string }
> = {
  info: {
    card: "border-sky-500/50 bg-sky-500/10",
    accent: "text-sky-700 dark:text-sky-300",
    badge: "bg-sky-500/20 text-sky-800 dark:text-sky-200",
  },
  warning: {
    card: "border-amber-500/60 bg-amber-500/10",
    accent: "text-amber-700 dark:text-amber-300",
    badge: "bg-amber-500/20 text-amber-800 dark:text-amber-200",
  },
  critical: {
    card: "border-red-500/60 bg-red-500/10",
    accent: "text-red-700 dark:text-red-300",
    badge: "bg-red-500/20 text-red-800 dark:text-red-200",
  },
};

function formatDate(date: string): string {
  return new Date(`${date}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

export default function AlertList({ alerts }: AlertListProps) {
  if (alerts.length === 0) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Alerts</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">No alerts.</p>
        </CardContent>
      </Card>
    );
  }

  return (
    <section className="space-y-4">
      <h2 className="text-xl font-semibold">Alerts</h2>

      <div className="grid grid-cols-1 gap-4 w-full">
        {alerts.map((alert) => {
          const style = severityStyles[alert.severity];
          return (
            <Card key={alert.id} className={cn("w-full border-2", style.card)}>
              <CardHeader>
                <div className="flex items-start justify-between gap-3">
                  <div className={cn("flex items-center gap-2", style.accent)}>
                    <AlertCircle className="size-6 shrink-0" />
                    <CardTitle className="text-base">{alert.title}</CardTitle>
                  </div>

                  <span
                    className={cn(
                      "shrink-0 rounded-full px-3 py-1 text-xs font-semibold capitalize",
                      style.badge,
                    )}
                  >
                    {alert.severity}
                  </span>
                </div>
              </CardHeader>

              <CardContent className="space-y-3">
                <p className="text-sm text-foreground/80">{alert.reason}</p>

                <div className="rounded-lg border border-border/60 bg-background/60 p-3">
                  <p className="text-xs text-muted-foreground">
                    Recommended action
                  </p>
                  <p className="mt-1 text-sm font-medium">{alert.action}</p>
                </div>

                <p className="text-xs text-muted-foreground">
                  Opened on: {formatDate(alert.opened_on)}
                </p>
              </CardContent>
            </Card>
          );
        })}
      </div>
    </section>
  );
}
