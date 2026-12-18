import { useEffect, useState } from "react";

import { getField, type FieldRead } from "@/services/fields";

export type FieldState =
  | { status: "loading" }
  | { status: "ready"; field: FieldRead }
  | { status: "error"; message: string };

type Stored =
  | { fieldId: string; status: "ready"; field: FieldRead }
  | { fieldId: string; status: "error"; message: string };

export function useField(fieldId: string | undefined): FieldState {
  const [stored, setStored] = useState<Stored | null>(null);

  useEffect(() => {
    if (!fieldId) return;
    let active = true;
    getField(fieldId)
      .then((field) => {
        if (active) setStored({ fieldId, status: "ready", field });
      })
      .catch((err: unknown) => {
        if (!active) return;
        const message =
          err instanceof Error ? err.message : "Could not load the field.";
        setStored({ fieldId, status: "error", message });
      });
    return () => {
      active = false;
    };
  }, [fieldId]);

  if (!fieldId || stored === null || stored.fieldId !== fieldId) {
    return { status: "loading" };
  }
  return stored.status === "ready"
    ? { status: "ready", field: stored.field }
    : { status: "error", message: stored.message };
}
