"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useState } from "react";

import { api } from "@/lib/api";
import { useSession } from "@/lib/session";

import { Button, ErrorNote, TextField } from "./ui";

const MIN_PASSWORD_LENGTH = 10;

interface AuthFormProps {
  mode: "login" | "signup";
}

export function AuthForm({ mode }: AuthFormProps) {
  const isSignup = mode === "signup";
  const router = useRouter();
  const session = useSession();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  const submit = useMutation({
    mutationFn: () =>
      api<{ access_token: string }>(isSignup ? "/auth/register" : "/auth/login", {
        method: "POST",
        body: isSignup ? { display_name: name, email, password } : { email, password },
      }),
    onSuccess: ({ access_token: accessToken }) => {
      session.signIn(accessToken);
      router.replace("/home");
    },
  });

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    submit.mutate();
  }

  return (
    <CentredPage>
      <h1 className="mb-6 text-3xl">{isSignup ? "Create account" : "Log in"}</h1>
      <form onSubmit={handleSubmit} className="space-y-4">
        {isSignup && (
          <TextField
            label="Your name"
            autoComplete="given-name"
            maxLength={60}
            value={name}
            onChange={(event) => setName(event.target.value)}
            required
          />
        )}
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          required
        />
        <TextField
          label="Password"
          type="password"
          autoComplete={isSignup ? "new-password" : "current-password"}
          hint={isSignup ? `At least ${MIN_PASSWORD_LENGTH} characters` : undefined}
          minLength={isSignup ? MIN_PASSWORD_LENGTH : undefined}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          required
        />
        <ErrorNote error={submit.error} />
        <Button type="submit" className="w-full" isBusy={submit.isPending}>
          {isSignup ? "Create account" : "Log in"}
        </Button>
      </form>
      <p className="mt-5">
        {isSignup ? "Already have an account? " : "New here? "}
        <Link
          href={isSignup ? "/login" : "/signup"}
          className="font-semibold underline underline-offset-4"
        >
          {isSignup ? "Log in" : "Create account"}
        </Link>
      </p>
    </CentredPage>
  );
}

export function CentredPage({ children }: { children: ReactNode }) {
  return (
    <main className="grid min-h-dvh place-items-center px-4 py-10">
      <div className="w-full max-w-md rounded-sheet bg-paper p-6 sm:p-8">{children}</div>
    </main>
  );
}
