import { Outlet } from "react-router-dom";
import Navbar from "./Navbar";
import Footer from "./Footer";
import VerifyEmailBanner from "./VerifyEmailBanner";
import { useFieldRoute } from "@/hooks/useFieldRoute";

export default function MainLayout() {
  // A field's pages bring their own layout with the field menu (FieldLayout)
  const onFieldPage = useFieldRoute() !== null;
  return (
    // min-h-screen + flex-col + flex-1 on <main> keeps the footer at the bottom
    <div className="flex min-h-screen flex-col">
      <Navbar />
      {onFieldPage ? (
        <main className="flex w-full flex-1 flex-col">
          <Outlet />
        </main>
      ) : (
        <main className="mx-auto w-full max-w-6xl flex-1 p-6">
          <VerifyEmailBanner />
          <Outlet />
        </main>
      )}
      <Footer />
    </div>
  );
}
