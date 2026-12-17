import { Link } from "react-router-dom";

export default function Footer() {
  return (
    <footer className="mt-auto border-t px-4 py-6 text-center text-sm text-muted-foreground">
      <div className="mx-auto flex max-w-5xl flex-col items-center justify-between gap-2 sm:flex-row">
        <span>
          &copy; {new Date().getFullYear()} Smart Agriculture Monitoring System
          — Aalborg University Project Group 4.
        </span>
        <nav aria-label="Legal" className="flex items-center gap-4">
          <Link
            to="/privacy"
            className="underline-offset-4 hover:text-foreground hover:underline"
          >
            Privacy Policy
          </Link>
          <Link
            to="/terms"
            className="underline-offset-4 hover:text-foreground hover:underline"
          >
            Terms of Service
          </Link>
        </nav>
      </div>
    </footer>
  );
}
