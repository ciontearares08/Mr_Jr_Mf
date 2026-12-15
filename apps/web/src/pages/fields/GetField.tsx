import { useParams } from "react-router-dom";
import { useFieldResults } from "@/hooks/useFieldResults";
import { getOverviewPage } from "@/services/fieldData";
import CurrentStageCard from "@/components/overview/CurrentStageCard";
import UpcomingStagesCard from "@/components/overview/UpcomingStagesCard";
import YieldCard from "@/components/overview/YieldCard";
import RatingsCard from "@/components/overview/RatingsCard";
import AlertList from "@/components/overview/AlertList";
import SeasonCharts from "@/components/overview/SeasonCharts";
import SatelliteCard from "@/components/overview/SatelliteCard";
import {
  PendingJobNote,
  ReloadErrorNote,
  ResultsPlaceholder,
} from "@/components/overview/ResultsStatus";

function formatDate(date: string): string {
  return new Date(`${date}T00:00:00`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

export default function GetField() {
  const { id } = useParams();
  const result = useFieldResults(id, getOverviewPage);

  if (result.status !== "ready") {
    return (
      <section className="space-y-6">
        <h1 className="text-3xl font-bold text-primary">Field Overview</h1>
        <ResultsPlaceholder result={result} what="field overview" />
      </section>
    );
  }
  const { overview, details } = result.data;

  return (
    <section className="space-y-6">
      <div>
        <h1 className="text-3xl font-bold text-primary">Field Overview</h1>

        {overview.summary?.text && (
          <p className="mt-2 text-base text-muted-foreground">
            {overview.summary.text}
          </p>
        )}

        <p className="mt-2 text-sm text-muted-foreground">
          As of {formatDate(overview.as_of)}
        </p>
      </div>

      <ReloadErrorNote message={result.reloadError} />

      <PendingJobNote job={overview.pending_job} />

      <AlertList alerts={overview.alerts.items} />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <CurrentStageCard
          current={overview.stage.current}
          currentSince={overview.stage.current_since}
        />

        <UpcomingStagesCard upcoming={overview.stage.upcoming} />

        <YieldCard metric={overview.metrics.predicted_yield} />

        <RatingsCard metrics={overview.metrics} />

        {/* Loads on its own, the first download can take a few seconds */}
        <div className="lg:col-span-2">
          <SatelliteCard fieldId={id} />
        </div>
      </div>

      <SeasonCharts details={details} />
    </section>
  );
}
