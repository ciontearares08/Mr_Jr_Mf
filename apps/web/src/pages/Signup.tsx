import { Sprout } from "lucide-react";
import { Link } from "react-router-dom";

import { SignupForm } from "../components/SignupForm";

// Same layout as pages/Login.tsx
export default function SignupPage() {
  return (
    <div className="flex min-h-svh rounded-lg flex-col items-center justify-center gap-6 bg-muted p-6 md:p-10">
      <div className="flex w-full max-w-sm flex-col gap-6">
        <Link to="/" className="flex items-center gap-2 self-center font-medium">
          <div className="flex size-6 items-center justify-center rounded-md bg-primary text-primary-foreground">
            <Sprout className="size-4" />
          </div>
          Smart Agriculture
        </Link>
        <SignupForm />
      </div>
    </div>
  );
}
