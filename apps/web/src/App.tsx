import {
  BrowserRouter,
  Routes,
  Route,
  Navigate,
  Outlet,
} from "react-router-dom";
import { lazy, Suspense } from "react";
import FieldLayout from "./components/FieldLayout";
import MainLayout from "./components/MainLayout";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Signup from "./pages/Signup";
import GoogleDone from "./pages/GoogleDone";
import EmailVerified from "./pages/EmailVerified";
import Help from "./pages/Help";
import Privacy from "./pages/Privacy";
import Terms from "./pages/Terms";
import EmptyStart from "./pages/EmptyStart";
import Account from "./pages/Account";
import Admin from "./pages/Admin";
import { Spinner } from "@/components/ui/spinner";
import FieldMap from "./components/map/FieldMap";
import RequireAuth from "./components/RequireAuth";
import GuestOnly from "./components/GuestOnly";
import CurrentUserProvider from "./components/CurrentUserProvider";
import {
  FieldList,
  GetField,
  JoinField,
  NewField,
  FieldSettings,
  FieldTimeline,
  FieldActions,
  FieldTrends,
  FieldTechnical,
} from "./pages/fields/FieldExport";

const DataExplorer = lazy(() => import("./pages/dev/DataExplorer"));
export default function App() {
  return (
    <BrowserRouter>
      <CurrentUserProvider>
        <Routes>
          {/* MainLayout supplies the Navbar (Header) and Footer */}
          <Route element={<MainLayout />}>
            <Route path="/" element={<Landing />} />
            {/* Signed-in users are sent away from these (GuestOnly) */}
            <Route
              path="/login"
              element={
                <GuestOnly>
                  <Login />
                </GuestOnly>
              }
            />
            {/* After Google sign-in (pages/GoogleDone.tsx). Not GuestOnly: the
                user is signed in by the time this page opens */}
            <Route path="/login/google" element={<GoogleDone />} />
            {/* Where the link in the confirmation email ends (S9-04). Not
                GuestOnly: most users open it while they are signed in */}
            <Route path="/email-verified" element={<EmailVerified />} />
            <Route
              path="/signup"
              element={
                <GuestOnly>
                  <Signup />
                </GuestOnly>
              }
            />
            <Route
              path="/dev/data"
              element={
                <Suspense
                  fallback={
                    <div className="flex min-h-50 items-center justify-center">
                      <Spinner className="size-8 text-primary" />
                    </div>
                  }
                >
                  <DataExplorer />
                </Suspense>
              }
            />
            <Route path="/help" element={<Help />} />
            <Route path="/privacy" element={<Privacy />} />
            <Route path="/terms" element={<Terms />} />
            <Route path="/fieldmap" element={<FieldMap />} />
            {/* Pages that need a login: the field routes (S4-45) and the
                account page */}
            <Route
              element={
                <RequireAuth>
                  <Outlet />
                </RequireAuth>
              }
            >
              <Route path="/start" element={<EmptyStart />} />
              <Route path="/account" element={<Account />} />
              <Route path="/admin" element={<Admin />} />
              <Route path="/fields" element={<FieldList />} />
              <Route path="/fields/join" element={<JoinField />} />
              <Route path="/fields/new" element={<NewField />} />
              {/* A field's own pages, with the field menu on the left */}
              <Route path="/fields/:id" element={<FieldLayout />}>
                <Route index element={<GetField />} />
                <Route path="settings" element={<FieldSettings />} />
                <Route path="timeline" element={<FieldTimeline />} />
                <Route path="actions" element={<FieldActions />} />
                <Route path="trends" element={<FieldTrends />} />
                <Route path="technical" element={<FieldTechnical />} />
              </Route>
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </CurrentUserProvider>
    </BrowserRouter>
  );
}
