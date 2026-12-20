import { Link } from "react-router-dom";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export default function Privacy() {
  return (
    <section className="mx-auto max-w-3xl space-y-6 px-6 py-12">
      <div className="space-y-2">
        <h1 className="text-3xl font-bold text-primary">Privacy Policy</h1>
        <p className="text-sm text-muted-foreground">
          Last updated: December 2026
        </p>
        <p className="text-sm text-muted-foreground">
          This notice explains how the Smart Agriculture Monitoring System
          (SAMS) collects, uses, and protects your personal data under the EU
          General Data Protection Regulation (GDPR) and the Danish Data
          Protection Act.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>1. Data Controller</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p>
            <strong>Aalborg University Project Group 4</strong>
          </p>
          <p>
            Contact email for privacy questions or data requests:{" "}
            <a
              href="mailto:samswheatapp@gmail.com"
              className="text-primary underline-offset-4 hover:underline"
            >
              samswheatapp@gmail.com
            </a>
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>2. Personal Data We Collect</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <ul className="list-disc space-y-1.5 pl-5">
            <li>
              <strong>Account information:</strong> your email address, a
              cryptographic hash of your password (if you sign up with email and
              password), your Google account identifier (if you sign in with
              Google), and account timestamps.
            </li>
            <li>
              <strong>Session data:</strong> hashed refresh tokens and session
              timestamps to keep you signed in securely.
            </li>
            <li>
              <strong>Field and agronomic data:</strong> field names, geographic
              field boundary polygons, area, sowing dates/windows, and derived
              crop simulation and satellite index results.
            </li>
            <li>
              <strong>Field sharing invitations:</strong> email addresses added
              by a field owner to invite collaborators to a field.
            </li>
            <li>
              <strong>Technical logs:</strong> IP addresses and basic HTTP
              request metadata handled transiently for rate limiting and server
              security logs.
            </li>
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>3. Why We Process Your Data &amp; Legal Bases</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <ul className="list-disc space-y-1.5 pl-5">
            <li>
              <strong>Providing the service (GDPR Art. 6(1)(b) — Contract):</strong>{" "}
              creating and authenticating your account, confirming your email
              address, storing your fields, running crop simulations, fetching
              satellite vegetation indices, and enabling field sharing you
              initiate.
            </li>
            <li>
              <strong>
                Security and abuse prevention (GDPR Art. 6(1)(f) — Legitimate
                interest):
              </strong>{" "}
              rate limiting login/signup/join attempts and maintaining server
              access logs to protect accounts and infrastructure.
            </li>
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>4. Third-Party Services &amp; Data Transfers</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p>
            Primary application data is hosted in the EU (Google Cloud Platform,{" "}
            <code>europe-north1</code>, Finland). We use the following external
            services:
          </p>
          <ul className="list-disc space-y-1.5 pl-5">
            <li>
              <strong>Google Cloud Platform (EU — Finland):</strong> hosts the
              application, PostgreSQL database, automated backups, and server
              logs.
            </li>
            <li>
              <strong>Brevo (Sendinblue):</strong> sends transactional email
              confirmation links to your email address.
            </li>
            <li>
              <strong>Google OAuth (optional):</strong> if you choose &ldquo;Sign
              in with Google&rdquo;, Google authenticates you and shares your
              verified email address and account ID (<code>openid email</code>{" "}
              scope only).
            </li>
            <li>
              <strong>Copernicus Data Space Ecosystem (EU / ESA):</strong>{" "}
              receives field boundary polygons (without your name or email) to
              compute Sentinel-2 vegetation indices.
            </li>
            <li>
              <strong>OpenStreetMap Foundation:</strong> when you view a map,
              your browser loads map tiles directly from{" "}
              <code>tile.openstreetmap.org</code>, which receives your IP
              address, browser user-agent, and the map region you view.
            </li>
            <li>
              <strong>Esri:</strong> when you choose the satellite background
              on the NDVI map, your browser loads aerial images directly from{" "}
              <code>server.arcgisonline.com</code>, which receives your IP
              address, browser user-agent, and the map region you view.
            </li>
            <li>
              <strong>Danish Meteorological Institute (DMI):</strong> receives
              only coarse 10 km weather grid cell and station identifiers (no
              personal data).
            </li>
          </ul>
          <p className="text-muted-foreground">
            Where any transfer outside the EEA occurs (such as Google OAuth,
            OpenStreetMap tile requests to the UK or Esri image requests to the
            US), it relies on European Commission adequacy decisions or Standard
            Contractual Clauses.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>5. Sharing With Other Users</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p>
            When you share a field or join a shared field, all members of that
            field (owners and viewers) can see each other&apos;s email addresses
            and join dates on the field settings page. Field owners should only
            add email addresses of people who expect to be invited.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>6. Cookies &amp; Browser Storage</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p>
            We do <strong>not</strong> use analytics, advertising, or
            third-party tracking cookies. We only use strictly necessary cookies
            and local UI preferences:
          </p>
          <ul className="list-disc space-y-1.5 pl-5">
            <li>
              <code>refresh_token</code> (HttpOnly, Secure cookie, 30 days):
              strictly necessary to keep you logged in across page reloads.
            </li>
            <li>
              <code>google_login</code> (Secure session cookie, 10 minutes):
              strictly necessary during Google sign-in to prevent CSRF attacks.
            </li>
            <li>
              <code>theme</code> and <code>fieldSidebarCollapsed</code> (browser{" "}
              <code>localStorage</code>): remember your chosen light/dark mode
              and sidebar layout.
            </li>
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>7. How Long We Keep Your Data</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <ul className="list-disc space-y-1.5 pl-5">
            <li>
              <strong>Active accounts and fields:</strong> kept until you delete
              your field or your account.
            </li>
            <li>
              <strong>Unverified accounts (with no fields):</strong>{" "}
              automatically deleted after 30 days.
            </li>
            <li>
              <strong>Unused field invitations &amp; revoked join codes:</strong>{" "}
              automatically deleted after 30 days.
            </li>
            <li>
              <strong>Expired login sessions:</strong> automatically purged.
            </li>
            <li>
              <strong>Backups &amp; server logs:</strong> automated database
              backups rotate out after 7 days; Cloud Run access logs are
              retained for 30 days.
            </li>
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>8. Your Rights Under GDPR</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          <p>You have the right to:</p>
          <ul className="list-disc space-y-1.5 pl-5">
            <li>
              <strong>Access &amp; Data Portability (Art. 15 &amp; 20):</strong>{" "}
              download a machine-readable JSON copy of your personal data at any
              time from your{" "}
              <Link
                to="/account"
                className="text-primary underline-offset-4 hover:underline"
              >
                Account page
              </Link>
              .
            </li>
            <li>
              <strong>Rectification (Art. 16):</strong> update your email
              address and field details directly in the app, or contact us.
            </li>
            <li>
              <strong>Erasure (Art. 17):</strong> permanently delete your
              account (and any fields where you are the sole owner) at any time
              from your{" "}
              <Link
                to="/account"
                className="text-primary underline-offset-4 hover:underline"
              >
                Account page
              </Link>
              .
            </li>
            <li>
              <strong>Restriction &amp; Objection (Art. 18 &amp; 21):</strong>{" "}
              contact{" "}
              <a
                href="mailto:samswheatapp@gmail.com"
                className="text-primary underline-offset-4 hover:underline"
              >
                samswheatapp@gmail.com
              </a>{" "}
              to request restriction or object to processing.
            </li>
            <li>
              <strong>Lodge a complaint (Art. 77):</strong> you may file a
              complaint with the Danish Data Protection Agency (Datatilsynet) at{" "}
              <code>datatilsynet.dk</code> or your local EU supervisory
              authority.
            </li>
          </ul>
        </CardContent>
      </Card>
    </section>
  );
}
