"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";

import { api } from "@/lib/api";
import { countDays, formatFullDay, formatLength } from "@/lib/dates";
import { VERDICTS } from "@/lib/labels";
import { formatMoney, formatRounded, parseRupees, toRupeeInput } from "@/lib/money";
import { useChange } from "@/lib/queries";
import type { Goal } from "@/lib/types";

import { GoalGraph } from "./GoalGraph";
import { Button, ErrorNote, MoneyField, Sheet } from "./ui";

const TONES = {
  good: "bg-leaf text-paper",
  close: "bg-haldi text-jamun",
  bad: "bg-rani text-paper",
  calm: "bg-mint-deep text-jamun",
} as const;

export function VerdictBadge({ goal }: { goal: Goal }) {
  const { label, tone } = VERDICTS[goal.verdict];
  return (
    <span
      className={`inline-block shrink-0 rounded-full px-3 py-1 text-base font-semibold ${TONES[tone]}`}
    >
      {label}
    </span>
  );
}

/** One plain sentence about where this goal is heading. */
export function describeHeading(goal: Goal): string {
  if (goal.is_reached) return "All of it is saved. Go and enjoy it.";
  if (goal.is_paused) return "Paused, so no money is going to it.";
  if (goal.verdict === "needs_income") return "Add your income to see if this date works.";
  if (goal.expected_on === null)
    return "If you go on like this, you never get there: nothing is left over to save.";
  const lateBy = countDays(goal.target_date, goal.expected_on);
  const arrival = `If you go on like this, you get there on ${formatFullDay(goal.expected_on)}`;
  if (lateBy > 0) return `${arrival}. That is ${formatLength(lateBy)} late.`;
  return lateBy === 0 ? `${arrival}, right on time.` : `${arrival}, ${formatLength(-lateBy)} early.`;
}

export function GoalCard({ goal, today }: { goal: Goal; today: string }) {
  const [isAdding, setIsAdding] = useState(false);
  const isStuck = goal.verdict === "short" || goal.verdict === "nothing_to_save";
  const hasGraph = !goal.is_reached && !goal.is_paused && goal.verdict !== "needs_income";

  return (
    <article className="flex h-full flex-col rounded-sheet bg-paper p-5 sm:p-6">
      <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div>
          <h3 className="text-2xl">{goal.name}</h3>
          <p className="text-dusk">
            {formatMoney(goal.target_paise)} by {formatFullDay(goal.target_date)}
          </p>
        </div>
        <VerdictBadge goal={goal} />
      </header>

      <p className="mt-3 text-lg leading-snug font-medium">{describeHeading(goal)}</p>

      {hasGraph && (
        <div className="mt-3">
          <GoalGraph goal={goal} today={today} />
        </div>
      )}
      {goal.note_to_future_self && (
        <p className="mt-3 rounded-control bg-mint p-3">
          Your note: “{goal.note_to_future_self}”
        </p>
      )}

      <dl className="mt-4 grid grid-cols-3 gap-3 border-t border-mint-deep pt-4">
        <Fact label="Saved">{formatRounded(goal.saved_paise)}</Fact>
        <Fact label="Needs a month">{formatRounded(goal.needed_monthly_paise)}</Fact>
        <Fact label="Gets a month">{formatRounded(goal.share_paise)}</Fact>
      </dl>

      <div className="mt-auto flex flex-wrap gap-2 pt-5">
        <Link
          href={`/goals/${goal.id}`}
          className={`inline-flex min-h-11 items-center rounded-control px-4 font-semibold ${
            isStuck ? "bg-rani text-paper hover:bg-rani/90" : "bg-mint text-jamun hover:bg-mint-deep"
          }`}
        >
          {isStuck ? "See 3 ways forward" : "Open plan"}
          <span className="sr-only"> for {goal.name}</span>
        </Link>
        {!goal.is_reached && (
          <Button look="action" onClick={() => setIsAdding(true)}>
            Add money
          </Button>
        )}
      </div>

      <Sheet title={`Add to ${goal.name}`} isOpen={isAdding} onClose={() => setIsAdding(false)}>
        <ContributionForm goal={goal} onDone={() => setIsAdding(false)} />
      </Sheet>
    </article>
  );
}

function Fact({ label, children }: { label: string; children: string }) {
  return (
    <div>
      <dt className="text-base leading-tight text-dusk">{label}</dt>
      <dd className="text-lg font-bold">{children}</dd>
    </div>
  );
}

export function ContributionForm({ goal, onDone }: { goal: Goal; onDone: () => void }) {
  const stillToAdd = Math.max(0, goal.share_paise - goal.contributed_this_month_paise);
  const suggested = Math.floor(stillToAdd / 100) * 100;
  const [text, setText] = useState(suggested > 0 ? toRupeeInput(suggested) : "");
  const paise = parseRupees(text);
  const add = useChange(
    () =>
      api(`/goals/${goal.id}/contributions`, { method: "POST", body: { amount_paise: paise } }),
    onDone,
  );

  function submit(event: FormEvent) {
    event.preventDefault();
    add.mutate(undefined);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <MoneyField
        label="How much did you put aside?"
        hint={suggested > 0 ? "Filled in with what is left of this month’s share" : undefined}
        value={text}
        onChange={(event) => setText(event.target.value)}
        required
      />
      <ErrorNote error={add.error} />
      <Button type="submit" className="w-full" isBusy={add.isPending} disabled={!paise}>
        Add to {goal.name}
      </Button>
    </form>
  );
}
