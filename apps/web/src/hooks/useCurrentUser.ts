import { useEffect, useState } from "react";

import {
  apiFetch,
  getAuthState,
  onAuthChange,
  restoreSession,
  type AuthState,
} from "@/services/auth";
import type { components } from "@/shared/api-types";

type UserRead = components["schemas"]["UserRead"];

export type CurrentUser =
  | { status: "checking" }
  | { status: "signed_out" }
  // email is null until GET /auth/me answers
  | { status: "signed_in"; email: string | null };

function tokenOf(state: AuthState): string | null {
  return state.status === "signed_in" ? state.accessToken : null;
}

/**
 * Who is logged in, for the navbar.
 *
 * After a reload the tab starts signed out, so this trades the refresh cookie
 * for a token once (services/auth.ts runs one refresh at a time, so RequireAuth
 * doing the same on a /fields page does not send the cookie twice). Then it
 * loads the email from GET /auth/me and follows later logins and logouts.
 *
 * The email is loaded again for every new access token, not only when the tab
 * signs in. The account can change without a sign-out in between: a login on
 * another tab replaces the shared refresh cookie, and this tab's next refresh
 * then signs in as that account. The email can also change (PATCH
 * /auth/email). A refresh comes about every 15 minutes, so this is one small
 * request per tab in that time.
 */
export function useCurrentUser(): CurrentUser {
  const [token, setToken] = useState(() => tokenOf(getAuthState()));
  const [checking, setChecking] = useState(token === null);
  const [email, setEmail] = useState<string | null>(null);

  useEffect(
    () =>
      onAuthChange((state) => {
        setToken(tokenOf(state));
        if (state.status === "signed_out") {
          // So the next account never shows the old email for a moment
          setEmail(null);
        }
      }),
    [],
  );

  useEffect(() => {
    if (!checking) return;
    let cancelled = false;
    restoreSession().then(() => {
      if (!cancelled) {
        // A refresh that worked already set the token through onAuthChange.
        // Read the state again anyway, for a refresh that ended before the
        // listener was added.
        setToken(tokenOf(getAuthState()));
        setChecking(false);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [checking]);

  useEffect(() => {
    if (token === null) return;
    let cancelled = false;
    // Keep the shown email until the answer comes, so a token refresh does
    // not make the navbar flicker
    apiFetch("/auth/me")
      .then((response) => (response.ok ? response.json() : null))
      .then((user: UserRead | null) => {
        if (!cancelled && user) setEmail(user.email);
      })
      .catch(() => {
        // The navbar then shows "Account", or the last email it had
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  if (checking) return { status: "checking" };
  if (token === null) return { status: "signed_out" };
  return { status: "signed_in", email };
}
