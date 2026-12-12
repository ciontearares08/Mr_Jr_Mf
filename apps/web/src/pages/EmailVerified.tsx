import { CircleCheckIcon, CircleAlertIcon } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";

import { buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { useCurrentUser } from "@/hooks/useCurrentUser";

type Result = "ok" | "expired" | "invalid";

const TEXT: Record<Result, { title: string; description: string }> = {
  ok: {
    title: "The email address is confirmed",
    description: "You can now join fields that other people share with you.",
  },
  expired: {
    title: "This link has expired",
    description:
      "A confirmation link works for 24 hours. Send a new link with the button in the note at the top of this page. If you see no note, log in first.",
  },
  invalid: {
    title: "This link does not work",
    description:
      "The link is broken, or the email address changed after we sent it. Send a new link with the button in the note at the top of this page. If you see no note, log in first.",
  },
};

function resultOf(value: string | null): Result {
  return value === "ok" || value === "expired" ? value : "invalid";
}

/**
 * Where the link in the confirmation email ends (S9-04). The API confirms the
 * address and sends the browser here with ?result=ok, expired or invalid
 * (GET /auth/verify-email in apps/api/src/api/routers/auth.py).
 *
 * Not /login, because GuestOnly sends a signed-in user away from that page,
 * and most users open the link while they are signed in.
 */
export default function EmailVerified() {
  const [searchParams] = useSearchParams();
  const result = resultOf(searchParams.get("result"));
  const user = useCurrentUser();
  const { title, description } = TEXT[result];
  const Icon = result === "ok" ? CircleCheckIcon : CircleAlertIcon;

  return (
    <div className="flex min-h-80 items-center justify-center">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          <Icon
            className={
              result === "ok"
                ? "mx-auto size-10 text-primary"
                : "mx-auto size-10 text-destructive"
            }
          />
          <CardTitle className="text-xl">{title}</CardTitle>
          <CardDescription>{description}</CardDescription>
        </CardHeader>
        <CardContent className="flex justify-center">
          {/* Nothing while a reload checks the refresh cookie */}
          {user.status === "signed_in" && (
            <Link to="/start" className={buttonVariants()}>
              Go to the start page
            </Link>
          )}
          {user.status === "signed_out" && (
            <Link to="/login" className={buttonVariants()}>
              Log in
            </Link>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
