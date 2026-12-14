import { ChevronDownIcon, LogOutIcon, UserIcon } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";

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
import DemoClock from "./DemoClock";
import ThemeToggle from "./ThemeToggle";

export default function Navbar() {
  const navigate = useNavigate();
  const user = useCurrentUser();

  function handleLogout() {
    // Leave first: on a /fields page RequireAuth would otherwise send the
    // user to /login as soon as the tab is signed out
    navigate("/");
    // logout() signs the tab out even when the call fails
    logout().catch(() => {});
  }

  return (
    <header className="border-b bg-background">
      <nav className="mx-auto flex h-16 max-w-6xl items-center justify-between px-6">
        <Link to="/" className="text-lg font-bold text-primary">
          Smart Agriculture
        </Link>

        <div className="flex items-center gap-2">
          {user.status === "signed_in" && (
            <DemoClock isPresenter={user.isPresenter === true} />
          )}

          {/* buttonVariants() gives a normal link the same look as a <Button> */}
          <Link to="/fieldmap" className={buttonVariants({ variant: "ghost" })}>
            Field Map
          </Link>
          <Link to="/help" className={buttonVariants({ variant: "ghost" })}>
            Help
          </Link>
          <Link to="/start" className={buttonVariants({ variant: "ghost" })}>
            Start Page
          </Link>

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
                <span className="max-w-48 truncate">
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
