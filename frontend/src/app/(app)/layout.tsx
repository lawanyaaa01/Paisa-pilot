import type { ReactNode } from "react";

import { AppShell } from "@/components/AppShell";
import { SessionGate } from "@/components/SessionGate";

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <SessionGate>
      <AppShell>{children}</AppShell>
    </SessionGate>
  );
}
