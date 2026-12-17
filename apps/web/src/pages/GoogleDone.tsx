import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { pathAfterLogin, takeReturnAfterGoogle } from "@/services/afterLogin";
import { restoreSession } from "@/services/auth";

// Wait before the second try of the refresh cookie
const RETRY_DELAY_MS = 1000;

/**
 * True when the refresh cookie signs this tab in. Tries twice, so one server
 * or network error right after Google does not lose a sign-in that worked.
 */
async function restoreAfterGoogle(): Promise<boolean> {
  if (await restoreSession()) return true;
  await new Promise((resolve) => setTimeout(resolve, RETRY_DELAY_MS));
  return restoreSession();
}

/**
 * Where the API sends the browser after a Google sign-in worked
 * (/login/google). The API has set the refresh cookie, so this trades it for
 * an access token, like after a reload, and then goes where a password login
 * goes: the newest field, or /start when there is none. A page that asked for
 * the login (returnAfterGoogle) comes first.
 *
 * No token comes in the URL: the cookie is the only thing that signs the tab
 * in, and JavaScript cannot read it.
 */
export default function GoogleDone() {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  // Changing it runs the effect again (the Retry button)
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!(await restoreAfterGoogle())) {
        // No valid cookie: someone opened this page without signing in
        if (!cancelled) navigate("/login?error=google", { replace: true });
        return;
      }
      try {
        const path =
          takeReturnAfterGoogle() ?? (await pathAfterLogin(undefined));
        if (!cancelled) navigate(path, { replace: true });
      } catch {
        if (!cancelled) {
          setError("You are logged in, but your fields could not be loaded.");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [navigate, attempt]);

  function retry() {
    setError(null);
    setAttempt((n) => n + 1);
  }

  if (error) {
    return (
      <div className="flex min-h-50 flex-col items-center justify-center gap-3">
        <p className="text-sm text-destructive" role="alert">
          {error}
        </p>
        <Button onClick={retry}>Try again</Button>
        <Link to="/" className="text-sm underline-offset-4 hover:underline">
          Go to the home page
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
