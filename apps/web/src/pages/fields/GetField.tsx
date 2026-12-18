import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { buttonVariants } from "@/components/ui/button";
import { useField } from "@/hooks/useField";
import { useFieldResults } from "@/hooks/useFieldResults";
import { useFieldRoute } from "@/hooks/useFieldRoute";
import { useHealthSummary } from "@/hooks/useHealthSummary";
import { useSatellite } from "@/hooks/useSatellite";
import { getOverviewPage } from "@/services/fieldData";
import { DEMO_DATE_CHANGED } from "@/services/fields";
import CurrentStageCard from "@/components/overview/CurrentStageCard";
import UpcomingStagesCard from "@/components/overview/UpcomingStagesCard";
import YieldCard from "@/components/overview/YieldCard";
import RatingsCard from "@/components/overview/RatingsCard";
import AlertList from "@/components/overview/AlertList";
import HealthSummaryCard from "@/components/overview/HealthSummaryCard";
import NdviHeroMap from "@/components/overview/NdviHeroMap";
import SeasonCharts from "@/components/overview/SeasonCharts";
import SatelliteCard from "@/components/overview/SatelliteCard";
import WeatherCard from "@/components/overview/WeatherCard";
import StaleBadge from "@/components/StaleBadge";
import { formatDay, formatMoment } from "@/lib/format";
import {
  PendingJobNote,
  ReloadErrorNote,
  ResultsPlaceholder,
} from "@/components/overview/ResultsStatus";

export default function GetField() {
  const { id } = useParams();
  const validFieldId = useFieldRoute();
  const result = useFieldResults(id, getOverviewPage);
  const fieldState = useField(validFieldId !== null ? id : undefined);
  const satellite = useSatellite(validFieldId !== null ? id : undefined);
  const [selected, setSelected] = useState<{
    fieldId: string | undefined;
    date: string;
  } | null>(null);

  useEffect(() => {
    const reset = () => setSelected(null);
    window.addEventListener(DEMO_DATE_CHANGED, reset);
    return () => window.removeEventListener(DEMO_DATE_CHANGED, reset);
  }, []);

  const selectedDate =
    selected !== null && selected.fieldId === id ? selected.date : null;
  const handleSelectDate = useCallback(
    (date: string) => setSelected({ fieldId: id, date }),
    [id],
  );

  const ready = result.status === "ready" ? result : null;
  const summary = useHealthSummary(id, ready?.data.overview ?? null);
  const showSatellite = validFieldId !== null && result.status !== "error";

  /* Each child keeps its place in every state, so the satellite hero and card
    stay mounted, and do not load again, when the overview turns ready. */
  return (
    <section className="space-y-6">
      {ready ? (
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-3xl font-bold text-primary">Field Overview</h1>

            <p className="mt-2 text-sm text-muted-foreground">
              As of {formatDay(ready.data.overview.as_of, "long")} · Last
              simulated {formatMoment(ready.data.overview.stage.updated_at)}{" "}
              {ready.data.overview.stage.stale && <StaleBadge />}
            </p>
          </div>
          {id && (
            <Link
              to={`/fields/${encodeURIComponent(id)}/actions`}
              className={buttonVariants({ variant: "outline", size: "sm" })}
            >
              Actions
            </Link>
          )}
        </div>
      ) : (
        <h1 className="text-3xl font-bold text-primary">Field Overview</h1>
      )}

      {showSatellite && (
        <NdviHeroMap
          fieldId={id}
          fieldState={fieldState}
          loaded={satellite}
          selectedDate={selectedDate}
          onSelectDate={handleSelectDate}
        />
      )}

      {ready ? (
        <>
          <ReloadErrorNote message={ready.reloadError} />

          <PendingJobNote
            job={ready.data.overview.pending_job}
            fieldId={id}
          />

          {summary && <HealthSummaryCard summary={summary} />}

          <AlertList alerts={ready.data.overview.alerts.items} />

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <CurrentStageCard
              current={ready.data.overview.stage.current}
              currentSince={ready.data.overview.stage.current_since}
            />

            {/* key: on another field the card starts again at the first
              upcoming stage, not at the stage the user paged to before */}
            <UpcomingStagesCard
              key={id}
              upcoming={ready.data.overview.stage.upcoming}
            />

            <YieldCard metric={ready.data.overview.metrics.predicted_yield} />

            <RatingsCard metrics={ready.data.overview.metrics} />
          </div>

          <WeatherCard
            weather={ready.data.overview.weather}
            asOf={ready.data.overview.as_of}
          />
        </>
      ) : (
        <ResultsPlaceholder
          result={result}
          what="field overview"
          fieldId={id}
        />
      )}

      {/* Satellite data does not need a finished run, so the card also shows
        while the field has no results yet (409). Shares the series and
        selectedDate with the NDVI hero map above. */}
      {showSatellite && (
        <SatelliteCard
          loaded={satellite}
          selectedDate={selectedDate}
          overviewSatellite={ready?.data.overview.satellite ?? null}
        />
      )}

      {ready && <SeasonCharts details={ready.data.details} />}
    </section>
  );
}
