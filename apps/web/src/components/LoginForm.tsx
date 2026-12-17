import { useEffect, useState, type FormEvent } from "react";
import {
  Link,
  useLocation,
  useNavigate,
  useSearchParams,
} from "react-router-dom";
import { cn } from "cn";

import { Button } from "@/components/ui/button";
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
import { GoogleLogin } from "@/components/GoogleLogin";
import { fromState, pathAfterLogin } from "@/services/afterLogin";
import { AuthError, login } from "@/services/auth";

export function LoginForm({
  className,
  ...props
}: React.ComponentProps<"div">) {
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  // The API sends the browser to /login?error=google when Google sign-in
  // failed or was cancelled (apps/api/src/api/routers/auth.py)
  const [searchParams, setSearchParams] = useSearchParams();
  const [error, setError] = useState<string | null>(() =>
    searchParams.get("error") === "google"
      ? "Google sign-in did not work or was cancelled. Try again, or log in with your email."
      : null,
  );
  // The message is shown once: take ?error off the address, so a reload or a
  // bookmark of this page does not show it again
  useEffect(() => {
    if (searchParams.has("error")) {
      setSearchParams(
        (params) => {
          params.delete("error");
          return params;
        },
        { replace: true, state: location.state },
      );
    }
  }, [searchParams, setSearchParams, location.state]);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    setLoading(true);

    // services/auth.ts posts to /auth/token, keeps the access token in memory
    // and gets the refresh cookie. Nothing goes in localStorage.
    try {
      await login(email, password);
    } catch (err) {
      setError(
        err instanceof AuthError
          ? err.message
          : "Could not reach the server. Try again.",
      );
      setLoading(false);
      return;
    }

    // The page RequireAuth sent the user from, else /start or their newest field
    try {
      navigate(await pathAfterLogin(fromState(location.state)), {
        replace: true,
      });
    } catch {
      setError(
        "You are logged in, but your fields could not be loaded. Try again.",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className={cn("flex flex-col gap-6", className)} {...props}>
      <Card>
        <CardHeader className="text-center">
          <CardTitle className="text-xl">Welcome back</CardTitle>
          <CardDescription>Log in to see your fields</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit}>
            <FieldGroup>
              <GoogleLogin
                label="Login with Google"
                separator="Or continue with"
              />
              {error && (
                <p
                  className="text-sm text-destructive text-center"
                  role="alert"
                >
                  {error}
                </p>
              )}
              <Field>
                <FieldLabel htmlFor="email">Email</FieldLabel>
                <Input
                  id="email"
                  type="email"
                  placeholder="m@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </Field>
              <Field>
                <div className="flex items-center">
                  <FieldLabel htmlFor="password">Password</FieldLabel>
                  <a
                    href="#"
                    className="ml-auto text-sm underline-offset-4 hover:underline"
                  >
                    Forgot your password?
                  </a>
                </div>
                <Input
                  id="password"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </Field>
              <Field>
                <Button type="submit" disabled={loading}>
                  {loading ? "Logging in..." : "Login"}
                </Button>
                <FieldDescription className="text-center">
                  Don&apos;t have an account?{" "}
                  {/* Keep the state, so signing up also returns to that page */}
                  <Link to="/signup" state={location.state}>
                    Sign up
                  </Link>
                </FieldDescription>
              </Field>
            </FieldGroup>
          </form>
        </CardContent>
      </Card>
      <FieldDescription className="px-6 text-center">
        By clicking continue, you agree to our{" "}
        <Link to="/terms">Terms of Service</Link> and acknowledge our{" "}
        <Link to="/privacy">Privacy Policy</Link>.
      </FieldDescription>
    </div>
  );
}
