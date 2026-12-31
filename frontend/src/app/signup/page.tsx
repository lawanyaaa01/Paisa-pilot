import type { Metadata } from "next";

import { AuthForm } from "@/components/AuthForm";

export const metadata: Metadata = { title: "Create a GoalGullak account" };

export default function SignupPage() {
  return <AuthForm mode="signup" />;
}
