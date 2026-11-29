import type { Metadata } from "next";
import { Nav } from "@/components/Nav";
import "./globals.css";

export const metadata: Metadata = {
  title: "JobRadar",
  description: "Self-hosted job search copilot",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="font-sans antialiased">
        <div className="mx-auto flex min-h-screen max-w-7xl flex-col md:flex-row">
          <aside className="border-b border-border p-4 md:w-56 md:shrink-0 md:border-b-0 md:border-r">
            <div className="mb-4 text-lg font-bold">
              Job<span className="text-accent">Radar</span>
            </div>
            <Nav />
          </aside>
          <main className="min-w-0 flex-1 p-4 md:p-8">{children}</main>
        </div>
      </body>
    </html>
  );
}
