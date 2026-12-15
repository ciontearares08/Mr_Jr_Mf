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
  const ready = result.status === "ready" ? result : null;

  /* Each child keeps its place in every state, so the satellite card stays
    mounted, and does not load again, when the overview turns ready. */
  return (
    <section className="space-y-6">
      {ready ? (
        <div>
          <h1 className="text-3xl font-bold text-primary">Field Overview</h1>

          {ready.data.overview.summary?.text && (
            <p className="mt-2 text-base text-muted-foreground">
              {ready.data.overview.summary.text}
            </p>
          )}

          <p className="mt-2 text-sm text-muted-foreground">
            As of {formatDate(ready.data.overview.as_of)}
          </p>
        </div>
      ) : (
        <h1 className="text-3xl font-bold text-primary">Field Overview</h1>
      )}

      {ready ? (
        <>
          <ReloadErrorNote message={ready.reloadError} />

          <PendingJobNote job={ready.data.overview.pending_job} />

          <AlertList alerts={ready.data.overview.alerts.items} />

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <CurrentStageCard
              current={ready.data.overview.stage.current}
              currentSince={ready.data.overview.stage.current_since}
            />

            <UpcomingStagesCard upcoming={ready.data.overview.stage.upcoming} />

            <YieldCard metric={ready.data.overview.metrics.predicted_yield} />

            <RatingsCard metrics={ready.data.overview.metrics} />
          </div>
        </>
      ) : (
        <ResultsPlaceholder result={result} what="field overview" />
      )}

      {/* Satellite data does not need a finished run, so the card also shows
        while the field has no results yet (409). It loads on its own, the
        first download can take a few seconds. */}
      {result.status !== "error" && <SatelliteCard fieldId={id} />}

      {ready && <SeasonCharts details={ready.data.details} />}
    </section>
  );
}
