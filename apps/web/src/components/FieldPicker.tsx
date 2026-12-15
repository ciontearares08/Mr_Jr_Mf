import { useEffect, useEffectEvent, useRef, useState } from "react";
import { CheckIcon, ChevronDownIcon, ListIcon, PlusIcon } from "lucide-react";
import { Link, useLocation, useMatch, useNavigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuLabel,
  DropdownMenuLinkItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Spinner } from "@/components/ui/spinner";
import { getAccountFields, type AccountField } from "@/services/account";
import { getField } from "@/services/fields";

/* The list in the dropdown */
type FieldsList =
  | { status: "loading" }
  | { status: "ready"; fields: AccountField[] }
  | { status: "error"; message: string };

/* The field name in the button. seq orders the requests that loaded it, so a
  slow old answer never replaces a newer name. */
type LoadedName = { id: string; name: string; seq: number };

/* For setLoaded: keeps the name from the newest request, whichever answer
  comes last */
const newestName =
  (id: string, seq: number, name: string) =>
  (old: LoadedName | null): LoadedName =>
    old?.id === id && old.seq > seq ? old : { id, name, seq };

/**
 * The field the user is on, next to the logo in the navbar. A click opens a
 * list of the user's fields. Choosing one opens the same page of that field,
 * so /fields/12/timeline goes to /fields/34/timeline.
 *
 * canCreate: the email is confirmed, so "New field" is shown (as on My Fields).
 */
export default function FieldPicker({
  fieldId,
  canCreate,
}: {
  fieldId: string;
  canCreate: boolean;
}) {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  // The page inside the field: "" for the overview, "timeline", "settings"
  const rest = useMatch("/fields/:id/*")?.params["*"] ?? "";
  const pageOf = (id: number) =>
    rest ? `/fields/${id}/${rest}` : `/fields/${id}`;

  // Tagged with the field id, so another field never shows this one's name
  const [loaded, setLoaded] = useState<LoadedName | null>(null);
  // Goes up for every request that can bring the name
  const nameRequests = useRef(0);
  // Changing it loads the name again, for example when the tab gets focus
  const [reloads, setReloads] = useState(0);
  const [open, setOpen] = useState(false);
  const [list, setList] = useState<FieldsList>({ status: "loading" });
  // Counts the times the dropdown opened: each one loads the list again.
  // The list shown until then is marked as updating.
  const [opens, setOpens] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  // A reload failed, but the list from before is still shown
  const [refreshError, setRefreshError] = useState<string | null>(null);
  // A field clicked in the old list while the new one loads. It opens only
  // if the new list still has it.
  const [pending, setPending] = useState<number | null>(null);
  // The clicked field was not in the new list, so the user stayed here
  const [gone, setGone] = useState(false);

  // The name is loaded again on every page of the field, not only when the
  // field changes, so a rename in settings shows as soon as the user moves on
  useEffect(() => {
    let active = true;
    const seq = ++nameRequests.current;
    getField(fieldId)
      .then((field) => {
        if (active) setLoaded(newestName(fieldId, seq, field.name));
      })
      .catch(() => {
        // The page itself says why the field cannot be loaded. Keep a name
        // that was already loaded for this field.
        if (active)
          setLoaded((old) =>
            old?.id === fieldId
              ? old
              : { id: fieldId, name: `Field ${fieldId}`, seq },
          );
      });
    return () => {
      active = false;
    };
  }, [fieldId, pathname, reloads]);

  // A rename in another tab shows when the user comes back to this one
  useEffect(() => {
    const bump = () => setReloads((n) => n + 1);
    window.addEventListener("focus", bump);
    return () => window.removeEventListener("focus", bump);
  }, []);

  // Opens the field clicked while the list was loading, if it still exists.
  // fields is null when the list could not load: then nothing says the field
  // is gone, and its page shows an error if it is.
  const settlePending = useEffectEvent((fields: AccountField[] | null) => {
    if (pending === null) return;
    setPending(null);
    if (fields && !fields.some((field) => field.id === pending)) {
      setGone(true);
      return;
    }
    setOpen(false);
    navigate(pageOf(pending));
  });

  // Loaded when the field changes, so the list is there when the dropdown
  // first opens, and again each time it opens, so a field made, renamed or
  // deleted elsewhere is replaced as soon as the answer comes
  useEffect(() => {
    let active = true;
    const seq = ++nameRequests.current;
    getAccountFields()
      .then((fields) => {
        if (!active) return;
        setList({ status: "ready", fields });
        setRefreshError(null);
        setRefreshing(false);
        const current = fields.find((field) => String(field.id) === fieldId);
        if (current) setLoaded(newestName(fieldId, seq, current.name));
        settlePending(fields);
      })
      .catch((err: unknown) => {
        if (!active) return;
        const message =
          err instanceof Error ? err.message : "Could not load your fields.";
        // Keep a list that loaded before, so the user can still switch
        setList((old) =>
          old.status === "ready" ? old : { status: "error", message },
        );
        setRefreshError(message);
        setRefreshing(false);
        settlePending(null);
      });
    return () => {
      active = false;
    };
  }, [fieldId, opens]);

  function handleOpenChange(next: boolean) {
    if (next) {
      setRefreshing(true);
      setOpens((n) => n + 1);
    } else {
      // Closing the list cancels a field that was waiting for it
      setPending(null);
    }
    setGone(false);
    setOpen(next);
  }

  // The list on screen is the one from the last load, and a new one is coming
  const waiting = refreshing && list.status === "ready";

  const name = loaded?.id === fieldId ? loaded.name : null;

  return (
    <DropdownMenu open={open} onOpenChange={handleOpenChange}>
      <DropdownMenuTrigger
        render={
          <Button
            variant="outline"
            className="h-8 max-w-36 min-w-0 shrink gap-1 px-2.5 sm:max-w-56"
          />
        }
        aria-label={`Field: ${name ?? "loading"}. Switch field`}
      >
        <span className="min-w-0 truncate">{name ?? "Field"}</span>
        <ChevronDownIcon className="shrink-0 text-muted-foreground" />
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="start"
        className="w-64 max-w-[calc(100vw-2rem)]"
      >
        <DropdownMenuGroup>
          <DropdownMenuLabel className="flex items-center justify-between">
            Your fields
            {refreshing && list.status !== "loading" && (
              <Spinner aria-label="Updating the list" />
            )}
          </DropdownMenuLabel>
          {/* Plain text, not menu items, so the arrow keys skip them */}
          {list.status === "loading" && (
            <p className="flex items-center gap-1.5 px-1.5 py-1 text-sm text-muted-foreground">
              <Spinner />
              Loading fields
            </p>
          )}
          {list.status === "error" && (
            <p role="alert" className="px-1.5 py-1 text-sm text-destructive">
              {list.message}
            </p>
          )}
          {list.status === "ready" && refreshError !== null && !refreshing && (
            <p role="alert" className="px-1.5 py-1 text-sm text-destructive">
              Could not update the list: {refreshError}
            </p>
          )}
          {gone && (
            <p
              role="status"
              className="px-1.5 py-1 text-sm text-muted-foreground"
            >
              That field no longer exists.
            </p>
          )}
          {list.status === "ready" && list.fields.length === 0 && (
            <p className="px-1.5 py-1 text-sm text-muted-foreground">
              You have no fields
            </p>
          )}
          {list.status === "ready" &&
            list.fields.map((field) => {
              const current = String(field.id) === fieldId;
              // In the old list another field waits for the new one
              const held = waiting && !current;
              return (
                <DropdownMenuLinkItem
                  key={field.id}
                  closeOnClick={!held}
                  render={<Link to={pageOf(field.id)} />}
                  onClick={(event) => {
                    // A new tab is left to the browser: the field's page
                    // says so if the field is gone
                    if (
                      !held ||
                      event.button !== 0 ||
                      event.metaKey ||
                      event.ctrlKey ||
                      event.shiftKey ||
                      event.altKey
                    )
                      return;
                    event.preventDefault();
                    setGone(false);
                    setPending(field.id);
                  }}
                  aria-current={current ? "true" : undefined}
                  aria-busy={pending === field.id ? "true" : undefined}
                  className={current ? "font-medium" : undefined}
                >
                  <span className="min-w-0 flex-1 truncate">{field.name}</span>
                  {current && <CheckIcon aria-hidden="true" />}
                  {pending === field.id && <Spinner aria-hidden="true" />}
                </DropdownMenuLinkItem>
              );
            })}
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuLinkItem closeOnClick render={<Link to="/fields" />}>
          <ListIcon />
          My fields
        </DropdownMenuLinkItem>
        {canCreate && (
          <DropdownMenuLinkItem closeOnClick render={<Link to="/fields/new" />}>
            <PlusIcon />
            New field
          </DropdownMenuLinkItem>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
