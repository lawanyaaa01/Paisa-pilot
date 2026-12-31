import "./globals.css";

import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "GoalGullak",
  description: "Name a goal and a date. Gullu works out if your real spending gets you there.",
  icons: { apple: "/icon-192.png" },
};

export const viewport: Viewport = { themeColor: "#dcebca", viewportFit: "cover" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
