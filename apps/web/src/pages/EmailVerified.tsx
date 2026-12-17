import { useEffect, useState } from "react";
import { CircleAlertIcon, CircleCheckIcon, MailCheckIcon } from "lucide-react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { Button, buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { pathAfterLogin } from "@/services/afterLogin";
import { confirmEmail, type ConfirmResult } from "@/services/auth";

type Result = Exclude<ConfirmResult, "failed">;

const TEXT: Record<Result, { title: string; description: string }> = {
  ok: {
    title: "The email address is confirmed",
    description:
      "You can now create fields and join fields that other people share with you.",
  },
  expired: {
    title: "This link has expired",
    description:
      "A confirmation link works for 24 hours. Send a new link with the button in the note at the top of this page. If you see no note, log in first.",
  },
  invalid: {
    title: "This link does not work",
    description:
      "The link is broken or incomplete. Send a new link with the button in the note at the top of this page. If you see no note, log in first.",
  },
};

function resultOf(value: string | null): Result | null {
  return value === "ok" || value === "expired" || value === "invalid"
    ? value
    : null;
}

function tokenFromLocation(searchParams: URLSearchParams): string | null {
  // Primary: URL fragment (#token=...) so the token is never sent to the
  // server or written into proxy/Cloud Run logs. Fallback to ?token= for any
  // confirmation links sent before this change.
  const hash = window.location.hash.replace(/^#/, "");
  if (hash) {
    const hashToken = new URLSearchParams(hash).get("token");
    if (hashToken) return hashToken;
  }
  return searchParams.get("token");
}

/**
 * Where the link in the confirmation email goes (S9-04), with #token=. The
 * page shows a Confirm button that posts the token to POST /auth/verify-email.
 * Opening the link alone confirms nothing, because mail scanners open links
 * on their own.
 *
 * The token leaves the address bar at once, so it is not in the history and
 * no later page gets it in the Referer header. The result goes into the
 * address as ?result=, which VerifyEmailBanner reads.
 *
 * Not /login, because GuestOnly sends a signed-in user away from that page,
 * and most users open the link while they are signed in.
 */
export default function EmailVerified() {
  const [searchParams, setSearchParams] = useSearchParams();
  // Read once: the effect below removes it from the address
  const [token] = useState(() => tokenFromLocation(searchParams));
  const [confirming, setConfirming] = useState(false);
  const [failed, setFailed] = useState(false);
  const user = useCurrentUser();
  const result = resultOf(searchParams.get("result"));

  useEffect(() => {
    const hasHashToken = window.location.hash.includes("token=");
    if (hasHashToken) {
      window.history.replaceState(
        window.history.state,
        "",
        window.location.pathname + window.location.search,
      );
    }
    if (searchParams.has("token") || (hasHashToken && !token)) {
      setSearchParams(token ? {} : { result: "invalid" }, { replace: true });
    }
  }, [searchParams, setSearchParams, token]);

  async function handleConfirm() {
    if (!token) return;
    setConfirming(true);
    setFailed(false);
    const outcome = await confirmEmail(token);
    setConfirming(false);
    if (outcome === "failed") {
      setFailed(true);
      return;
    }
    setSearchParams({ result: outcome }, { replace: true });
    // Load the user again, so the note at the top goes away
    if (outcome === "ok" && user.status === "signed_in") user.reload();
  }

  if (result === null) {
    return (
      <Shell
        icon={<MailCheckIcon className="mx-auto size-10 text-primary" />}
        title="Confirm your email address"
        description="Choose Confirm to show that this email address is yours."
      >
        <div className="flex flex-col items-center gap-3">
          <Button onClick={handleConfirm} disabled={!token || confirming}>
            {confirming ? "Confirming..." : "Confirm"}
          </Button>
          {failed && (
            <p className="text-sm text-destructive" role="status">
              We could not reach the server. Try again.
            </p>
          )}
        </div>
      </Shell>
    );
  }

  const { title, description } = TEXT[result];
  return (
    <Shell
      icon={
        result === "ok" ? (
          <CircleCheckIcon className="mx-auto size-10 text-primary" />
        ) : (
          <CircleAlertIcon className="mx-auto size-10 text-destructive" />
        )
      }
      title={title}
      description={description}
    >
      {/* Nothing while a reload checks the refresh cookie */}
      {user.status === "signed_in" && <ContinueButton />}
      {user.status === "signed_out" && (
        <Link to="/login" className={buttonVariants()}>
          Log in
        </Link>
      )}
    </Shell>
  );
}

/** To the newest field, or to /start for a user without fields. */
function ContinueButton() {
  const navigate = useNavigate();
  const [loading, setLoading] = useState(false);

  async function handleContinue() {
    setLoading(true);
    try {
      navigate(await pathAfterLogin(undefined));
    } catch {
      // The fields could not be loaded: the home page decides
      navigate("/");
    }
  }

  return (
    <Button onClick={handleContinue} disabled={loading}>
      Continue
    </Button>
  );
}

function Shell({
  icon,
  title,
  description,
  children,
}: {
  icon: React.ReactNode;
  title: string;
  description: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-h-80 items-center justify-center">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          {icon}
          <CardTitle className="text-xl">{title}</CardTitle>
          <CardDescription>{description}</CardDescription>
        </CardHeader>
        <CardContent className="flex justify-center">{children}</CardContent>
      </Card>
    </div>
  );
}
