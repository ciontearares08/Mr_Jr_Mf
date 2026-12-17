import { useEffect, useState } from "react";
import { Navigate, type Location } from "react-router-dom";

import { Spinner } from "@/components/ui/spinner";
import { pathAfterLogin } from "@/services/afterLogin";

// Sends a signed-in user to the same page as a fresh login: the stored page,
// else /start when they have no fields, else their newest field. The login
// form, GuestOnly and the landing page all use pathAfterLogin, so the rule is
// the same everywhere.
export default function RedirectAfterLogin({
  from,
}: {
  from: Location | undefined;
}) {
  const [path, setPath] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    pathAfterLogin(from)
      // The fields did not load: the field list shows the error and a retry
      .catch(() => "/fields")
      .then((next) => {
        if (!cancelled) setPath(next);
      });
    return () => {
      cancelled = true;
    };
  }, [from]);

  if (path === null) {
    return (
      <div className="flex min-h-50 items-center justify-center">
        <Spinner className="size-8 text-primary" />
      </div>
    );
  }
  return <Navigate to={path} replace />;
}
