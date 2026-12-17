import { useEffect, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";

import RedirectAfterLogin from "@/components/RedirectAfterLogin";
import { Spinner } from "@/components/ui/spinner";
import { fromState } from "@/services/afterLogin";
import { getAuthState, restoreSession } from "@/services/auth";

// /login and /signup are for signed-out users. A signed-in user who opens them
// goes where a login would send them (see RedirectAfterLogin). Logging in
// again from here would switch the account without a log out.
//
// This decides once, when the page opens. It does not follow later logins:
// the login and sign-up forms navigate by themselves after a login, and a
// redirect here at the same moment would send the user to the wrong page.
export default function GuestOnly({ children }: { children: ReactNode }) {
  const location = useLocation();
  const [signedIn, setSignedIn] = useState<boolean | null>(() =>
    getAuthState().status === "signed_in" ? true : null,
  );

  useEffect(() => {
    if (signedIn !== null) return;
    let cancelled = false;
    restoreSession().then((ok) => {
      if (!cancelled) setSignedIn(ok);
    });
    return () => {
      cancelled = true;
    };
  }, [signedIn]);

  if (signedIn === null) {
    return (
      <div className="flex min-h-50 items-center justify-center">
        <Spinner className="size-8 text-primary" />
      </div>
    );
  }
  if (signedIn) {
    return <RedirectAfterLogin from={fromState(location.state)} />;
  }
  return <>{children}</>;
}
