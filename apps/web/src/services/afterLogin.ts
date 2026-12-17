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

// Pages that may ask for a fresh Google login and then want the user back
const RETURN_KEY = "returnAfterGoogle";
const RETURN_PAGES = new Set(["/account"]);

/**
 * Remember a page to come back to after the next Google login, for example
 * /account, where deleting a Google-only account needs a fresh login. Only
 * pages in RETURN_PAGES count, so the stored value cannot send the user to
 * another site.
 */
export function returnAfterGoogle(path: string): void {
  try {
    sessionStorage.setItem(RETURN_KEY, path);
  } catch {
    // No storage: the user lands on the usual page and opens /account again
  }
}

/** The page from returnAfterGoogle, once, if it is allowed. */
export function takeReturnAfterGoogle(): string | null {
  try {
    const path = sessionStorage.getItem(RETURN_KEY);
    sessionStorage.removeItem(RETURN_KEY);
    return path !== null && RETURN_PAGES.has(path) ? path : null;
  } catch {
    return null;
  }
}
