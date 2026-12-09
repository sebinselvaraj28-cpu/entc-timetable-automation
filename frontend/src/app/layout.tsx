import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ENTC Smart Timetable Automation System",
  description:
    "KJEI Trinity Academy of Engineering E&TC Departmental Timetable Generation, Validation & Adaptive Rescheduling",
  icons: {
    icon: "/icon.png",
    apple: "/trinity-logo.png",
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-slate-50 text-slate-900 antialiased">{children}</body>
    </html>
  );
}
