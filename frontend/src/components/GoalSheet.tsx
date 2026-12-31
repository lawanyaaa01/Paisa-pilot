"use client";

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { api } from "@/lib/api";
import { addDays, addMonths, countDays, endOfMonth, formatFullDay, formatLength, today } from "@/lib/dates";
import { formatRounded, parseRupees, toRupeeInput } from "@/lib/money";
import { useChange } from "@/lib/queries";
import type { Goal, GoalDraft, GoalPreview } from "@/lib/types";

import { Gullu, type GulluMood, SpeechBubble } from "./Gullu";
import { IncomeForm } from "./IncomeForm";
import { Button, ErrorNote, MoneyField, Sheet, TextField } from "./ui";

const DATE_SHORTCUTS = [
  { label: "3 months", months: 3 },
  { label: "6 months", months: 6 },
  { label: "1 year", months: 12 },
  { label: "3 years", months: 36 },
] as const;
const TYPING_PAUSE_MS = 400;

interface GoalSheetProps {
  /** Something the person already said, so they do not have to type it again. */
  draft: GoalDraft | null;
  isOpen: boolean;
  onClose: () => void;
}

export function GoalSheet({ draft, isOpen, onClose }: GoalSheetProps) {
  return (
    <Sheet title="What are we saving for?" isOpen={isOpen} onClose={onClose}>
      <GoalForm draft={draft} onDone={onClose} />
    </Sheet>
  );
}

function GoalForm({ draft, onDone }: { draft: GoalDraft | null; onDone: () => void }) {
  const router = useRouter();
  const [name, setName] = useState(draft?.name ?? "");
  const [amount, setAmount] = useState(draft?.target_paise ? toRupeeInput(draft.target_paise) : "");
  const [date, setDate] = useState(draft?.target_date ?? "");
  const [saved, setSaved] = useState("");
  const [note, setNote] = useState("");

  const targetPaise = parseRupees(amount);
  const savedPaise = parseRupees(saved || "0");
  const isComplete = Boolean(name.trim() && targetPaise && date > today() && savedPaise !== null);
  const check = useCheckedGoal(targetPaise, date, savedPaise);

  const save = useChange(
    () =>
      api<Goal>("/goals", {
        method: "POST",
        body: {
          name: name.trim(),
          target_paise: targetPaise,
          target_date: date,
          saved_paise: savedPaise ?? 0,
          note_to_future_self: note.trim() || null,
        },
      }),
    (goal) => {
      onDone();
      if (goal.verdict === "short" || goal.verdict === "nothing_to_save") {
        router.push(`/goals/${goal.id}`);
      }
    },
  );

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate(undefined);
  }

  return (
    <div className="space-y-5">
      <form id="goal" onSubmit={submit} className="space-y-4">
        <TextField
          label="I want"
          placeholder="Car, Goa trip, new laptop"
          value={name}
          maxLength={80}
          onChange={(event) => setName(event.target.value)}
          required
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <MoneyField
            label="It costs"
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
            required
          />
          <TextField
            label="I want it by"
            type="date"
            min={addDays(today(), 1)}
            value={date}
            onChange={(event) => setDate(event.target.value)}
            required
          />
        </div>
        <div className="flex flex-wrap gap-2">
          {DATE_SHORTCUTS.map(({ label, months }) => {
            const day = endOfMonth(addMonths(today(), months));
            return (
              <button
                key={months}
                type="button"
                aria-pressed={date === day}
                onClick={() => setDate(day)}
                className="min-h-10 rounded-full bg-mint px-4 font-medium hover:bg-mint-deep aria-pressed:bg-jamun aria-pressed:text-paper"
              >
                In {label}
              </button>
            );
          })}
        </div>
        <details>
          <summary className="font-medium underline underline-offset-4">
            Already saved some, or want to leave yourself a note?
          </summary>
          <div className="mt-3 space-y-4">
            <MoneyField
              label="Already saved"
              value={saved}
              onChange={(event) => setSaved(event.target.value)}
            />
            <TextField
              label="A note to future you"
              hint="Hidden until you reach the goal"
              value={note}
              maxLength={500}
              onChange={(event) => setNote(event.target.value)}
            />
          </div>
        </details>
      </form>

      <LiveVerdict preview={check.data} isChecking={check.isFetching} targetDate={date} />
      <ErrorNote error={save.error} />
      <Button
        type="submit"
        form="goal"
        className="w-full"
        isBusy={save.isPending}
        disabled={!isComplete}
      >
        Save this goal
      </Button>
    </div>
  );
}

/** Asks the planner as the person types, but only after they pause. */
function useCheckedGoal(targetPaise: number | null, date: string, savedPaise: number | null) {
  const isReady = Boolean(targetPaise) && date > today() && savedPaise !== null;
  const wanted = JSON.stringify({
    target_paise: targetPaise,
    target_date: date,
    saved_paise: savedPaise,
  });
  const [settled, setSettled] = useState(wanted);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(wanted), TYPING_PAUSE_MS);
    return () => clearTimeout(timer);
  }, [wanted]);

  return useQuery({
    queryKey: ["goal-preview", settled],
    queryFn: () =>
      api<GoalPreview>("/goal-previews", { method: "POST", body: JSON.parse(settled) }),
    enabled: isReady && settled === wanted,
    placeholderData: (previous) => (isReady ? previous : undefined),
  });
}

interface LiveVerdictProps {
  preview: GoalPreview | undefined;
  isChecking: boolean;
  targetDate: string;
}

function LiveVerdict({ preview, isChecking, targetDate }: LiveVerdictProps) {
  if (!preview) {
    return (
      <Says mood={isChecking ? "thinking" : "curious"}>
        Just those three things. I look at your real spending, your bills and your other goals to
        see if it works.
      </Says>
    );
  }
  if (preview.verdict === "needs_income") {
    return (
      <Says mood="curious">
        <p className="mb-3">I need one more number to check this.</p>
        <IncomeForm />
      </Says>
    );
  }
  const guess = preview.is_rough_guess && (
    <p className="mt-2 text-base text-dusk">
      I do not know your spending yet, so I am guessing you can save{" "}
      {formatRounded(preview.saving_monthly_paise)} a month. A few days of spends will fix that.
    </p>
  );
  if (preview.verdict === "nothing_to_save") {
    return (
      <Says mood="worried">
        Right now nothing is left over at the end of a month. Save the goal and I will show you
        where the money for it could come from.
        {guess}
      </Says>
    );
  }
  if (preview.verdict === "short") {
    const lateBy = preview.expected_on ? countDays(targetDate, preview.expected_on) : null;
    return (
      <Says mood="worried">
        <strong>Not by {formatFullDay(targetDate)}.</strong>{" "}
        {preview.expected_on && lateBy !== null
          ? `You would get there on ${formatFullDay(preview.expected_on)}, ${formatLength(lateBy)} late. `
          : "At this pace it would take a lifetime. "}
        It is {formatRounded(preview.gap_monthly_paise)} a month short. Save it and I will show you
        three ways forward.
        {guess}
      </Says>
    );
  }
  return (
    <Says mood="cheering">
      <strong>Yes, you can do this!</strong> Put aside{" "}
      {formatRounded(preview.needed_monthly_paise)} a month.
      {preview.verdict === "tight" && " It is tight, so one bad month would push it back."}
      {guess}
    </Says>
  );
}

function Says({ mood, children }: { mood: GulluMood; children: React.ReactNode }) {
  return (
    <div className="flex items-start gap-3" aria-live="polite">
      <Gullu mood={mood} className="mt-2 w-20" />
      <SpeechBubble className="flex-1 bg-mint [&>span]:hidden">{children}</SpeechBubble>
    </div>
  );
}
