"use client";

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

  // Signed-out visitors get the sign-in screen alone, with no application chrome.
  if (!user) return <AuthGate>{null}</AuthGate>;

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-7xl items-center justify-between px-4 sm:px-6">
          <Link href="/" className="flex items-center gap-2.5 font-semibold tracking-tight text-slate-900">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-blue-700 text-xs font-bold text-white">
              ET
            </span>
            <span className="text-sm sm:text-base">ENTC Timetable V2</span>
          </Link>

          <div className="flex items-center gap-3">
            <nav className="flex items-center gap-1" aria-label="Primary navigation">
              {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
                const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
                return (
                  <Link
                    key={href}
                    href={href}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${
                      active
                        ? "bg-blue-50 text-blue-700"
                        : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                    <span className="hidden md:inline">{label}</span>
                  </Link>
                );
              })}
            </nav>

            {user && (
              <button
                onClick={logout}
                title={`Signed in as ${user.username} (${user.role})`}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100"
              >
                <LogOut className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">{user.username}</span>
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
        <AuthGate>{children}</AuthGate>
      </main>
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
