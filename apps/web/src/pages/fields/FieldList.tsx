import { useEffect, useState } from "react";
import { CircleAlert } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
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
  getAccount,
  getAccountFields,
  type AccountField,
} from "@/services/account";

/* What the page shows: loading, the fields (maybe none), or why they could
  not be loaded */
type Loaded =
  | { status: "loading" }
  | { status: "ready"; fields: AccountField[]; canCreate: boolean }
  | { status: "error"; message: string };

// One decimal as on the overview, two for a field under 1 ha so it is not 0.0
function formatArea(hectares: number): string {
  return hectares.toFixed(hectares < 1 ? 2 : 1);
}

const ROLE_LABEL: Record<AccountField["role"], string> = {
  owner: "Owner",
  viewer: "Viewer",
};

/**
 * My Fields (/fields): every field the user owns or was invited to, newest
 * first. A click on a row opens the field's overview.
 */
export default function FieldList() {
  const navigate = useNavigate();
  const [loaded, setLoaded] = useState<Loaded>({ status: "loading" });

  useEffect(() => {
    let active = true;
    Promise.all([getAccount(), getAccountFields()])
      .then(([account, fields]) => {
        // The API only lets a confirmed email make a field (403, S9-04)
        const canCreate = account.email_verified;
        if (active) setLoaded({ status: "ready", fields, canCreate });
      })
      .catch((err: unknown) => {
        if (!active) return;
        const message =
          err instanceof Error ? err.message : "Could not load your fields.";
        setLoaded({ status: "error", message });
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold text-primary">My Fields</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            The fields you own or were invited to. Click a field to open its
            overview.
          </p>
        </div>
        {loaded.status === "ready" && loaded.canCreate && (
          <div className="flex flex-wrap gap-2">
            <Link
              to="/fields/join"
              className={buttonVariants({ variant: "outline", size: "lg" })}
            >
              Join a field
            </Link>
            <Link to="/fields/new" className={buttonVariants({ size: "lg" })}>
              New field
            </Link>
          </div>
        )}
      </div>

      {loaded.status === "loading" && (
        <div className="flex min-h-50 items-center justify-center">
          <Spinner className="size-8 text-primary" />
        </div>
      )}

      {loaded.status === "error" && (
        <Alert variant="destructive">
          <CircleAlert />
          <AlertTitle>Could not load your fields</AlertTitle>
          <AlertDescription>{loaded.message}</AlertDescription>
        </Alert>
      )}

      {loaded.status === "ready" && loaded.fields.length === 0 && (
        <div className="rounded-xl border border-dashed p-8 text-center text-sm text-muted-foreground">
          {loaded.canCreate
            ? "You have no fields yet. Make a new field, or join one with an invite code."
            : "You have no fields yet. Confirm your email first. Then you can make a field or join one with an invite code."}
        </div>
      )}

      {loaded.status === "ready" && loaded.fields.length > 0 && (
        <div className="overflow-hidden rounded-xl border">
          <Table>
            <TableHeader className="bg-muted [&_th]:text-muted-foreground">
              <TableRow>
                <TableHead className="w-2/5 px-4">Name</TableHead>
                <TableHead className="w-1/5 px-4">Area</TableHead>
                <TableHead className="w-1/5 px-4">Role</TableHead>
                <TableHead className="w-1/5 px-4">
                  <span className="sr-only">Open</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {loaded.fields.map((field) => {
                const to = `/fields/${field.id}`;
                return (
                  /* The links work by keyboard, the row click is for the
                    mouse. A click on a link is left to the link, so it does
                    not navigate twice or move this tab on a ctrl-click. */
                  <TableRow
                    key={field.id}
                    onClick={(event) => {
                      const onLink = (event.target as HTMLElement).closest("a");
                      const modified =
                        event.metaKey || event.ctrlKey || event.shiftKey;
                      // Selecting the name to copy it is no click on the row
                      const selecting = Boolean(
                        window.getSelection()?.toString(),
                      );
                      if (!onLink && !modified && !selecting) navigate(to);
                    }}
                    className="cursor-pointer"
                  >
                    <TableCell className="px-4 font-medium">
                      <Link
                        to={to}
                        className="text-primary underline-offset-4 hover:underline"
                      >
                        {field.name}
                      </Link>
                    </TableCell>
                    <TableCell className="px-4">
                      {formatArea(field.area_ha)} ha
                    </TableCell>
                    <TableCell className="px-4">
                      <span className="rounded-full bg-muted px-2.5 py-0.5 text-xs font-medium">
                        {ROLE_LABEL[field.role]}
                      </span>
                    </TableCell>
                    <TableCell className="px-4 text-right">
                      <Link
                        to={to}
                        className="text-primary underline underline-offset-4"
                        aria-label={`Open ${field.name}`}
                      >
                        Open
                      </Link>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}
    </section>
  );
}
