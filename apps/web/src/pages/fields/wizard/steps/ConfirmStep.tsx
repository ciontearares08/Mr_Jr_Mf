import type { Polygon as GeoJSONPolygon } from "geojson";
import area from "@turf/area";
import { CircleAlert } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import type { JobPoll } from "@/hooks/useJob";
import {
  describeSowing,
  type SowingInput,
} from "../../validations/sowingValidation";
import type { FieldCreation } from "../createFieldWizardState";

type ConfirmStepProps = {
  name: string;
  geometry: GeoJSONPolygon | null;
  sowing: SowingInput;
  creation: FieldCreation;
  // The field's first job, while creation is "created"
  poll: JobPoll;
  retrying: boolean;
  retryError: string | null;
  onRetry: () => void;
  onOpenField: () => void;
};

export default function ConfirmStep({
  name,
  geometry,
  sowing,
  creation,
  poll,
  retrying,
  retryError,
  onRetry,
  onOpenField,
}: ConfirmStepProps) {
  const areaHa = geometry === null ? null : area(geometry) / 10000;

  return (
    <>
      <CardHeader>
        <CardTitle>Step 4: Confirm</CardTitle>
        <CardDescription>
          Check the field, then create it. The first prediction starts right
          away.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
          <dt className="text-muted-foreground">Name</dt>
          <dd className="font-medium">{name.trim()}</dd>
          <dt className="text-muted-foreground">Area</dt>
          <dd className="font-medium">
            {areaHa === null ? "–" : `${areaHa.toFixed(2)} ha`}
          </dd>
          <dt className="text-muted-foreground">Sowing</dt>
          <dd className="font-medium">{describeSowing(sowing)}</dd>
        </dl>

        {creation.status === "saving" && (
          <Progress text="Creating the field..." />
        )}

        {creation.status === "error" && (
          <Alert variant="destructive">
            <CircleAlert />
            <AlertTitle>The field could not be created</AlertTitle>
            <AlertDescription>{creation.message}</AlertDescription>
          </Alert>
        )}

        {creation.status === "created" && (
          <JobProgress
            poll={poll}
            retrying={retrying}
            retryError={retryError}
            onRetry={onRetry}
            onOpenField={onOpenField}
          />
        )}
      </CardContent>
    </>
  );
}

function Progress({ text }: { text: string }) {
  return (
    <div className="flex items-center gap-3 text-sm" aria-live="polite">
      <Spinner className="size-5 text-primary" />
      <span>{text}</span>
    </div>
  );
}

function JobProgress({
  poll,
  retrying,
  retryError,
  onRetry,
  onOpenField,
}: Pick<
  ConfirmStepProps,
  "poll" | "retrying" | "retryError" | "onRetry" | "onOpenField"
>) {
  const { job, error, stopped } = poll;

  if (job?.status === "failed") {
    return (
      <Alert variant="destructive">
        <CircleAlert />
        <AlertTitle>The field is saved, but its first prediction failed</AlertTitle>
        <AlertDescription className="space-y-3">
          <p>{job.error ?? "The simulation did not finish."}</p>
          {retryError !== null && <p>{retryError}</p>}
          <div className="flex flex-wrap gap-2">
            <Button type="button" disabled={retrying} onClick={onRetry}>
              {retrying ? "Starting again..." : "Try again"}
            </Button>
            <Button type="button" variant="outline" onClick={onOpenField}>
              Open the field anyway
            </Button>
          </div>
        </AlertDescription>
      </Alert>
    );
  }

  if (job?.status === "done") {
    return <Progress text="Done. Opening the field..." />;
  }

  if (stopped) {
    return (
      <Alert variant="destructive">
        <CircleAlert />
        <AlertTitle>The prediction cannot be followed</AlertTitle>
        <AlertDescription className="space-y-3">
          <p>{error}</p>
          <Button type="button" variant="outline" onClick={onOpenField}>
            Open the field
          </Button>
        </AlertDescription>
      </Alert>
    );
  }
  return (
    <div className="space-y-2">
      <Progress
        text={
          job?.status === "running"
            ? "Running the first prediction..."
            : "The field is saved. Waiting for the prediction to start..."
        }
      />
      <p className="text-sm text-muted-foreground">
        The first prediction for a new area downloads years of weather, so it
        can take a few minutes. You can wait here, or open the field and come
        back to it later.
      </p>
      {error !== null && (
        <p className="text-sm text-muted-foreground" role="status">
          {error}
        </p>
      )}
      <Button type="button" variant="outline" onClick={onOpenField}>
        Open the field now
      </Button>
    </div>
  );
}
