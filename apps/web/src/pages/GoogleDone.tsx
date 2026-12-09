import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { Spinner } from "@/components/ui/spinner";
import { pathAfterLogin } from "@/services/afterLogin";
import { restoreSession } from "@/services/auth";

/**
 * Where the API sends the browser after a Google sign-in worked
 * (/login/google). The API has set the refresh cookie, so this trades it for
 * an access token, like after a reload, and then goes where a password login
 * goes: the newest field, or /start when there is none.
 *
 * No token comes in the URL: the cookie is the only thing that signs the tab
 * in, and JavaScript cannot read it.
 */
export default function GoogleDone() {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!(await restoreSession())) {
        // No valid cookie: someone opened this page without signing in
        if (!cancelled) navigate("/login?error=google", { replace: true });
        return;
      }
      try {
        const path = await pathAfterLogin(undefined);
        if (!cancelled) navigate(path, { replace: true });
      } catch {
        if (!cancelled) {
          setError(
            "You are logged in, but your fields could not be loaded. Try again.",
          );
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [navigate]);

  if (error) {
    return (
      <div className="flex min-h-50 flex-col items-center justify-center gap-2">
        <p className="text-sm text-destructive" role="alert">
          {error}
        </p>
        <Link
          to="/start"
          className="text-sm underline-offset-4 hover:underline"
        >
          Go to the start page
        </Link>
      </div>
    );
  }
  return (
    <div className="flex min-h-50 items-center justify-center">
      <Spinner className="size-8 text-primary" />
    </div>
  );
}
