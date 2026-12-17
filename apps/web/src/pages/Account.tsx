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
  changeEmail,
  changePassword,
  deleteAccount,
  exportAccountData,
  getAccount,
  getAccountFields,
  getDeletionPreview,
  type Account as AccountData,
  type AccountField,
  type SoleOwnedField,
} from "@/services/account";
import { returnAfterGoogle } from "@/services/afterLogin";
import { AuthError, GOOGLE_LOGIN_URL, logoutEverywhere } from "@/services/auth";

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
          <EmailCard
            currentEmail={loaded.account.email}
            hasPassword={loaded.account.has_password}
          />
          <PasswordCard hasPassword={loaded.account.has_password} />
          <DataPrivacyCard />
          <LogoutEverywhereCard />
          <DeleteAccountCard hasPassword={loaded.account.has_password} />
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

function EmailCard({
  currentEmail,
  hasPassword,
}: {
  currentEmail: string;
  hasPassword: boolean;
}) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Change email</CardTitle>
        {hasPassword ? (
          <CardDescription>
            We send a confirmation link to the new address. Your account keeps
            its current address until you open the link and confirm.
          </CardDescription>
        ) : (
          <CardDescription>
            You sign in with Google, so your email address is managed by Google.
            To request an update, contact{" "}
            <a
              href="mailto:samswheatapp@gmail.com"
              className="text-primary underline-offset-4 hover:underline"
            >
              samswheatapp@gmail.com
            </a>
            .
          </CardDescription>
        )}
      </CardHeader>
      {hasPassword && (
        <CardContent>
          <ChangeEmailForm currentEmail={currentEmail} />
        </CardContent>
      )}
    </Card>
  );
}

function ChangeEmailForm({ currentEmail }: { currentEmail: string }) {
  const [newEmail, setNewEmail] = useState("");
  const [password, setPassword] = useState("");
  const [unlocked, setUnlocked] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // The address the link went to, shown in the success note
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    setSentTo(null);
    if (!password) {
      setError("Enter your current password.");
      return;
    }
    if (newEmail.trim().toLowerCase() === currentEmail.toLowerCase()) {
      setError("New email must be different from the current email.");
      return;
    }
    setSaving(true);
    try {
      await changeEmail({ email: newEmail, current_password: password });
      setSentTo(newEmail.trim());
      setNewEmail("");
      setPassword("");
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
        {sentTo && (
          <p className="text-sm text-primary" role="status">
            We sent a confirmation link to {sentTo}. Your email address changes
            when you open the link and choose Confirm.
          </p>
        )}
        <Field>
          <FieldLabel htmlFor="new-email">New email address</FieldLabel>
          <Input
            id="new-email"
            type="email"
            autoComplete="email"
            value={newEmail}
            onChange={(e) => setNewEmail(e.target.value)}
            required
          />
        </Field>
        <Field>
          <FieldLabel htmlFor="email-current-password">
            Current password
          </FieldLabel>
          <Input
            id="email-current-password"
            type="password"
            autoComplete="current-password"
            readOnly={!unlocked}
            onPointerDown={() => setUnlocked(true)}
            onFocus={() => setUnlocked(true)}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </Field>
        <Field>
          <Button type="submit" disabled={saving} className="sm:w-fit">
            {saving ? "Updating email..." : "Update email"}
          </Button>
        </Field>
      </FieldGroup>
    </form>
  );
}

function DataPrivacyCard() {
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleDownload() {
    setError(null);
    setDownloading(true);
    try {
      const data = await exportAccountData();
      const blob = new Blob([JSON.stringify(data, null, 2)], {
        type: "application/json",
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "sams-account-data.json";
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(
        err instanceof AuthError
          ? err.message
          : "Could not download your data. Try again.",
      );
    } finally {
      setDownloading(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Your data &amp; privacy</CardTitle>
        <CardDescription>
          Download a portable JSON copy of your account profile, sessions, and
          fields (GDPR right of access and data portability). See our{" "}
          <Link
            to="/privacy"
            className="text-primary underline-offset-4 hover:underline"
          >
            Privacy Policy
          </Link>{" "}
          for full details.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col items-start gap-3">
        {error && (
          <p className="text-sm text-destructive" role="alert">
            {error}
          </p>
        )}
        <Button
          variant="outline"
          onClick={handleDownload}
          disabled={downloading}
        >
          {downloading ? "Preparing download..." : "Download my data (JSON)"}
        </Button>
      </CardContent>
    </Card>
  );
}

function DeleteAccountCard({ hasPassword }: { hasPassword: boolean }) {
  const [open, setOpen] = useState(false);
  const [preview, setPreview] = useState<SoleOwnedField[] | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [password, setPassword] = useState("");
  const [unlocked, setUnlocked] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  async function handleStartDelete() {
    setError(null);
    setPreview(null);
    setOpen(true);
    setLoadingPreview(true);
    try {
      const result = await getDeletionPreview();
      setPreview(result.sole_owned_fields);
    } catch (err) {
      setError(
        err instanceof AuthError
          ? err.message
          : "Could not check which fields will be affected. Try again.",
      );
    } finally {
      setLoadingPreview(false);
    }
  }

  async function handleConfirmDelete(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    if (!confirmed) {
      setError("Confirm that you understand this action is permanent.");
      return;
    }
    if (hasPassword && !password) {
      setError("Enter your current password to delete your account.");
      return;
    }
    setDeleting(true);
    try {
      await deleteAccount({
        confirm: true,
        current_password: hasPassword ? password : null,
      });
    } catch (err) {
      setError(
        err instanceof AuthError
          ? err.message
          : "Could not delete your account. Try again.",
      );
      setDeleting(false);
    }
  }

  return (
    <Card className="border-destructive/50">
      <CardHeader>
        <CardTitle className="text-destructive">Delete account</CardTitle>
        <CardDescription>
          Permanently erase your account, login sessions, Google link, and any
          fields where you are the only owner. Your email will also be removed
          from any field invitation lists. This cannot be undone.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col items-start gap-4">
        {!open ? (
          <Button variant="destructive" onClick={handleStartDelete}>
            Delete my account
          </Button>
        ) : (
          <form onSubmit={handleConfirmDelete} className="w-full space-y-4">
            {loadingPreview ? (
              <p className="text-sm text-muted-foreground">
                Checking your fields...
              </p>
            ) : (
              preview &&
              preview.length > 0 && (
                <div
                  className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm"
                  role="alert"
                >
                  <p className="font-medium text-destructive">
                    Warning: the following{" "}
                    {preview.length === 1 ? "field has" : "fields have"} no
                    other owner and will be permanently deleted along with all
                    simulation and satellite data:
                  </p>
                  <ul className="mt-1.5 list-disc pl-5">
                    {preview.map((field) => (
                      <li key={field.id}>{field.name}</li>
                    ))}
                  </ul>
                  <p className="mt-1.5 text-muted-foreground">
                    To keep a field, invite another owner in its field settings
                    before deleting your account.
                  </p>
                </div>
              )
            )}

            {error && (
              <p className="text-sm text-destructive" role="alert">
                {error}
              </p>
            )}

            {!hasPassword && (
              <div className="space-y-2 text-sm">
                <p className="text-muted-foreground">
                  To delete an account that signs in with Google, you must log
                  in with Google again first. After that, you have 10 minutes to
                  delete the account.
                </p>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => {
                    returnAfterGoogle("/account");
                    window.location.assign(GOOGLE_LOGIN_URL);
                  }}
                >
                  Log in with Google again
                </Button>
              </div>
            )}

            {hasPassword && (
              <Field>
                <FieldLabel htmlFor="delete-account-password">
                  Current password
                </FieldLabel>
                <Input
                  id="delete-account-password"
                  type="password"
                  autoComplete="current-password"
                  readOnly={!unlocked}
                  onPointerDown={() => setUnlocked(true)}
                  onFocus={() => setUnlocked(true)}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </Field>
            )}

            <label className="flex items-start gap-2 text-sm">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)}
                className="mt-0.5"
              />
              <span>
                I understand that deleting my account is permanent and cannot be
                undone.
              </span>
            </label>

            <div className="flex flex-wrap gap-2">
              <Button
                type="submit"
                variant="destructive"
                disabled={deleting || loadingPreview || preview === null}
              >
                {deleting
                  ? "Deleting account..."
                  : "Permanently delete account"}
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  setOpen(false);
                  setPreview(null);
                  setPassword("");
                  setConfirmed(false);
                  setError(null);
                }}
                disabled={deleting}
              >
                Cancel
              </Button>
            </div>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
