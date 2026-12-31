"use client";

import { type FormEvent, useState } from "react";

import { api } from "@/lib/api";
import { today } from "@/lib/dates";
import { CATEGORY_OPTIONS } from "@/lib/labels";
import { parseRupees, toRupeeInput } from "@/lib/money";
import { useChange, useSummary } from "@/lib/queries";
import type { Category, Expense, Mood } from "@/lib/types";

import { MoodPicker } from "./DraftEditor";
import { Button, ErrorNote, MoneyField, SelectField, Sheet, TextField } from "./ui";

const NO_EVENT = "";

interface ExpenseSheetProps {
  /** Edit this expense, or add a new one when it is null. */
  expense: Expense | null;
  /** The day a new expense starts on. Today when left out. */
  day?: string;
  isOpen: boolean;
  onClose: () => void;
}

export function ExpenseSheet({ expense, day, isOpen, onClose }: ExpenseSheetProps) {
  return (
    <Sheet title={expense ? "Edit expense" : "Add expense"} isOpen={isOpen} onClose={onClose}>
      <ExpenseForm expense={expense} day={day} onDone={onClose} />
    </Sheet>
  );
}

interface ExpenseFormProps {
  expense: Expense | null;
  day?: string;
  onDone: () => void;
}

function ExpenseForm({ expense, day, onDone }: ExpenseFormProps) {
  const summary = useSummary();
  const [reference] = useState(() => crypto.randomUUID());
  const [amountText, setAmountText] = useState(expense ? toRupeeInput(expense.amount_paise) : "");
  const [category, setCategory] = useState<Category>(expense?.category ?? "food");
  const [spentOn, setSpentOn] = useState(expense?.spent_on ?? day ?? today());
  const [note, setNote] = useState(expense?.note ?? "");
  const [mood, setMood] = useState<Mood | null>(expense?.mood ?? null);
  const [eventId, setEventId] = useState(expense?.event_id ?? NO_EVENT);

  const save = useChange(() => {
    const fields = {
      amount_paise: parseRupees(amountText) ?? 0,
      category,
      spent_on: spentOn,
      note: note.trim() || null,
      mood,
      event_id: eventId || null,
    };
    return expense
      ? api(`/expenses/${expense.id}`, { method: "PATCH", body: fields })
      : api("/expenses", { method: "POST", body: { ...fields, client_reference: reference } });
  }, onDone);
  const remove = useChange(() => api(`/expenses/${expense?.id}`, { method: "DELETE" }), onDone);

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate(undefined);
  }

  const events = summary.data?.status.events ?? [];

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid grid-cols-2 gap-3">
        <MoneyField
          label="Amount"
          value={amountText}
          onChange={(event) => setAmountText(event.target.value)}
          required
        />
        <SelectField
          label="Category"
          value={category}
          options={CATEGORY_OPTIONS}
          onChange={setCategory}
        />
      </div>
      <TextField
        label="What was it?"
        value={note}
        maxLength={200}
        onChange={(event) => setNote(event.target.value)}
      />
      <TextField
        label="Date"
        type="date"
        value={spentOn}
        max={today()}
        onChange={(event) => setSpentOn(event.target.value)}
        required
      />
      {events.length > 0 && (
        <SelectField
          label="Part of an event?"
          value={eventId}
          options={[
            { value: NO_EVENT, label: "No" },
            ...events.map((event) => ({ value: event.id, label: event.name })),
          ]}
          onChange={setEventId}
        />
      )}
      <MoodPicker value={mood} onChange={setMood} />
      <ErrorNote error={save.error ?? remove.error} />
      <div className="flex gap-3">
        <Button
          type="submit"
          className="flex-1"
          isBusy={save.isPending}
          disabled={!parseRupees(amountText)}
        >
          {expense ? "Save changes" : "Save expense"}
        </Button>
        {expense && (
          <Button look="danger" isBusy={remove.isPending} onClick={() => remove.mutate(undefined)}>
            Delete
          </Button>
        )}
      </div>
    </form>
  );
}
