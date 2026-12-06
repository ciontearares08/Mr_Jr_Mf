import { useEffect, useState } from "react";

import {
  apiFetch,
  getAuthState,
  onAuthChange,
  restoreSession,
} from "@/services/auth";
import type { components } from "@/shared/api-types";

type UserRead = components["schemas"]["UserRead"];

export type CurrentUser =
  | { status: "checking" }
  | { status: "signed_out" }
  // email is null until GET /auth/me answers
  | { status: "signed_in"; email: string | null };

/**
 * Who is logged in, for the navbar.
 *
 * After a reload the tab starts signed out, so this trades the refresh cookie
 * for a token once (services/auth.ts runs one refresh at a time, so RequireAuth
 * doing the same on a /fields page does not send the cookie twice). Then it
 * loads the email from GET /auth/me and follows later logins and logouts.
 */
export function useCurrentUser(): CurrentUser {
  const [signedIn, setSignedIn] = useState(
    getAuthState().status === "signed_in",
  );
  const [checking, setChecking] = useState(!signedIn);
  const [email, setEmail] = useState<string | null>(null);

  useEffect(
    () =>
      onAuthChange((state) => {
        setSignedIn(state.status === "signed_in");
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
    restoreSession().then((ok) => {
      if (!cancelled) {
        setSignedIn(ok);
        setChecking(false);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [checking]);

  useEffect(() => {
    if (!signedIn) return;
    let cancelled = false;
    apiFetch("/auth/me")
      .then((response) => (response.ok ? response.json() : null))
      .then((user: UserRead | null) => {
        if (!cancelled && user) setEmail(user.email);
      })
      .catch(() => {
        // The navbar then shows "Account" instead of the email
      });
    return () => {
      cancelled = true;
    };
  }, [signedIn]);

  if (checking) return { status: "checking" };
  if (!signedIn) return { status: "signed_out" };
  return { status: "signed_in", email };
}
