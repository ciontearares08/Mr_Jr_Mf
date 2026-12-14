import { useState } from "react";
import { MailWarningIcon } from "lucide-react";
import { useLocation } from "react-router-dom";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { resendVerificationEmail, type ResendResult } from "@/services/auth";

const RESULT_TEXT: Record<ResendResult, string> = {
  sent: "We sent a new link. Look in your inbox and in your spam folder.",
  already_confirmed: "Your email address is already confirmed.",
  too_many: "You asked for too many emails. Try again in an hour.",
  failed: "The email could not be sent. Try again later.",
};

/**
 * Asks a signed-in user to confirm their email address (S9-04), with a button
 * that sends the link again. Shown on every page under the navbar until the
 * address is confirmed. A confirmed address is needed to create a field, and
 * to join one that someone shares with you, because joining checks it.
 */
export default function VerifyEmailBanner() {
  const user = useCurrentUser();
  const location = useLocation();

  // /email-verified asks the user to confirm and shows the result itself.
  // Only after an expired or broken link does that page point to this note.
  const result = new URLSearchParams(location.search).get("result");
  const onConfirmPage =
    location.pathname === "/email-verified" &&
    result !== "expired" &&
    result !== "invalid";
  if (
    user.status !== "signed_in" ||
    user.emailVerified !== false ||
    user.email === null ||
    onConfirmPage
  ) {
    return null;
  }
  // A new key for each address, so the result of a resend never carries over
  // to another account or to a new address in the same tab
  return <Banner key={user.email} email={user.email} reload={user.reload} />;
}

function Banner({ email, reload }: { email: string; reload: () => void }) {
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState<ResendResult | null>(null);

  async function handleResend() {
    setSending(true);
    const outcome = await resendVerificationEmail();
    setResult(outcome);
    setSending(false);
    // Confirmed in another tab: load the user again, which hides the banner
    if (outcome === "already_confirmed") reload();
  }

  return (
    // role="status", not the Alert's "alert": the note shows on every page,
    // and a screen reader would announce an alert again on each one
    <Alert className="mb-6" role="status">
      <MailWarningIcon />
      <AlertTitle>Confirm your email address</AlertTitle>
      <AlertDescription>
        <p>
          We sent a link to <strong>{email}</strong>. Open it to confirm that
          the address is yours. You need a confirmed address to create a field
          or to join one that someone shares with you.
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <Button
            variant="outline"
            size="sm"
            onClick={handleResend}
            disabled={sending || result === "too_many"}
          >
            {sending ? "Sending..." : "Send the link again"}
          </Button>
          {result && <span>{RESULT_TEXT[result]}</span>}
        </div>
      </AlertDescription>
    </Alert>
  );
}
