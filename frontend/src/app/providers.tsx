"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";

import { ApiError } from "@/lib/api";
import { SessionProvider } from "@/lib/session";

const MAX_RETRIES = 2;

/** Retry only what might pass next time. A 404 or 409 will not. */
function shouldRetry(failureCount: number, error: Error): boolean {
  const isTemporary = error instanceof ApiError && (error.status === 0 || error.status >= 500);
  return isTemporary && failureCount < MAX_RETRIES;
}

export function Providers({ children }: { children: ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({ defaultOptions: { queries: { retry: shouldRetry, staleTime: 30_000 } } }),
  );
  return (
    <QueryClientProvider client={queryClient}>
      <SessionProvider>{children}</SessionProvider>
    </QueryClientProvider>
  );
}
