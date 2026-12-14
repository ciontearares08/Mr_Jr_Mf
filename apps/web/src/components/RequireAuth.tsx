import { useEffect, useState, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";

import { Spinner } from "@/components/ui/spinner";
import { getAuthState, onAuthChange, restoreSession } from "@/services/auth";

// Pages under /fields (S4-45) and /account need a login. The access token lives in memory
// (services/auth.ts), so after a reload the refresh cookie must sign the tab
// in again before we know whether the user is logged in.
export default function RequireAuth({ children }: { children: ReactNode }) {
  const location = useLocation();
  const [signedIn, setSignedIn] = useState(
    getAuthState().status === "signed_in",
  );
  const [checking, setChecking] = useState(!signedIn);

  // Follow logins and logouts, also from other code
  useEffect(
    () => onAuthChange((state) => setSignedIn(state.status === "signed_in")),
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

  if (checking) {
    return (
      <div className="flex min-h-50 items-center justify-center">
        <Spinner className="size-8 text-primary" />
      </div>
    );
  }
  if (!signedIn) {
    // Remember the page, so the login can send the user back to it
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  return <>{children}</>;
}
