import type { Location } from "react-router-dom";

import type { components } from "@/shared/api-types";
import { apiFetch } from "./auth";

type FieldRead = components["schemas"]["FieldRead"];

/**
 * Where to go after a login or a sign-up.
 *
 * Back to the page the user tried to open, if RequireAuth sent them to /login.
 * Otherwise the empty start page when they have no fields, else their newest
 * field (GET /fields lists the newest first). Throws when the fields cannot be
 * loaded: sending a user who has fields to /start would tell them to create
 * their first one.
 */
export async function pathAfterLogin(
  from: Location | undefined,
): Promise<string> {
  if (from) {
    return `${from.pathname}${from.search}`;
  }
  const response = await apiFetch("/fields");
  if (!response.ok) {
    throw new Error(`GET /fields answered ${response.status}`);
  }
  const fields = (await response.json()) as FieldRead[];
  return fields.length === 0 ? "/start" : `/fields/${fields[0].id}`;
}

/** The page RequireAuth stored in the router state, if there is one. */
export function fromState(state: unknown): Location | undefined {
  return (state as { from?: Location } | null)?.from;
}
