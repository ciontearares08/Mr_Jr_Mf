import { useMatch } from "react-router-dom";

/* The field id when the address is one of a field's own pages (/fields/12,
  /fields/12/timeline, ...), else null. /fields/new and /fields/join are not
  a field's pages, so only a number counts as an id. */
export function useFieldRoute(): string | null {
  const match = useMatch("/fields/:id/*");
  const id = match?.params.id;
  return id !== undefined && /^\d+$/.test(id) ? id : null;
}
