import { useEffect, useState } from "react";
import { Moon, Sun } from "lucide-react";
import { Button } from "@/components/ui/button";

// Dark mode works by putting the "dark" class on the <html> element.
// index.css has a second set of colours that is used while that class is there.
export default function ThemeToggle() {
  // index.html already picked the theme before React started, so just read it
  const [isDark, setIsDark] = useState(
    document.documentElement.classList.contains("dark"),
  );

  // The theme lives in three places: the "dark" class, localStorage and this
  // state. Another tab that changes it only writes localStorage, so follow the
  // storage event to keep this tab in step. Use the same rule as index.html:
  // dark unless "light" is stored, so a removed key (newValue null) or a
  // cleared storage (key null) gives dark, as a reload would.
  useEffect(() => {
    function followOtherTab(event: StorageEvent) {
      if (event.key !== "theme" && event.key !== null) return;
      const nextIsDark = event.newValue !== "light";
      document.documentElement.classList.toggle("dark", nextIsDark);
      setIsDark(nextIsDark);
    }
    window.addEventListener("storage", followOtherTab);
    return () => window.removeEventListener("storage", followOtherTab);
  }, []);

  function toggleTheme() {
    const nextIsDark = !isDark;
    document.documentElement.classList.toggle("dark", nextIsDark);
    // Remember the choice so index.html can use it on the next visit. Saving
    // can fail (private mode, full storage); the theme still changes now.
    try {
      localStorage.setItem("theme", nextIsDark ? "dark" : "light");
    } catch {
      // Not saved, so the next visit starts with the default theme
    }
    setIsDark(nextIsDark);
  }

  return (
    <Button
      variant="ghost"
      size="icon"
      onClick={toggleTheme}
      aria-label={isDark ? "Switch to light mode" : "Switch to dark mode"}
    >
      {isDark ? <Sun /> : <Moon />}
    </Button>
  );
}
