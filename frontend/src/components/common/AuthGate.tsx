"use client";

import { useState } from "react";
import { useAuth } from "@/lib/auth";

export function AuthGate({ children }: { children: React.ReactNode }) {
  const { user, loading, login } = useAuth();
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  if (loading) {
    return (
      <div className="flex min-h-[50vh] items-center justify-center">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-blue-600 border-t-transparent" />
      </div>
    );
  }

  if (!user) {
    const handleSubmit = async (e: React.FormEvent) => {
      e.preventDefault();
      setError("");
      setSubmitting(true);
      try {
        await login(username, password);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Sign in failed");
      } finally {
        setSubmitting(false);
      }
    };

    return (
      <main className="flex min-h-screen items-center justify-center bg-linear-to-b from-blue-950 to-blue-900 px-4 py-8">
        <div className="w-full max-w-md rounded-2xl border-t-4 border-amber-500 bg-white p-8 shadow-xl">
        <div className="mb-6 text-center">
          <img src="/trinity-logo.png" alt="KJEI Trinity Academy of Engineering logo" width={350} height={522} className="mx-auto mb-4 h-28 w-auto" />
          <p className="font-serif text-lg font-bold text-blue-950">KJEI&apos;s Trinity Academy of Engineering, Pune</p>
          <p className="mt-1 text-sm text-slate-600">Department of Electronics and Telecommunication Engineering</p>
          <h1 className="mt-4 text-xl font-semibold text-slate-900">ENTC Timetable Automation</h1>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          <div>
            <label htmlFor="username" className="mb-1 block text-xs font-medium text-slate-700">Username</label>
            <input
              id="username" autoComplete="username"
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              required
            />
          </div>
          <div>
            <label htmlFor="password" className="mb-1 block text-xs font-medium text-slate-700">Password</label>
            <input
              id="password" autoComplete="current-password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              required
            />
          </div>
          {error && <p className="rounded-md bg-red-50 px-3 py-2 text-xs text-red-700">{error}</p>}
          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-lg bg-blue-700 px-4 py-2 text-sm font-medium text-white hover:bg-blue-800 disabled:opacity-60"
          >
            {submitting ? "Signing in..." : "Sign In"}
          </button>
        </form>
        </div>
      </main>
    );
  }

  return <>{children}</>;
}
