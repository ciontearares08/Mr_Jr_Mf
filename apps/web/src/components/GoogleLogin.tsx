import { useEffect, useState } from "react";
import { cn } from "cn";

import { buttonVariants } from "@/components/ui/button";
import { Field, FieldSeparator } from "@/components/ui/field";
import { authProviders, GOOGLE_LOGIN_URL } from "@/services/auth";

/**
 * "Continue with Google" and the line under it, for the login and sign-up
 * forms. Shows nothing when the API says Google sign-in is off, so there is
 * never a button that cannot work (no GOOGLE_CLIENT_ID on the API). While the
 * API has not answered yet, it keeps the space free but invisible, so the
 * form does not jump down when the button appears.
 *
 * A link, not a button with a fetch: the whole page goes to Google and comes
 * back through the API to /login/google (pages/GoogleDone.tsx).
 */
export function GoogleLogin({
  label,
  separator,
}: {
  label: string;
  separator: string;
}) {
  // null until GET /auth/providers answers
  const [enabled, setEnabled] = useState<boolean | null>(null);

  useEffect(() => {
    let cancelled = false;
    authProviders().then((providers) => {
      if (!cancelled) setEnabled(providers.google);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  if (enabled === false) {
    return null;
  }
  const waiting = enabled === null;
  return (
    <>
      <Field className={cn(waiting && "invisible")} aria-hidden={waiting}>
        <a
          href={waiting ? undefined : GOOGLE_LOGIN_URL}
          tabIndex={waiting ? -1 : undefined}
          className={cn(buttonVariants({ variant: "outline" }), "w-full")}
        >
          <svg
            xmlns="http://www.w3.org/2000/svg"
            viewBox="0 0 24 24"
            aria-hidden="true"
          >
            <path
              d="M12.48 10.92v3.28h7.84c-.24 1.84-.853 3.187-1.787 4.133-1.147 1.147-2.933 2.4-6.053 2.4-4.827 0-8.6-3.893-8.6-8.72s3.773-8.72 8.6-8.72c2.6 0 4.507 1.027 5.907 2.347l2.307-2.307C18.747 1.44 16.133 0 12.48 0 5.867 0 .307 5.387.307 12s5.56 12 12.173 12c3.573 0 6.267-1.173 8.373-3.36 2.16-2.16 2.84-5.213 2.84-7.667 0-.76-.053-1.467-.173-2.053H12.48z"
              fill="currentColor"
            />
          </svg>
          {label}
        </a>
      </Field>
      <FieldSeparator
        className={cn(
          "*:data-[slot=field-separator-content]:bg-card",
          waiting && "invisible",
        )}
        aria-hidden={waiting}
      >
        {separator}
      </FieldSeparator>
    </>
  );
}
