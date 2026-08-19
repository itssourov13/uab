import type { Metadata } from "next";
import "@/styles/globals.css";
import { AppShell } from "@/components/AppShell";
import { Providers } from "@/app/providers";

export const metadata: Metadata = {
  title: "UniversalAIBridge",
  description: "UniversalAIBridge Control Plane — operations console",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body>
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded focus:bg-accent focus:px-3 focus:py-2 focus:text-white"
        >
          Skip to content
        </a>
        <Providers>
          <AppShell>{children}</AppShell>
        </Providers>
      </body>
    </html>
  );
}
