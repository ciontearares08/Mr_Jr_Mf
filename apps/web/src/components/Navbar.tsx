import { ChevronDownIcon, LogOutIcon, Sprout, UserIcon } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { cn } from "cn";

import { Button, buttonVariants } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { logout } from "@/services/auth";
import { useFieldRoute } from "@/hooks/useFieldRoute";
import DemoClock from "./DemoClock";
import FieldPicker from "./FieldPicker";
import ThemeToggle from "./ThemeToggle";

export default function Navbar() {
  const navigate = useNavigate();
  const user = useCurrentUser();
  // On a field's pages the navbar shows that field and the demo date
  const fieldId = useFieldRoute();

  function handleLogout() {
    // Leave first: on a /fields page RequireAuth would otherwise send the
    // user to /login as soon as the tab is signed out
    navigate("/");
    // logout() signs the tab out even when the call fails
    logout().catch(() => {});
  }

  return (
    <header className="border-b bg-background">
      {/* Full width on a field's pages, to line up with the field menu */}
      <nav
        className={cn(
          "mx-auto flex h-16 items-center justify-between gap-4 px-6",
          fieldId === null && "max-w-6xl",
        )}
      >
        <div className="flex min-w-0 items-center gap-3 overflow-hidden">
          <Link
            to="/"
            className="inline-flex shrink-0 items-center gap-2 text-lg font-bold whitespace-nowrap text-primary"
          >
            <Sprout className="size-5" aria-hidden="true" />
            Smart Agriculture
          </Link>
          {fieldId !== null && user.status === "signed_in" && (
            <FieldPicker fieldId={fieldId} />
          )}
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {fieldId !== null && user.status === "signed_in" && (
            <DemoClock isPresenter={user.isPresenter === true} />
          )}

          {/* buttonVariants() gives a normal link the same look as a <Button> */}
          {user.status === "signed_in" && (
            <Link
              to="/fields"
              className={cn(
                buttonVariants({ variant: "ghost" }),
                // On a phone the field menu and picker take its place
                fieldId !== null && "hidden md:inline-flex",
              )}
            >
              My Fields
            </Link>
          )}
          {/* Field Map is hidden for now, the /fieldmap route still works
          {fieldId === null && (
            <Link
              to="/fieldmap"
              className={buttonVariants({ variant: "ghost" })}
            >
              Field Map
            </Link>
          )}
          */}
          {/* On a field page the menu needs the room on a phone */}
          <Link
            to="/help"
            className={cn(
              buttonVariants({ variant: "ghost" }),
              fieldId !== null && "hidden md:inline-flex",
            )}
          >
            Help
          </Link>
          {fieldId === null && (
            <Link to="/start" className={buttonVariants({ variant: "ghost" })}>
              Start Page
            </Link>
          )}

          {/* Nothing while a reload checks the refresh cookie, so "Login" does
              not flash for a user who is still logged in */}
          {user.status === "signed_out" && (
            <Link to="/login" className={buttonVariants({ variant: "ghost" })}>
              Login
            </Link>
          )}
          {user.status === "signed_in" && (
            // We have no usernames yet, so the email stands in for one
            <DropdownMenu>
              <DropdownMenuTrigger render={<Button variant="ghost" />}>
                <span className="max-w-24 truncate sm:max-w-48">
                  {user.email ?? "Account"}
                </span>
                <ChevronDownIcon />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onClick={() => navigate("/account")}>
                  <UserIcon />
                  Account
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={handleLogout}>
                  <LogOutIcon />
                  Log out
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )}
          <ThemeToggle />
        </div>
      </nav>
    </header>
  );
}
