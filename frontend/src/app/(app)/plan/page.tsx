"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { AutopayList } from "@/components/AutopayList";
import { BudgetList } from "@/components/BudgetList";
import { EventList } from "@/components/EventList";
import { IncomeForm } from "@/components/IncomeForm";
import { EmptyState, Loading, PageTitle, Tabs } from "@/components/ui";
import { useUser } from "@/lib/queries";

const SECTIONS = [
  { value: "autopays", label: "Autopays" },
  { value: "events", label: "Events" },
  { value: "budgets", label: "Limits" },
] as const;

type Section = (typeof SECTIONS)[number]["value"];

export default function PlanPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Plan />
    </Suspense>
  );
}

function Plan() {
  const router = useRouter();
  const user = useUser();
  const requested = useSearchParams().get("section");
  const section: Section =
    SECTIONS.find((option) => option.value === requested)?.value ?? "autopays";

  return (
    <div className="mx-auto max-w-3xl">
      <PageTitle>Plan</PageTitle>
      <p className="mb-4 text-lg">
        Everything here is taken into account before Gullu promises you a goal date.
      </p>
      <div className="mb-5">
        <Tabs
          label="Plan section"
          value={section}
          options={SECTIONS}
          onChange={(next) => router.replace(`/plan?section=${next}`)}
        />
      </div>
      {section === "autopays" && <AutopayList />}
      {section !== "autopays" && user.data?.monthly_income_paise === null && (
        <EmptyState title="First, what comes in?" action={<IncomeForm />}>
          Limits and events are measured against your monthly income.
        </EmptyState>
      )}
      {section === "events" && user.data?.monthly_income_paise !== null && <EventList />}
      {section === "budgets" && user.data?.monthly_income_paise !== null && <BudgetList />}
    </div>
  );
}
