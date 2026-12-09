import { useEffect, useReducer, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Card, CardFooter } from "@/components/ui/card";
import { cn } from "cn";
import { useJob } from "@/hooks/useJob";
import {
  ApiError,
  createField,
  getDemoDate,
  queueFieldJob,
} from "@/services/fields";
import { sowingRangeFor } from "../validations/sowingValidation";
import {
  canAdvanceFromStep,
  canReachStep,
  createFieldWizardReducer,
  fieldCreateBody,
  geometryOf,
  initialWizardState,
  isStepComplete,
  type FieldCreation,
  type WizardStep,
} from "./createFieldWizardState";
import BoundaryStep from "./steps/BoundaryStep";
import ConfirmStep from "./steps/ConfirmStep";
import NameStep from "./steps/NameStep";
import SowingStep from "./steps/SowingStep";

function messageOf(err: unknown): string {
  // A fetch that never got an answer throws a TypeError ("Failed to fetch")
  return err instanceof ApiError
    ? err.message
    : "Could not reach the server. Try again.";
}

const STEPS: ReadonlyArray<{ step: WizardStep; label: string }> = [
  { step: 1, label: "Name" },
  { step: 2, label: "Boundary" },
  { step: 3, label: "Sowing" },
  { step: 4, label: "Confirm" },
];

export default function CreateFieldWizard() {
  const [state, dispatch] = useReducer(
    createFieldWizardReducer,
    initialWizardState,
  );

  const navigate = useNavigate();
  const [rangeError, setRangeError] = useState<string | null>(null);
  const [creation, setCreation] = useState<FieldCreation>({ status: "idle" });
  const [retrying, setRetrying] = useState(false);
  const [retryError, setRetryError] = useState<string | null>(null);
  const poll = useJob(creation.status === "created" ? creation.jobId : null);

  // The allowed sowing days come from the demo date, the app's "today"
  useEffect(() => {
    let cancelled = false;
    getDemoDate().then(
      (demoDate) => {
        if (!cancelled) {
          dispatch({
            type: "SET_SOWING_RANGE",
            range: sowingRangeFor(demoDate),
          });
        }
      },
      (err: unknown) => {
        if (!cancelled) {
          setRangeError(
            `The sowing dates could not be loaded: ${messageOf(err)} Reload the page to try again.`,
          );
        }
      },
    );
    return () => {
      cancelled = true;
    };
  }, []);

  // The first prediction is done: open the new field
  const jobDone = poll.job?.status === "done";
  useEffect(() => {
    if (creation.status === "created" && jobDone) {
      navigate(`/fields/${creation.fieldId}`, { replace: true });
    }
  }, [creation, jobDone, navigate]);

  // Once the field is being created or exists, the steps cannot change
  const locked = creation.status === "saving" || creation.status === "created";
  const canGoNext = !locked && canAdvanceFromStep(state, state.step);
  const body = fieldCreateBody(state);

  async function handleCreate() {
    if (body === null || locked) {
      return;
    }
    setCreation({ status: "saving" });
    try {
      const field = await createField(body);
      setCreation({ status: "created", fieldId: field.id, jobId: field.job_id });
    } catch (err) {
      setCreation({
        status: "error",
        // An API error means nothing was saved, so Create can simply be pressed
        // again. Without an answer the field may have been saved anyway, and a
        // second Create would make it twice.
        message:
          err instanceof ApiError
            ? err.message
            : "The server did not answer, so the field may have been created anyway. Check your fields before you try again.",
      });
    }
  }

  // Leaving the Confirm step: an old "could not be created" error no longer
  // fits once the user changes something
  function goTo(
    action: { type: "PREV_STEP" } | { type: "GO_TO_STEP"; step: WizardStep },
  ) {
    if (creation.status === "error") {
      setCreation({ status: "idle" });
    }
    dispatch(action);
  }

  async function handleRetry() {
    if (creation.status !== "created") {
      return;
    }
    setRetrying(true);
    setRetryError(null);
    try {
      const job = await queueFieldJob(creation.fieldId);
      // A new job id makes useJob follow the new job from the start
      setCreation({ ...creation, jobId: job.id });
    } catch (err) {
      setRetryError(messageOf(err));
    } finally {
      setRetrying(false);
    }
  }

  function openField() {
    if (creation.status === "created") {
      navigate(`/fields/${creation.fieldId}`, { replace: true });
    }
  }

  return (
    <section className="mx-auto max-w-4xl">
      <div className="mb-6">
        <h1 className="text-3xl font-bold text-primary">Create New Field</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          Set up a new winter wheat field in four steps.
        </p>
      </div>

      <nav aria-label="Wizard steps" className="mb-6">
        <ol className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {STEPS.map(({ step, label }) => {
            const isCurrent = state.step === step;
            // The same rule the reducer uses to let the user jump to a step
            const isCompleted = !isCurrent && isStepComplete(state, step);
            const isLocked = locked || !canReachStep(state, step);

            return (
              <li key={step}>
                <button
                  type="button"
                  aria-current={isCurrent ? "step" : undefined}
                  disabled={isLocked}
                  onClick={() => goTo({ type: "GO_TO_STEP", step })}
                  className={cn(
                    "flex w-full items-center gap-2.5 rounded-lg border px-3 py-2.5 text-left text-sm transition-colors",
                    isCurrent &&
                      "border-primary bg-primary/10 font-semibold text-primary",
                    isCompleted &&
                      !isCurrent &&
                      "border-border bg-muted/60 font-medium text-foreground hover:bg-muted",
                    !isCurrent &&
                      !isCompleted &&
                      "border-border bg-background text-muted-foreground",
                  )}
                >
                  <span
                    className={cn(
                      "flex size-6 shrink-0 items-center justify-center rounded-full border text-xs font-medium",
                      isCurrent &&
                        "border-primary bg-primary text-primary-foreground",
                      isCompleted &&
                        !isCurrent &&
                        "border-primary/40 bg-primary/15 text-primary",
                      !isCurrent && !isCompleted && "border-border",
                    )}
                  >
                    {step}
                  </span>
                  <span className="truncate">{label}</span>
                </button>
              </li>
            );
          })}
        </ol>
      </nav>

      <Card>
        {state.step === 1 && (
          <NameStep
            name={state.name}
            onChange={(name) => dispatch({ type: "SET_NAME", name })}
          />
        )}

        {state.step === 2 && (
          <BoundaryStep
            boundary={state.boundary}
            onChange={(geometry) =>
              dispatch({ type: "SET_GEOMETRY", geometry })
            }
            onDraftChange={(complete) =>
              dispatch({ type: "SET_BOUNDARY_DRAFT", complete })
            }
          />
        )}

        {state.step === 3 && (
          <SowingStep
            sowing={state.sowing}
            range={state.sowingRange}
            rangeError={rangeError}
            onChange={(sowing) => dispatch({ type: "SET_SOWING", sowing })}
          />
        )}

        {state.step === 4 && (
          <ConfirmStep
            name={state.name}
            geometry={geometryOf(state.boundary)}
            sowing={state.sowing}
            creation={creation}
            poll={poll}
            retrying={retrying}
            retryError={retryError}
            onRetry={() => void handleRetry()}
            onOpenField={openField}
          />
        )}

        <CardFooter className="justify-between gap-3">
          <Button
            type="button"
            variant="outline"
            disabled={state.step === 1 || locked}
            onClick={() => goTo({ type: "PREV_STEP" })}
          >
            Back
          </Button>
          {state.step === 4 ? (
            <Button
              type="button"
              disabled={body === null || locked}
              onClick={() => void handleCreate()}
            >
              {creation.status === "saving" ? "Creating..." : "Create field"}
            </Button>
          ) : (
            <Button
              type="button"
              disabled={!canGoNext}
              onClick={() => dispatch({ type: "NEXT_STEP" })}
            >
              Next
            </Button>
          )}
        </CardFooter>
      </Card>
    </section>
  );
}
