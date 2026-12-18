import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useDemoDateReloads } from "@/hooks/useDemoDateReloads";
import { useFieldRoute } from "@/hooks/useFieldRoute";
import { getAccount } from "@/services/account";
import { ApiError, getDemoDate } from "@/services/fields";
import {
  addAllowedEmail,
  createJoinCode,
  deleteField,
  getAllowedEmails,
  getField,
  getJoinCode,
  getMembers,
  removeAllowedEmail,
  removeMember,
  renameField,
  updateField,
  type AllowedEmail,
  type FieldRead,
  type FieldRole,
  type JoinCode,
  type Member,
} from "@/services/sharing";
import { cn } from "cn";
import {
  formatDate,
  isSameSowing,
  sowingBody,
  sowingError,
  sowingFromField,
  sowingRangeFor,
  type SowingInput,
  type SowingMode,
  type SowingRange,
} from "./validations/sowingValidation";

// Same limit as FieldUpdate.name in apps/api/src/api/schemas/field.py
const NAME_MAX = 50;

const ROLE_LABEL: Record<FieldRole, string> = {
  owner: "Owner",
  viewer: "Viewer",
};

const SOWING_MODES: ReadonlyArray<{
  mode: SowingMode;
  label: string;
  description: string;
}> = [
  {
    mode: "window",
    label: "Sowing window",
    description:
      "You plan to sow between two days. The simulation picks the day from the weather.",
  },
  {
    mode: "date",
    label: "Sowing date",
    description: "You know the day you sow, or sowed, the field.",
  },
];

type Loaded =
  | { status: "loading" }
  | { status: "error"; message: string }
  | {
      status: "ready";
      field: FieldRead;
      myId: string;
      members: Member[];
      // Only for owners, null for a viewer
      joinCode: JoinCode | null;
      allowed: AllowedEmail[] | null;
      sowingRange: SowingRange | null;
    };

function errorMessage(err: unknown): string {
  return err instanceof ApiError
    ? err.message
    : "Could not reach the server. Try again.";
}

async function load(fieldId: number): Promise<Loaded> {
  const [field, account, members] = await Promise.all([
    getField(fieldId),
    getAccount(),
    getMembers(fieldId),
  ]);
  if (field.role !== "owner") {
    return {
      status: "ready",
      field,
      myId: account.id,
      members,
      joinCode: null,
      allowed: null,
      sowingRange: null,
    };
  }
  const [joinCode, allowed, demoDate] = await Promise.all([
    getJoinCode(fieldId),
    getAllowedEmails(fieldId),
    getDemoDate(),
  ]);
  return {
    status: "ready",
    field,
    myId: account.id,
    members,
    joinCode,
    allowed,
    sowingRange: sowingRangeFor(demoDate),
  };
}

// The same text as the API's 404, for an address that is no field id
const NOT_FOUND: Loaded = { status: "error", message: "Field not found" };

/**
 * The settings of a field (/fields/:id/settings, S6-41). Every member sees the
 * members and can leave. An owner also renames or deletes the field, makes
 * the join code and keeps the list of emails that may join.
 */
export default function FieldSettings() {
  // Null for /fields/abc/settings: no field, and no call to the API
  const id = useFieldRoute();
  const fieldId = id === null ? null : Number(id);
  // Changing it loads the page again (the Try again button)
  const [attempt, setAttempt] = useState(0);
  const demoDateReloads = useDemoDateReloads();
  // A result belongs to one field and one attempt. A result for another key
  // is not shown, so moving to another field's settings shows the spinner
  // and never the old field's data.
  const key = `${fieldId}:${attempt}:${demoDateReloads}`;
  const [result, setResult] = useState<{ key: string; loaded: Loaded } | null>(
    null,
  );
  const loaded: Loaded =
    fieldId === null
      ? NOT_FOUND
      : result?.key === key
        ? result.loaded
        : { status: "loading" };
  const isOwner = loaded.status === "ready" && loaded.field.role === "owner";
  // Only the newest list reload may set the lists
  const listsRequest = useRef(0);

  useEffect(() => {
    if (fieldId === null) return;
    let cancelled = false;
    load(fieldId)
      .then((loaded) => {
        if (!cancelled) setResult({ key, loaded });
      })
      .catch((err: unknown) => {
        if (!cancelled)
          setResult({
            key,
            loaded: { status: "error", message: errorMessage(err) },
          });
      });
    return () => {
      cancelled = true;
    };
  }, [fieldId, key]);

  /* Load the members and the "Who can join" list again. A change in one card
    changes the other too (a join uses up an email and adds a member), and
    another owner may change them in another tab. */
  const reloadLists = useCallback(async () => {
    if (fieldId === null) return;
    const request = ++listsRequest.current;
    try {
      const [members, allowed] = await Promise.all([
        getMembers(fieldId),
        isOwner ? getAllowedEmails(fieldId) : Promise.resolve(null),
      ]);
      if (request !== listsRequest.current) return;
      setResult((old) =>
        old?.key === key && old.loaded.status === "ready"
          ? { key, loaded: { ...old.loaded, members, allowed } }
          : old,
      );
    } catch {
      // Keep the lists on the page. The next change or focus tries again.
    }
  }, [fieldId, key, isOwner]);

  // Back on the tab, show what changed while the user was away
  const ready = loaded.status === "ready";
  useEffect(() => {
    if (!ready) return;
    function onVisible() {
      if (document.visibilityState === "visible") void reloadLists();
    }
    window.addEventListener("focus", onVisible);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.removeEventListener("focus", onVisible);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [ready, reloadLists]);

  function retry() {
    setAttempt((n) => n + 1);
  }

  function handleFieldUpdated(updated: FieldRead) {
    setResult((old) =>
      old?.key === key && old.loaded.status === "ready"
        ? { key, loaded: { ...old.loaded, field: updated } }
        : old,
    );
  }

  return (
    <section className="mx-auto max-w-3xl px-6 py-12">
      <h1 className="mb-8 text-3xl font-bold text-primary">Field settings</h1>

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

      {loaded.status === "ready" && fieldId !== null && (
        <div className="flex flex-col gap-6">
          <NameCard key={fieldId} field={loaded.field} />
          {isOwner && loaded.sowingRange !== null && (
            <SowingScheduleCard
              key={key}
              field={loaded.field}
              range={loaded.sowingRange}
              onUpdated={handleFieldUpdated}
            />
          )}
          {loaded.allowed !== null && (
            <>
              <JoinCodeCard
                key={fieldId}
                fieldId={fieldId}
                initial={loaded.joinCode}
              />
              <AllowedEmailsCard
                key={fieldId}
                fieldId={fieldId}
                rows={loaded.allowed}
                onChanged={reloadLists}
              />
            </>
          )}
          <MembersCard
            key={fieldId}
            fieldId={fieldId}
            myId={loaded.myId}
            isOwner={isOwner}
            members={loaded.members}
            onChanged={reloadLists}
          />
          {isOwner && <DeleteFieldCard key={fieldId} field={loaded.field} />}
        </div>
      )}
    </section>
  );
}

function NameCard({ field }: { field: FieldRead }) {
  const [name, setName] = useState(field.name);
  const [saved, setSaved] = useState(field.name);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const isOwner = field.role === "owner";

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    setSaving(true);
    try {
      const updated = await renameField(field.id, name.trim());
      setName(updated.name);
      setSaved(updated.name);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Field</CardTitle>
        <CardDescription>
          Your role: {ROLE_LABEL[field.role]}.
          {isOwner ? "" : " Only an owner can change the field."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {isOwner ? (
          <form onSubmit={handleSubmit}>
            <FieldGroup>
              {error && (
                <p className="text-sm text-destructive" role="alert">
                  {error}
                </p>
              )}
              <Field>
                <FieldLabel htmlFor="field-name">Name</FieldLabel>
                <Input
                  id="field-name"
                  maxLength={NAME_MAX}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                />
              </Field>
              <Field>
                <Button
                  type="submit"
                  disabled={saving || !name.trim() || name.trim() === saved}
                  className="sm:w-fit"
                >
                  {saving ? "Saving..." : "Rename field"}
                </Button>
              </Field>
            </FieldGroup>
          </form>
        ) : (
          <p className="text-sm">{field.name}</p>
        )}
      </CardContent>
    </Card>
  );
}

function SowingScheduleCard({
  field,
  range,
  onUpdated,
}: {
  field: FieldRead;
  range: SowingRange;
  onUpdated: (field: FieldRead) => void;
}) {
  const [sowing, setSowing] = useState<SowingInput>(() =>
    sowingFromField(field, range),
  );
  const [saved, setSaved] = useState<FieldRead>(field);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const validationError = sowingError(sowing, range);
  const unchanged = isSameSowing(sowing, saved);

  function updateSowing(next: SowingInput) {
    setSowing(next);
    setError(null);
    setNotice(null);
  }

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (validationError !== null || unchanged) return;
    setError(null);
    setNotice(null);
    setSaving(true);
    try {
      const updated = await updateField(field.id, sowingBody(sowing));
      setSaved(updated);
      setSowing((prev) =>
        updated.sowing_date !== null
          ? { ...prev, mode: "date", date: updated.sowing_date }
          : updated.sowing_window !== null
            ? {
                ...prev,
                mode: "window",
                start: updated.sowing_window.start,
                end: updated.sowing_window.end,
              }
            : prev,
      );
      onUpdated(updated);
      setNotice(
        "Sowing schedule saved. A new APSIM simulation has been queued.",
      );
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Sowing schedule</CardTitle>
        <CardDescription>
          Set a fixed sowing date or a sowing window for winter wheat. Changing
          the sowing schedule queues a new APSIM simulation.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-4">
          {error && (
            <p className="text-sm text-destructive" role="alert">
              {error}
            </p>
          )}
          {notice && (
            <p
              className="text-sm text-primary"
              role="status"
              aria-live="polite"
            >
              {notice}
            </p>
          )}
          <fieldset className="grid gap-2 sm:grid-cols-2">
            <legend className="sr-only">Sowing date or window</legend>
            {SOWING_MODES.map(({ mode, label, description }) => (
              <label
                key={mode}
                className={cn(
                  "flex cursor-pointer gap-3 rounded-lg border p-3 text-sm transition-colors",
                  sowing.mode === mode
                    ? "border-primary bg-primary/10"
                    : "border-border hover:bg-muted",
                )}
              >
                <input
                  type="radio"
                  name="sowingMode"
                  value={mode}
                  checked={sowing.mode === mode}
                  onChange={() => updateSowing({ ...sowing, mode })}
                  className="mt-0.5 accent-primary"
                />
                <span>
                  <span className="block font-medium">{label}</span>
                  <span className="block text-muted-foreground">
                    {description}
                  </span>
                </span>
              </label>
            ))}
          </fieldset>

          {sowing.mode === "date" ? (
            <div className="space-y-1.5">
              <Label htmlFor="sowing-date">Sowing date</Label>
              <Input
                id="sowing-date"
                type="date"
                min={range.min}
                max={range.max}
                value={sowing.date}
                aria-invalid={validationError !== null}
                aria-describedby="sowing-help"
                onChange={(e) =>
                  updateSowing({ ...sowing, date: e.target.value })
                }
              />
            </div>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="sowing-start">First day</Label>
                <Input
                  id="sowing-start"
                  type="date"
                  min={range.min}
                  max={range.max}
                  value={sowing.start}
                  aria-invalid={validationError !== null}
                  aria-describedby="sowing-help"
                  onChange={(e) =>
                    updateSowing({ ...sowing, start: e.target.value })
                  }
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="sowing-end">Last day</Label>
                <Input
                  id="sowing-end"
                  type="date"
                  min={range.min}
                  max={range.max}
                  value={sowing.end}
                  aria-invalid={validationError !== null}
                  aria-describedby="sowing-help"
                  onChange={(e) =>
                    updateSowing({ ...sowing, end: e.target.value })
                  }
                />
              </div>
            </div>
          )}

          <p
            id="sowing-help"
            className={cn(
              "text-sm",
              validationError === null
                ? "text-muted-foreground"
                : "text-destructive",
            )}
            aria-live="polite"
          >
            {validationError ??
              `Winter wheat is sown in autumn: ${formatDate(range.min)} to ${formatDate(range.max)}.`}
          </p>

          <Button
            type="submit"
            disabled={saving || validationError !== null || unchanged}
            className="sm:w-fit"
          >
            {saving ? "Saving..." : "Save sowing schedule"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

function JoinCodeCard({
  fieldId,
  initial,
}: {
  fieldId: number;
  initial: JoinCode | null;
}) {
  const [joinCode, setJoinCode] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  async function handleCreate() {
    setError(null);
    setCopied(false);
    setBusy(true);
    try {
      setJoinCode(await createJoinCode(fieldId));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleCopy() {
    if (!joinCode) return;
    try {
      await navigator.clipboard.writeText(joinCode.code);
      setCopied(true);
    } catch {
      setError("Could not copy. Select the code and copy it by hand.");
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Join code</CardTitle>
        <CardDescription>
          Send the code to the people on the list below. They enter it on the
          Join a field page. A new code stops the old one from working.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col items-start gap-3">
        {error && (
          <p className="text-sm text-destructive" role="alert">
            {error}
          </p>
        )}
        {joinCode ? (
          <div className="flex flex-wrap items-center gap-2">
            <code className="rounded-md bg-muted px-3 py-1.5 font-mono text-sm break-all select-all">
              {joinCode.code}
            </code>
            <Button variant="outline" size="sm" onClick={handleCopy}>
              {copied ? "Copied" : "Copy"}
            </Button>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">
            The field has no join code yet.
          </p>
        )}
        <Button
          variant={joinCode ? "outline" : "default"}
          onClick={handleCreate}
          disabled={busy}
        >
          {busy
            ? "Creating code..."
            : joinCode
              ? "Create a new code"
              : "Create a join code"}
        </Button>
      </CardContent>
    </Card>
  );
}

function AllowedEmailsCard({
  fieldId,
  rows,
  onChanged,
}: {
  fieldId: number;
  rows: AllowedEmail[];
  // Loads both lists again after a change
  onChanged: () => Promise<void>;
}) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<FieldRole>("viewer");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleAdd(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await addAllowedEmail(fieldId, email, role);
      setEmail("");
      await onChanged();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleRemove(rowEmail: string) {
    setError(null);
    setBusy(true);
    try {
      await removeAllowedEmail(fieldId, rowEmail);
      await onChanged();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Who can join</CardTitle>
        <CardDescription>
          Only these email addresses can join with the code, each with its role.
          An address works once. To let someone join again, remove the address
          and add it again.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {error && (
          <p className="text-sm text-destructive" role="alert">
            {error}
          </p>
        )}
        <form
          onSubmit={handleAdd}
          className="flex flex-col gap-2 sm:flex-row sm:items-end"
        >
          <Field className="flex-1">
            <FieldLabel htmlFor="allowed-email">Email</FieldLabel>
            <Input
              id="allowed-email"
              type="email"
              autoComplete="off"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </Field>
          <Select
            value={role}
            onValueChange={(value) => {
              if (value) setRole(value as FieldRole);
            }}
          >
            <SelectTrigger aria-label="Role">
              <SelectValue>
                {(value: FieldRole) => ROLE_LABEL[value]}
              </SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="viewer">Viewer</SelectItem>
              <SelectItem value="owner">Owner</SelectItem>
            </SelectContent>
          </Select>
          <Button type="submit" disabled={busy}>
            Add
          </Button>
        </form>
        {rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No email addresses yet.
          </p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Email</TableHead>
                <TableHead>Role</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">
                  <span className="sr-only">Actions</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => (
                <TableRow key={row.email}>
                  <TableCell className="break-all">{row.email}</TableCell>
                  <TableCell>{ROLE_LABEL[row.role]}</TableCell>
                  <TableCell>{row.used_at ? "Joined" : "Not joined"}</TableCell>
                  <TableCell className="text-right">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={busy}
                      onClick={() => handleRemove(row.email)}
                    >
                      Remove
                    </Button>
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

function MembersCard({
  fieldId,
  myId,
  isOwner,
  members,
  onChanged,
}: {
  fieldId: number;
  myId: string;
  isOwner: boolean;
  members: Member[];
  // Loads both lists again after a change
  onChanged: () => Promise<void>;
}) {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleRemove(member: Member) {
    const leaving = member.user_id === myId;
    if (
      leaving &&
      !window.confirm("Leave this field? You lose access to it.")
    ) {
      return;
    }
    setError(null);
    setBusy(true);
    try {
      await removeMember(fieldId, member.user_id);
      if (leaving) {
        navigate("/fields");
        return;
      }
      await onChanged();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Members</CardTitle>
        <CardDescription>
          Everyone who can see this field. A field always keeps at least one
          owner.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {error && (
          <p className="text-sm text-destructive" role="alert">
            {error}
          </p>
        )}
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Email</TableHead>
              <TableHead>Role</TableHead>
              <TableHead className="text-right">
                <span className="sr-only">Actions</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {members.map((member) => {
              const isMe = member.user_id === myId;
              return (
                <TableRow key={member.user_id}>
                  <TableCell className="break-all">
                    {member.email}
                    {isMe && (
                      <span className="text-muted-foreground"> (you)</span>
                    )}
                  </TableCell>
                  <TableCell>{ROLE_LABEL[member.role]}</TableCell>
                  <TableCell className="text-right">
                    {(isMe || isOwner) && (
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={busy}
                        onClick={() => handleRemove(member)}
                      >
                        {isMe ? "Leave" : "Remove"}
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function DeleteFieldCard({ field }: { field: FieldRead }) {
  const navigate = useNavigate();
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleDelete() {
    setError(null);
    setBusy(true);
    try {
      await deleteField(field.id);
      navigate("/fields");
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Delete field</CardTitle>
        <CardDescription>
          Deletes the field and its results for every member. This cannot be
          undone.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col items-start gap-3">
        {error && (
          <p className="text-sm text-destructive" role="alert">
            {error}
          </p>
        )}
        {confirming ? (
          <div className="flex flex-col gap-2">
            <p className="text-sm">
              Delete {field.name} for everyone? This cannot be undone.
            </p>
            <div className="flex gap-2">
              <Button
                variant="destructive"
                onClick={handleDelete}
                disabled={busy}
              >
                {busy ? "Deleting..." : "Yes, delete the field"}
              </Button>
              <Button
                variant="outline"
                onClick={() => setConfirming(false)}
                disabled={busy}
              >
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <Button variant="destructive" onClick={() => setConfirming(true)}>
            Delete field
          </Button>
        )}
      </CardContent>
    </Card>
  );
}
