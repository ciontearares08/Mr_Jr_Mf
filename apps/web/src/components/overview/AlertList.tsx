import { AlertCircle } from "lucide-react";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type { Overview } from "@/services/fieldData";

interface AlertListProps {
  alerts: Overview["alerts"]["items"];
}

const severityStyles: Record<
  Overview["alerts"]["items"][number]["severity"],
  string
> = {
  info: "border-blue-300 bg-blue-50 text-blue-800",
  warning: "border-amber-400 bg-amber-50 text-amber-800",
  critical: "border-red-500 bg-red-50 text-red-800",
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
        {alerts.map((alert) => (
          <Card
            key={alert.id}
            className={`w-full border-2 ${severityStyles[alert.severity]}`}
        >
            <CardHeader>
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-2">
                  <AlertCircle className="size-6 shrink-0" />
                  <CardTitle className="text-base">
                    {alert.title}
                  </CardTitle>
                </div>

                <span
                  className={`shrink-0 rounded-full px-3 py-1 text-xs font-semibold capitalize ${
                    severityStyles[alert.severity]
                  }`}
                >
                  {alert.severity}
                </span>
              </div>
            </CardHeader>

            <CardContent className="space-y-3">
              <p className="text-sm text-muted-foreground">
                {alert.reason}
              </p>

              <div className="rounded-lg bg-muted/50 p-3">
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
        ))}
      </div>
    </section>
  );
}