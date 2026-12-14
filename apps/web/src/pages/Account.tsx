import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { Button, buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  changePassword,
  getAccount,
  getAccountFields,
  type Account as AccountData,
  type AccountField,
} from "@/services/account";
import { AuthError, logoutEverywhere } from "@/services/auth";

// Same limits as Password in apps/api/src/api/schemas/user.py
const PASSWORD_MIN = 12;
const PASSWORD_MAX = 256;

type Loaded =
  | { status: "loading" }
  | { status: "error"; message: string }
  | { status: "ready"; account: AccountData; fields: AccountField[] };

function memberSince(createdAt: string): string {
  return new Date(createdAt).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

/**
 * The account page (/account), only for logged-in users (RequireAuth in
 * App.tsx). Shows the account and its fields, and lets the user change their
 * password and log out on every device.
 */
export default function Account() {
  const [loaded, setLoaded] = useState<Loaded>({ status: "loading" });
  // Changing it loads the page again (the Try again button)
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    Promise.all([getAccount(), getAccountFields()])
      .then(([account, fields]) => {
        if (!cancelled) setLoaded({ status: "ready", account, fields });
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setLoaded({
            status: "error",
            message:
              err instanceof AuthError
                ? err.message
                : "Could not reach the server. Try again.",
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  function retry() {
    setLoaded({ status: "loading" });
    setAttempt((n) => n + 1);
  }

  return (
    <section className="mx-auto max-w-3xl px-6 py-12">
      <h1 className="mb-8 text-3xl font-bold text-primary">Account</h1>

      {loaded.status === "loading" && (
        <div className="flex min-h-50 items-center justify-center">
          <Spinner className="size-8 text-primary" />
        </div>
      )}

      {loaded.status === "error" && (
        <div className="flex flex-col items-center gap-3 py-12">
          <p className="text-sm text-destructive" role="alert">
            {loaded.message}
          </p>
          <Button onClick={retry}>Try again</Button>
        </div>
      )}

      {loaded.status === "ready" && (
        <div className="flex flex-col gap-6">
          <AccountDetails account={loaded.account} />
          <AccountFields
            fields={loaded.fields}
            canCreate={loaded.account.email_verified}
          />
          <PasswordCard hasPassword={loaded.account.has_password} />
          <LogoutEverywhereCard />
        </div>
      )}
    </section>
  );
}

function AccountDetails({ account }: { account: AccountData }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Your account</CardTitle>
      </CardHeader>
      <CardContent>
        <dl className="grid grid-cols-[max-content_1fr] gap-x-8 gap-y-3 text-sm">
          <dt className="text-muted-foreground">Email</dt>
          <dd className="break-all">{account.email}</dd>
          <dt className="text-muted-foreground">Email confirmed</dt>
          <dd>
            {account.email_verified
              ? "Yes"
              : "No. Open the link in the email we sent you."}
          </dd>
          {/* A password user can also link Google (S9-04), and the API does
              not say which accounts are linked, so only the password is shown */}
          <dt className="text-muted-foreground">Password</dt>
          <dd>
            {account.has_password ? "Set" : "None, you sign in with Google"}
          </dd>
          <dt className="text-muted-foreground">Member since</dt>
          <dd>{memberSince(account.created_at)}</dd>
        </dl>
      </CardContent>
    </Card>
  );
}

function AccountFields({
  fields,
  canCreate,
}: {
  fields: AccountField[];
  // Only a confirmed user can create a field (S9-04), the API answers 403
  canCreate: boolean;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Your fields</CardTitle>
        <CardDescription>
          The fields you own or can view, newest first.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {fields.length === 0 ? (
          <div className="flex flex-col items-start gap-3">
            <p className="text-sm text-muted-foreground">
              You have no fields yet.
            </p>
            {canCreate ? (
              <Link to="/fields/new" className={buttonVariants()}>
                Create a field
              </Link>
            ) : (
              <p className="text-sm text-muted-foreground">
                Confirm your email address to create a field.
              </p>
            )}
          </div>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Field</TableHead>
                <TableHead className="text-right">Area</TableHead>
                <TableHead>Your role</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {fields.map((field) => (
                <TableRow key={field.id}>
                  <TableCell>
                    <Link
                      to={`/fields/${field.id}`}
                      className="font-medium text-primary underline-offset-4 hover:underline"
                    >
                      {field.name}
                    </Link>
                  </TableCell>
                  <TableCell className="text-right">
                    {field.area_ha.toFixed(2)} ha
                  </TableCell>
                  <TableCell>
                    {field.role === "owner" ? "Owner" : "Viewer"}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function PasswordCard({ hasPassword }: { hasPassword: boolean }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Password</CardTitle>
        {hasPassword ? (
          <CardDescription>
            Changing it logs you out on your other devices.
          </CardDescription>
        ) : (
          <CardDescription>
            You sign in with Google, so your account has no password.
          </CardDescription>
        )}
      </CardHeader>
      {hasPassword && (
        <CardContent>
          <ChangePasswordForm />
        </CardContent>
      )}
    </Card>
  );
}

function ChangePasswordForm() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [saving, setSaving] = useState(false);
  // Browsers fill a saved password into a password field when the page
  // loads, and ignore autoComplete="off" for it. They do not fill a read-only
  // field, so the current password stays read-only until the user clicks or
  // tabs into it. Pointer down comes before focus, so phones still open the
  // keyboard on the first tap.
  const [unlocked, setUnlocked] = useState(false);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    setDone(false);
    // The browser skips the required check while the field is read-only
    if (!current) {
      setError("Enter your current password.");
      return;
    }
    if (next !== confirm) {
      setError("The new passwords do not match.");
      return;
    }
    setSaving(true);
    try {
      await changePassword({ current_password: current, new_password: next });
      setCurrent("");
      setNext("");
      setConfirm("");
      setDone(true);
    } catch (err) {
      setError(
        err instanceof AuthError
          ? err.message
          : "Could not reach the server. Try again.",
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={handleSubmit}>
      <FieldGroup>
        {error && (
          <p className="text-sm text-destructive" role="alert">
            {error}
          </p>
        )}
        {done && (
          <p className="text-sm text-primary" role="status">
            Your password is changed. Your other devices are logged out.
          </p>
        )}
        <Field>
          <FieldLabel htmlFor="current-password">Current password</FieldLabel>
          <Input
            id="current-password"
            type="password"
            autoComplete="current-password"
            readOnly={!unlocked}
            onPointerDown={() => setUnlocked(true)}
            onFocus={() => setUnlocked(true)}
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
            required
          />
        </Field>
        <Field>
          <FieldLabel htmlFor="new-password">New password</FieldLabel>
          <Input
            id="new-password"
            type="password"
            autoComplete="new-password"
            minLength={PASSWORD_MIN}
            maxLength={PASSWORD_MAX}
            value={next}
            onChange={(e) => setNext(e.target.value)}
            required
          />
          <FieldDescription>
            Must be at least {PASSWORD_MIN} characters long.
          </FieldDescription>
        </Field>
        <Field>
          <FieldLabel htmlFor="confirm-new-password">
            Confirm new password
          </FieldLabel>
          <Input
            id="confirm-new-password"
            type="password"
            autoComplete="new-password"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            required
          />
        </Field>
        <Field>
          <Button type="submit" disabled={saving} className="sm:w-fit">
            {saving ? "Changing password..." : "Change password"}
          </Button>
        </Field>
      </FieldGroup>
    </form>
  );
}

function LogoutEverywhereCard() {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleClick() {
    setError(null);
    setBusy(true);
    try {
      // On success this tab is signed out too, and RequireAuth sends the user
      // to /login, from where they come back to this page
      await logoutEverywhere();
    } catch (err) {
      setError(
        err instanceof AuthError
          ? `Could not log out everywhere: ${err.message}`
          : "Could not reach the server. Your other devices are still logged in.",
      );
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Devices</CardTitle>
        <CardDescription>
          Log out on every device and browser where you are logged in, this one
          included. Use it after logging in on a shared or lost device.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col items-start gap-3">
        {error && (
          <p className="text-sm text-destructive" role="alert">
            {error}
          </p>
        )}
        <Button variant="destructive" onClick={handleClick} disabled={busy}>
          {busy ? "Logging out..." : "Log out on all devices"}
        </Button>
      </CardContent>
    </Card>
  );
}
