import type { ReactNode } from "react";

import {
  CurrentUserContext,
  useCurrentUserState,
} from "@/hooks/useCurrentUser";

/* Wraps the whole app (App.tsx), so every component that calls
  useCurrentUser shares one state, and the app asks GET /auth/me once and not
  once per component. */
export default function CurrentUserProvider({
  children,
}: {
  children: ReactNode;
}) {
  const user = useCurrentUserState();
  return (
    <CurrentUserContext.Provider value={user}>
      {children}
    </CurrentUserContext.Provider>
  );
}
