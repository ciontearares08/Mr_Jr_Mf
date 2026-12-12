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
 * address is confirmed. A confirmed address is needed to join a field that
 * someone shares with you, because joining checks the address.
 */
export default function VerifyEmailBanner() {
  const user = useCurrentUser();
  const location = useLocation();
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState<ResendResult | null>(null);

  // The /email-verified page shows the result of the link itself
  if (
    user.status !== "signed_in" ||
    user.emailVerified !== false ||
    location.pathname === "/email-verified"
  ) {
    return null;
  }

  async function handleResend() {
    if (user.status !== "signed_in") return;
    setSending(true);
    const outcome = await resendVerificationEmail();
    setResult(outcome);
    setSending(false);
    // Confirmed in another tab: load the user again, which hides the banner
    if (outcome === "already_confirmed") user.reload();
  }

  return (
    <Alert className="mb-6">
      <MailWarningIcon />
      <AlertTitle>Confirm your email address</AlertTitle>
      <AlertDescription>
        <p>
          We sent a link to <strong>{user.email}</strong>. Open it to confirm
          that the address is yours. You need a confirmed address to join a
          field that someone shares with you.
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
          {result && <span role="status">{RESULT_TEXT[result]}</span>}
        </div>
      </AlertDescription>
    </Alert>
  );
}
