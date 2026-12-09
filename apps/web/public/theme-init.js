// Picks the colour theme before the page is drawn, so it never flashes white.
// Dark is the default; light is only used if someone chose it with the
// theme toggle in the navbar (see src/components/ThemeToggle.tsx).
//
// A file and not inline in index.html: the site's Content-Security-Policy
// (apps/api/src/api/site.py) only runs scripts that come from the site itself.
if (localStorage.getItem("theme") !== "light") {
  document.documentElement.classList.add("dark");
}
