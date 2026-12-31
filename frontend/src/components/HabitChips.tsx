"use client";

import { Plus } from "lucide-react";

import { api } from "@/lib/api";
import { today } from "@/lib/dates";
import { formatMoney } from "@/lib/money";
import { useChange } from "@/lib/queries";
import type { Expense, Habit } from "@/lib/types";

import { ErrorNote } from "./ui";

const CHIPS_SHOWN = 5;

/** The things this person buys without thinking, one tap each. */
export function HabitChips({ habits }: { habits: Habit[] }) {
  const add = useChange((habit: Habit) =>
    api<Expense>("/expenses", {
      method: "POST",
      body: {
        amount_paise: habit.usual_paise,
        category: habit.category,
        note: habit.label,
        spent_on: today(),
        client_reference: crypto.randomUUID(),
      },
    }),
  );
  const undo = useChange(
    (id: string) => api(`/expenses/${id}`, { method: "DELETE" }),
    () => add.reset(),
  );
  if (habits.length === 0) return null;

  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">Had one today?</span>
        {habits.slice(0, CHIPS_SHOWN).map((habit) => (
          <button
            key={`${habit.label}${habit.category}`}
            type="button"
            disabled={add.isPending}
            onClick={() => add.mutate(habit)}
            className="inline-flex min-h-10 items-center gap-1 rounded-full bg-paper px-4 font-medium hover:bg-paper/60 disabled:opacity-60"
          >
            <Plus size={16} aria-hidden />
            {habit.label} {formatMoney(habit.usual_paise)}
          </button>
        ))}
      </div>
      {add.data && (
        <p role="status" className="mt-2">
          Added {add.data.note} for {formatMoney(add.data.amount_paise)}.{" "}
          <button
            type="button"
            onClick={() => add.data && undo.mutate(add.data.id)}
            className="font-semibold underline underline-offset-4"
          >
            Undo
          </button>
        </p>
      )}
      <ErrorNote error={add.error ?? undo.error} />
    </div>
  );
}
