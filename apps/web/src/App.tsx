import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { lazy, Suspense } from "react";
import MainLayout from "./components/MainLayout";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import Help from "./pages/Help";
import EmptyStart from "./pages/EmptyStart";
import { Spinner } from "@/components/ui/spinner";
import FieldMap from "./components/map/FieldMap";
import RequireAuth from "./components/RequireAuth";
import {
  GetField,
  JoinField,
  NewField,
  FieldSettings,
  FieldTimeline,
  FieldTrends,
  FieldTechnical,
} from "./pages/fields/FieldExport";

const DataExplorer = lazy(() => import("./pages/dev/DataExplorer"));
export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        {/* MainLayout supplies the Navbar (Header) and Footer */}
        <Route element={<MainLayout />}>
          <Route path="/" element={<Landing />} />
          <Route path="/login" element={<Login />} />
          <Route path="/start" element={<EmptyStart />} />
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
          <Route path="/fieldmap" element={<FieldMap />} />
          {/* FIELD ROUTES */}
<Route
  path="/fields/join"
  element={
    <RequireAuth>
      <JoinField />
    </RequireAuth>
  }
/>
<Route
  path="/fields/new"
  element={
    <RequireAuth>
      <NewField />
    </RequireAuth>
  }
/>
<Route
  path="/fields/:id"
  element={
    <RequireAuth>
      <GetField />
    </RequireAuth>
  }
/>
<Route
  path="/fields/:id/settings"
  element={
    <RequireAuth>
      <FieldSettings />
    </RequireAuth>
  }
/>
<Route
  path="/fields/:id/timeline"
  element={
    <RequireAuth>
      <FieldTimeline />
    </RequireAuth>
  }
/>
<Route
  path="/fields/:id/trends"
  element={
    <RequireAuth>
      <FieldTrends />
    </RequireAuth>
  }
/>
<Route
  path="/fields/:id/technical"
  element={
    <RequireAuth>
      <FieldTechnical />
    </RequireAuth>
  }
/>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
