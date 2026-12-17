import { useEffect, useState } from "react";

import { DEMO_DATE_CHANGED } from "@/services/fields";

/* A number that goes up each time the demo date moves. Put it in the
  dependencies of the effect that loads a page's data, and the page loads
  again for the new date. */
export function useDemoDateReloads(): number {
  const [reloads, setReloads] = useState(0);

  useEffect(() => {
    const bump = () => setReloads((n) => n + 1);
    window.addEventListener(DEMO_DATE_CHANGED, bump);
    return () => window.removeEventListener(DEMO_DATE_CHANGED, bump);
  }, []);

  return reloads;
}
