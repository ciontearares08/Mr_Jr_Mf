import { Link } from "react-router-dom";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export default function Terms() {
  return (
    <section className="mx-auto max-w-3xl space-y-6 px-6 py-12">
      <div className="space-y-2">
        <h1 className="text-3xl font-bold text-primary">Terms of Service</h1>
        <p className="text-sm text-muted-foreground">
          Last updated: December 2026
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>1. About This Service</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p>
            The Smart Agriculture Monitoring System (SAMS) is developed and
            operated by <strong>Aalborg University Project Group 4</strong> as
            an academic software project for monitoring winter wheat fields
            using weather data, APSIM crop simulations, and Sentinel-2 satellite
            indices.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>2. Advisory Information Only</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p>
            All growth stage predictions, yield estimates, alerts, and satellite
            metrics are provided for informational and demonstration purposes
            only. They are not guaranteed to be accurate and should not be
            relied on as the sole basis for agricultural, financial, or legal
            decisions.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>3. Your Account &amp; Acceptable Use</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <ul className="list-disc space-y-1.5 pl-5">
            <li>
              You are responsible for keeping your password and login sessions
              secure.
            </li>
            <li>
              When inviting others to a shared field, only enter email addresses
              of people who expect to be invited.
            </li>
            <li>
              Do not attempt to disrupt the service, bypass rate limits, or
              access fields you are not authorized to view.
            </li>
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>4. Privacy &amp; Account Deletion</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p>
            How we handle your personal data is described in our{" "}
            <Link
              to="/privacy"
              className="text-primary underline-offset-4 hover:underline"
            >
              Privacy Policy
            </Link>
            . You may export your data or permanently delete your account at any
            time from your{" "}
            <Link
              to="/account"
              className="text-primary underline-offset-4 hover:underline"
            >
              Account page
            </Link>
            .
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>5. Contact</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p>
            Questions about these terms can be sent to{" "}
            <a
              href="mailto:samswheatapp@gmail.com"
              className="text-primary underline-offset-4 hover:underline"
            >
              samswheatapp@gmail.com
            </a>
            .
          </p>
        </CardContent>
      </Card>
    </section>
  );
}
