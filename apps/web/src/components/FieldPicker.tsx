import { useEffect, useState } from "react";

import { getField } from "@/services/fields";

/**
 * The field the user is on, next to the logo in the navbar.
 *
 * For now it only shows the field's name. S5-43 turns it into the dropdown
 * that switches field: wrap it in a DropdownMenuTrigger and add a
 * ChevronDown after the name.
 */
export default function FieldPicker({ fieldId }: { fieldId: string }) {
  // Tagged with the field id, so another field never shows this one's name
  const [loaded, setLoaded] = useState<{ id: string; name: string } | null>(
    null,
  );

  useEffect(() => {
    let active = true;
    getField(fieldId)
      .then((field) => {
        if (active) setLoaded({ id: fieldId, name: field.name });
      })
      .catch(() => {
        // The page itself says why the field cannot be loaded
        if (active) setLoaded({ id: fieldId, name: `Field ${fieldId}` });
      });
    return () => {
      active = false;
    };
  }, [fieldId]);

  const name = loaded?.id === fieldId ? loaded.name : null;

  return (
    <div className="inline-flex h-8 max-w-48 items-center gap-1.5 rounded-md border px-2.5 text-sm font-medium">
      <span className="truncate">{name ?? "Field"}</span>
    </div>
  );
}
