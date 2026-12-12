import { Outlet } from "react-router-dom";
import Navbar from "./Navbar";
import Footer from "./Footer";
import VerifyEmailBanner from "./VerifyEmailBanner";

export default function MainLayout() {
  return (
    // min-h-screen + flex-col + flex-1 on <main> keeps the footer at the bottom
    <div className="flex min-h-screen flex-col">
      <Navbar />
      <main className="mx-auto w-full max-w-6xl flex-1 p-6">
        <VerifyEmailBanner />
        <Outlet />
      </main>
      <Footer />
    </div>
  );
}
