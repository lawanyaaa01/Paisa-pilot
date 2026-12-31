"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from "react";

import { api, messageFrom, renewSession, setAccessToken, setSessionEndedHandler } from "./api";

type Status = "loading" | "signed-in" | "signed-out" | "unreachable";

interface Session {
  status: Status;
  problem: string | null;
  signIn: (accessToken: string) => void;
  signOut: () => Promise<void>;
  retry: () => void;
}

const SessionContext = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>("loading");
  const [problem, setProblem] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const queryClient = useQueryClient();
  const router = useRouter();

  useEffect(() => {
    let isCurrent = true;
    renewSession()
      .then((isSignedIn) => {
        if (isCurrent) setStatus(isSignedIn ? "signed-in" : "signed-out");
      })
      .catch((error: unknown) => {
        if (!isCurrent) return;
        setProblem(messageFrom(error));
        setStatus("unreachable");
      });
    return () => {
      isCurrent = false;
    };
  }, [attempt]);

  useEffect(() => setSessionEndedHandler(() => setStatus("signed-out")), []);

  const signIn = useCallback((accessToken: string) => {
    setAccessToken(accessToken);
    setStatus("signed-in");
  }, []);

  const signOut = useCallback(async () => {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    setAccessToken(null);
    queryClient.clear();
    setStatus("signed-out");
    router.replace("/login");
  }, [queryClient, router]);

  const retry = useCallback(() => {
    setStatus("loading");
    setAttempt((previous) => previous + 1);
  }, []);

  return (
    <SessionContext value={{ status, problem, signIn, signOut, retry }}>{children}</SessionContext>
  );
}

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession must be used inside SessionProvider");
  return session;
}
