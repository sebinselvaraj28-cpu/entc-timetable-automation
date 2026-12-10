"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { CalendarDays, SlidersHorizontal, Sparkles, FileSpreadsheet, Settings, LogOut } from "lucide-react";
import { AuthProvider, useAuth } from "@/lib/auth";
import { AuthGate } from "@/components/common/AuthGate";

const NAV_ITEMS = [
  { href: "/", label: "Timetable", icon: CalendarDays },
  { href: "/setup", label: "Setup", icon: SlidersHorizontal },
  { href: "/generate", label: "Generate", icon: Sparkles },
  { href: "/export", label: "Export", icon: FileSpreadsheet },
  { href: "/settings", label: "Settings", icon: Settings },
] as const;

function ShellInner({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(true);

  // Signed-out visitors get the sign-in screen alone, with no application chrome.
  if (!user) return <AuthGate>{null}</AuthGate>;

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      <aside className={`sticky top-0 flex h-screen shrink-0 flex-col bg-blue-950 text-white transition-[width] ${open ? "w-56" : "w-16"}`}>
        <div className="flex items-center gap-2 p-3">
          <img src="/trinity-logo.png" alt="Trinity logo" className="h-11 w-auto rounded bg-white p-0.5" />
          {open && <span className="font-serif text-sm font-bold">ENTC Timetable</span>}
        </div>
        <nav className="flex-1 space-y-1 px-2" aria-label="Primary navigation">
          {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
            const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
            return (
              <Link key={href} href={href} title={label} aria-label={label} aria-current={active ? "page" : undefined}
                className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium ${active ? "bg-amber-500 text-blue-950" : "text-blue-100 hover:bg-blue-900"}`}>
                <Icon className="h-4 w-4 shrink-0" />
                {open && label}
              </Link>
            );
          })}
        </nav>
        <button onClick={() => setOpen(!open)} aria-expanded={open} className="px-4 py-2 text-left text-xs text-blue-200">
          {open ? "Collapse" : "Open"}
        </button>
        <button onClick={logout} aria-label="Sign out" className="flex items-center gap-3 border-t border-blue-900 px-5 py-3 text-sm text-blue-100">
          <LogOut className="h-4 w-4" />
          {open && "Sign out"}
        </button>
      </aside>
      <main className="min-w-0 flex-1 px-4 py-6 sm:px-8">{children}</main>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <AuthProvider>
      <ShellInner>{children}</ShellInner>
    </AuthProvider>
  );
}
