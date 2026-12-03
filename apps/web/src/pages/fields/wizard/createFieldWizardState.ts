import type { Polygon as GeoJSONPolygon } from "geojson";
import type { components } from "@/shared/api-types";
import { isBoundaryValid } from "../validations/boundaryValidation";
import { isInsideDenmark } from "../validations/denmarkAreaValidation";

export type WizardStep = 1 | 2 | 3 | 4;

type SowingWindow = components["schemas"]["SowingWindow"];

/* The outline of the field, as one value, so only real combinations exist.
  It is worked out once per change in SET_GEOMETRY, so a render does not run
  kinks() and booleanWithin() again.

    none --draw or type--> invalid  (edges cross, or too few corners)
                           inside   (valid, inside Denmark)
                           outside  (valid, outside Denmark) --Next--> rejected

  A new outline always starts again from the top, so "rejected" is cleared. */
export type Boundary =
  | { kind: "none" }
  | { kind: "invalid"; geometry: GeoJSONPolygon }
  | { kind: "inside"; geometry: GeoJSONPolygon }
  // rejected: Next was pressed, so the step shows the outside-Denmark error
  | { kind: "outside"; geometry: GeoJSONPolygon; rejected: boolean };

export interface CreateFieldWizardState {
  step: WizardStep;
  name: string;
  boundary: Boundary;
  /* true while the typed corners are half filled in. The wizard then still
    holds the last complete outline, which is not what the user sees, so Next
    is off until the rows are complete again or the tab is closed. */
  boundaryDraftIncomplete: boolean;
  sowingDate: string | null;
  sowingWindow: SowingWindow | null;
}

export type CreateFieldWizardAction =
  | { type: "SET_NAME"; name: string }
  | { type: "SET_GEOMETRY"; geometry: GeoJSONPolygon | null }
  | { type: "SET_BOUNDARY_DRAFT"; complete: boolean }
  | {
      type: "SET_SOWING";
      sowingDate: string | null;
      sowingWindow: SowingWindow | null;
    }
  | { type: "NEXT_STEP" }
  | { type: "PREV_STEP" }
  | { type: "GO_TO_STEP"; step: WizardStep };

export const initialWizardState: CreateFieldWizardState = {
  step: 1,
  name: "",
  boundary: { kind: "none" },
  boundaryDraftIncomplete: false,
  sowingDate: null,
  sowingWindow: null,
};

export function boundaryOf(geometry: GeoJSONPolygon | null): Boundary {
  if (geometry === null) {
    return { kind: "none" };
  }
  // booleanWithin() needs a proper polygon, so check the outline first
  if (!isBoundaryValid(geometry)) {
    return { kind: "invalid", geometry };
  }
  return isInsideDenmark(geometry)
    ? { kind: "inside", geometry }
    : { kind: "outside", geometry, rejected: false };
}

export function geometryOf(boundary: Boundary): GeoJSONPolygon | null {
  return boundary.kind === "none" ? null : boundary.geometry;
}

// function to check if the name has valid characters and is of length <=50
export function isNameStepValid(name: string): boolean {
  const trimmed = name.trim();
  return trimmed.length >= 1 && trimmed.length <= 50;
}

/* Whether Next is enabled on a step. On step 2, a field outside Denmark keeps
  Next enabled until it is pressed, so pressing it can show why it is refused. */
export function canAdvanceFromStep(
  state: CreateFieldWizardState,
  step: WizardStep = state.step,
): boolean {
  if (step === 1) {
    return isNameStepValid(state.name);
  }
  if (step === 2) {
    const { boundary } = state;
    return (
      !state.boundaryDraftIncomplete &&
      (boundary.kind === "inside" ||
        (boundary.kind === "outside" && !boundary.rejected))
    );
  }
  return false;
}

/* Whether a step is done. The step bar shows this and canReachStep uses it,
  so a tick in the bar and being allowed to jump past a step always agree. */
export function isStepComplete(
  state: CreateFieldWizardState,
  step: WizardStep,
): boolean {
  if (step === 2) {
    return state.boundary.kind === "inside" && !state.boundaryDraftIncomplete;
  }
  return canAdvanceFromStep(state, step);
}

// return true when every step before the "target" is complete, allows the user to jump to it.
export function canReachStep(
  state: CreateFieldWizardState,
  target: WizardStep = state.step,
): boolean {
  for (let step = 1; step < target; step++) {
    if (!isStepComplete(state, step as WizardStep)) {
      return false;
    }
  }
  return true;
}

// function that helps create the field
export function createFieldWizardReducer(
  state: CreateFieldWizardState,
  action: CreateFieldWizardAction,
): CreateFieldWizardState {
  switch (action.type) {
    case "SET_NAME":
      return {
        ...state,
        name: action.name,
      };
    case "SET_GEOMETRY":
      return {
        ...state,
        boundary: boundaryOf(action.geometry),
      };
    case "SET_BOUNDARY_DRAFT": {
      const incomplete = !action.complete;
      // The same state object when nothing changed, so React skips the render
      if (state.boundaryDraftIncomplete === incomplete) {
        return state;
      }
      return { ...state, boundaryDraftIncomplete: incomplete };
    }
    case "SET_SOWING":
      return {
        ...state,
        sowingDate: action.sowingDate,
        sowingWindow: action.sowingWindow,
      };
    case "NEXT_STEP": {
      if (state.step >= 4 || !canAdvanceFromStep(state, state.step)) {
        return state;
      }
      // Leaving step 2 with a field outside Denmark: stay and show the error
      if (state.step === 2 && state.boundary.kind === "outside") {
        return { ...state, boundary: { ...state.boundary, rejected: true } };
      }
      return {
        ...state,
        step: (state.step + 1) as WizardStep,
      };
    }
    case "PREV_STEP": {
      if (state.step <= 1) {
        return state;
      }
      return {
        ...state,
        step: (state.step - 1) as WizardStep,
      };
    }
    case "GO_TO_STEP":
      // Only moves. A step that cannot be reached yet does nothing, and its
      // button in the step bar is disabled too.
      return canReachStep(state, action.step)
        ? { ...state, step: action.step }
        : state;
    default:
      return state;
  }
}
