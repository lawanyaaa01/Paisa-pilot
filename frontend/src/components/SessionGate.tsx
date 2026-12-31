"use client";

import { useRouter } from "next/navigation";
import { type ReactNode, useEffect } from "react";

import { useSession } from "@/lib/session";

import { CentredPage } from "./AuthForm";
import { Button, Loading } from "./ui";

/** Shows private pages only to people who are logged in. The API checks every request too. */
export function SessionGate({ children }: { children: ReactNode }) {
  const { status, problem, retry } = useSession();
  const router = useRouter();

  useEffect(() => {
    if (status === "signed-out") router.replace("/login");
  }, [status, router]);

  if (status === "signed-in") return children;
  if (status === "unreachable") {
    return (
      <CentredPage>
        <h1 className="text-2xl">Cannot connect</h1>
        <p className="mt-2 mb-5 text-dusk">{problem}</p>
        <Button onClick={retry}>Try again</Button>
      </CentredPage>
    );
  }
  return (
    <div className="grid min-h-dvh place-items-center">
      <Loading label="Getting ready. The first visit of the day can take a minute" />
    </div>
  );
}
