import {
  createContext,
  createElement,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";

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
  | {
      status: "signed_in";
      // All three are null until GET /auth/me answers
      email: string | null;
      emailVerified: boolean | null;
      // Only a presenter can move the demo date (S5-33)
      isPresenter: boolean | null;
      // Load GET /auth/me again, for example after the user confirmed the
      // email address in another tab
      reload: () => void;
    };

function tokenOf(state: AuthState): string | null {
  return state.status === "signed_in" ? state.accessToken : null;
}

/**
 * Who is logged in, for the navbar and the confirm-email banner.
 *
 * After a reload the tab starts signed out, so this trades the refresh cookie
 * for a token once (services/auth.ts runs one refresh at a time, so RequireAuth
 * doing the same on a /fields page does not send the cookie twice). Then it
 * loads the email from GET /auth/me and follows later logins and logouts.
 *
 * The email is loaded again for every new access token, not only when the tab
 * signs in. The account can change without a sign-out in between: a login on
 * another tab replaces the shared refresh cookie, and this tab's next refresh
 * then signs in as that account. A refresh comes about every 15 minutes, so this is one small
 * request per tab in that time.
 */
const RELOAD_EVENT = "current-user-reload";

const CurrentUserContext = createContext<CurrentUser | null>(null);

function useCurrentUserState(): CurrentUser {
  const [token, setToken] = useState(() => tokenOf(getAuthState()));
  const [checking, setChecking] = useState(token === null);
  const [me, setMe] = useState<UserRead | null>(null);
  // Changing it loads GET /auth/me again with the same token
  const [reloads, setReloads] = useState(0);
  // Every component that uses this hook loads the user again, not only the
  // one that asked: after /email-verified confirms the address, the banner's
  // copy must see it too
  const reload = useCallback(
    () => window.dispatchEvent(new Event(RELOAD_EVENT)),
    [],
  );
  useEffect(() => {
    const bump = () => setReloads((n) => n + 1);
    window.addEventListener(RELOAD_EVENT, bump);
    return () => window.removeEventListener(RELOAD_EVENT, bump);
  }, []);

  useEffect(
    () =>
      onAuthChange((state) => {
        setToken(tokenOf(state));
        if (state.status === "signed_out") {
          // So the next account never shows the old email for a moment
          setMe(null);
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
    // Keep the shown user until the answer comes, so a token refresh does
    // not make the navbar flicker
    apiFetch("/auth/me")
      .then((response) => (response.ok ? response.json() : null))
      .then((user: UserRead | null) => {
        if (!cancelled && user) setMe(user);
      })
      .catch(() => {
        // The navbar then shows "Account", or the last email it had
      });
    return () => {
      cancelled = true;
    };
  }, [token, reloads]);

  // While the address is not confirmed, look again when the user comes back
  // to this tab: they may have opened the link in the email in another tab
  const unconfirmed = me !== null && !me.email_verified;
  useEffect(() => {
    if (!unconfirmed) return;
    window.addEventListener("focus", reload);
    return () => window.removeEventListener("focus", reload);
  }, [unconfirmed, reload]);

  if (checking) return { status: "checking" };
  if (token === null) return { status: "signed_out" };
  return {
    status: "signed_in",
    email: me?.email ?? null,
    emailVerified: me?.email_verified ?? null,
    isPresenter: me?.is_presenter ?? null,
    reload,
  };
}

export function CurrentUserProvider({ children }: { children: ReactNode }) {
  const value = useCurrentUserState();
  return createElement(CurrentUserContext.Provider, { value }, children);
}

export function useCurrentUser(): CurrentUser {
  const ctx = useContext(CurrentUserContext);
  if (ctx === null) {
    throw new Error("useCurrentUser must be used within CurrentUserProvider");
  }
  return ctx;
}
