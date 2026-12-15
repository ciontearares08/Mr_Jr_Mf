import { Outlet } from "react-router-dom";

import { useFieldRoute } from "@/hooks/useFieldRoute";
import FieldSidebar from "./FieldSidebar";
import VerifyEmailBanner from "./VerifyEmailBanner";

/* Every /fields/{id} page: the field menu on the left, the page next to it.
  MainLayout leaves the full width to this layout on these pages. An id that
  is not a number is no field: the page alone, inside MainLayout's container,
  says it cannot be loaded. */
export default function FieldLayout() {
  const fieldId = useFieldRoute();
  if (fieldId === null) return <Outlet />;
  return (
    <div className="flex w-full flex-1 flex-col md:flex-row">
      <FieldSidebar fieldId={fieldId} />
      <div className="mx-auto w-full max-w-6xl min-w-0 flex-1 p-6">
        <VerifyEmailBanner />
        <Outlet />
      </div>
    </div>
  );
}
