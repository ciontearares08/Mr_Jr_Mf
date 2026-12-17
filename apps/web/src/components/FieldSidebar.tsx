import { useState } from "react";
import { NavLink } from "react-router-dom";
import {
  CalendarRange,
  ChartLine,
  ClipboardList,
  LayoutGrid,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  SlidersHorizontal,
  type LucideIcon,
} from "lucide-react";

import { cn } from "cn";

// Remembered per browser, so the menu stays the way the user left it
const COLLAPSED_KEY = "field-sidebar-collapsed";

type Link = { to: string; label: string; icon: LucideIcon; end?: boolean };

// Paths relative to /fields/{id}. A blank line between the groups.
const GROUPS: Link[][] = [
  [
    { to: "", label: "Overview", icon: LayoutGrid, end: true },
    { to: "timeline", label: "Stage timeline", icon: CalendarRange },
    { to: "actions", label: "Actions", icon: ClipboardList },
    { to: "trends", label: "Trends", icon: ChartLine },
  ],
  [
    { to: "technical", label: "Technical details", icon: SlidersHorizontal },
    { to: "settings", label: "Settings", icon: Settings },
  ],
];

function readCollapsed(): boolean {
  try {
    return window.localStorage.getItem(COLLAPSED_KEY) === "1";
  } catch {
    return false;
  }
}

function saveCollapsed(collapsed: boolean): void {
  try {
    window.localStorage.setItem(COLLAPSED_KEY, collapsed ? "1" : "0");
  } catch {
    // Private mode or storage turned off: the menu just opens next time
  }
}

/**
 * The menu of a field's pages, on the left of every /fields/{id} page.
 *
 * On a wide screen it can collapse to icons only. On a phone it is a row of
 * links above the page that scrolls sideways, and does not collapse.
 */
export default function FieldSidebar({ fieldId }: { fieldId: string }) {
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const base = `/fields/${encodeURIComponent(fieldId)}`;

  function toggle() {
    saveCollapsed(!collapsed);
    setCollapsed(!collapsed);
  }

  return (
    <aside
      aria-label="Field pages"
      className={cn(
        "shrink-0 border-b bg-sidebar text-sidebar-foreground md:border-r md:border-b-0",
        collapsed ? "md:w-14" : "md:w-52",
      )}
    >
      <nav className="flex gap-1 overflow-x-auto p-2 md:sticky md:top-0 md:flex-col md:overflow-visible">
        {GROUPS.map((group, index) => (
          <div
            key={index}
            className={cn(
              "flex gap-1 md:flex-col",
              index > 0 && "md:mt-4",
            )}
          >
            {group.map(({ to, label, icon: Icon, end }) => (
              <NavLink
                key={label}
                to={to ? `${base}/${to}` : base}
                end={end}
                title={collapsed ? label : undefined}
                aria-label={collapsed ? label : undefined}
                className={({ isActive }) =>
                  cn(
                    "flex h-8 shrink-0 items-center gap-2 rounded-md px-2 text-sm whitespace-nowrap text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
                    isActive &&
                      "bg-sidebar-accent font-medium text-sidebar-accent-foreground",
                    collapsed && "md:justify-center md:px-0",
                  )
                }
              >
                <Icon className="size-4 shrink-0" aria-hidden="true" />
                <span className={cn(collapsed && "md:sr-only")}>{label}</span>
              </NavLink>
            ))}
          </div>
        ))}

        <button
          type="button"
          onClick={toggle}
          aria-label={collapsed ? "Expand the menu" : "Collapse the menu"}
          title={collapsed ? "Expand the menu" : "Collapse the menu"}
          className={cn(
            "mt-4 hidden h-8 items-center gap-2 rounded-md px-2 text-sm text-muted-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground md:flex",
            collapsed && "md:justify-center md:px-0",
          )}
        >
          {collapsed ? (
            <PanelLeftOpen className="size-4 shrink-0" aria-hidden="true" />
          ) : (
            <>
              <PanelLeftClose className="size-4 shrink-0" aria-hidden="true" />
              Collapse
            </>
          )}
        </button>
      </nav>
    </aside>
  );
}
