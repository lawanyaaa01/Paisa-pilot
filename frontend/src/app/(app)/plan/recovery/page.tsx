"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { Button, EmptyState, ErrorNote, Loading, PageTitle } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { CATEGORIES, STRATEGIES } from "@/lib/labels";
import { formatMoney, formatRounded } from "@/lib/money";
import { useChange, useRecoveryOptions } from "@/lib/queries";
import type { Category, RecoveryOption, RecoveryOptions, RecoveryStrategy } from "@/lib/types";

function isCategory(value: string | null): value is Category {
  return value !== null && value in CATEGORIES;
}

export default function RecoveryPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Recovery />
    </Suspense>
  );
}

function Recovery() {
  const requested = useSearchParams().get("category");
  const category = isCategory(requested) ? requested : null;
  const options = useRecoveryOptions(category);
  const router = useRouter();
  const apply = useChange(
    (strategy: RecoveryStrategy) =>
      api("/recovery-plans", { method: "POST", body: { strategy, category } }),
    () => router.replace("/plan"),
  );

  if (options.isPending) return <Loading />;
  if (options.error instanceof ApiError && options.error.code === "conflict") {
    return (
      <EmptyState
        title="Nothing to recover from"
        action={
          <Link href="/home" className="font-semibold underline underline-offset-4">
            Go to the dashboard
          </Link>
        }
      >
        This is back within its limit.
      </EmptyState>
    );
  }
  if (!options.data) return <ErrorNote error={options.error} />;

  const name = category ? CATEGORIES[category].label : "This month";
  return (
    <>
      <PageTitle>
        {name} is {formatMoney(options.data.overspend.amount_paise)} over
      </PageTitle>
      <p className="mb-5 text-lg">Pick one. You can undo it later in Plan.</p>
      <ErrorNote error={apply.error} />
      <ul className="mt-4 grid gap-4 sm:grid-cols-2">
        {options.data.options.map((option) => (
          <li key={option.strategy}>
            <OptionCard
              option={option}
              before={options.data.before}
              isBusy={apply.isPending && apply.variables === option.strategy}
              isDisabled={apply.isPending}
              onApply={() => apply.mutate(option.strategy)}
            />
          </li>
        ))}
      </ul>
    </>
  );
}

interface OptionCardProps {
  option: RecoveryOption;
  before: RecoveryOptions["before"];
  isBusy: boolean;
  isDisabled: boolean;
  onApply: () => void;
}

function OptionCard({ option, before, isBusy, isDisabled, onApply }: OptionCardProps) {
  const { label, summary } = STRATEGIES[option.strategy];
  if (!option.is_available || !option.after) {
    return (
      <div className="h-full rounded-sheet border border-dusk/40 p-5 text-dusk">
        <h2 className="text-xl">{label}</h2>
        <p className="mt-1">{option.unavailable_reason}</p>
      </div>
    );
  }

  const lessForGoals = before.goals_paise - option.after.goals_paise;
  return (
    <div className="flex h-full flex-col rounded-sheet bg-paper p-5">
      <h2 className="text-xl">{label}</h2>
      <p className="mt-1 text-dusk">{summary}</p>
      <dl className="my-4 space-y-1">
        <div className="flex justify-between gap-3">
          <dt>Daily limit now</dt>
          <dd>{formatRounded(before.daily_allowance_paise)}</dd>
        </div>
        <div className="flex justify-between gap-3 font-semibold">
          <dt>Daily limit after</dt>
          <dd>{formatRounded(option.after.daily_allowance_paise)}</dd>
        </div>
        {lessForGoals > 0 && (
          <div className="flex justify-between gap-3">
            <dt>Less for goals this month</dt>
            <dd>{formatRounded(lessForGoals)}</dd>
          </div>
        )}
      </dl>
      <Button className="mt-auto w-full" isBusy={isBusy} disabled={isDisabled} onClick={onApply}>
        Apply this plan
        <span className="sr-only">: {label}</span>
      </Button>
    </div>
  );
}
