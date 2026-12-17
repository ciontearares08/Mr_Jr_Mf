import { Link } from "react-router-dom";
import RedirectAfterLogin from "@/components/RedirectAfterLogin";
import { buttonVariants } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { useCurrentUser } from "@/hooks/useCurrentUser";

export default function Landing() {
  const user = useCurrentUser();

  if (user.status === "checking") {
    return (
      <div className="flex min-h-50 items-center justify-center">
        <Spinner className="size-8 text-primary" />
      </div>
    );
  }

  if (user.status === "signed_in") {
    return <RedirectAfterLogin from={undefined} />;
  }

  return (
    <section className="mx-auto max-w-3xl py-16 text-center">
      <h1 className="mb-4 text-4xl font-bold text-primary">
        Smart Agriculture Monitoring System
      </h1>
      <p className="mb-8 text-lg text-muted-foreground">
        Combining APSIM crop and soil simulations, DMI weather data, and
        Sentinel-2 satellite imagery to monitor winter wheat development and
        forecast yields.
      </p>
      <div className="flex items-center justify-center gap-3">
        <Link to="/login" className={buttonVariants({ size: "lg" })}>
          Sign in
        </Link>
        <Link
          to="/signup"
          className={buttonVariants({ variant: "outline", size: "lg" })}
        >
          Create account
        </Link>
      </div>
    </section>
  );
}
