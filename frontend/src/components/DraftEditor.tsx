"use client";

import { Trash2 } from "lucide-react";
import { useState } from "react";

import { api } from "@/lib/api";
import { today } from "@/lib/dates";
import { CATEGORY_OPTIONS, MOODS } from "@/lib/labels";
import { parseRupees, toRupeeInput } from "@/lib/money";
import { useChange } from "@/lib/queries";
import type { Category, ExpenseCreate, ExpenseDraft, Mood } from "@/lib/types";

import { Button, ErrorNote, MoneyField, SelectField, TextField } from "./ui";

const LOW_CONFIDENCE = 0.6;
const MOOD_OPTIONS = Object.keys(MOODS) as Mood[];

interface EditableDraft {
  /** Sent with the expense, so tapping Save twice never saves it twice. */
  reference: string;
  draft: ExpenseDraft;
  amountText: string;
  category: Category;
  spentOn: string;
}

function toEditable(draft: ExpenseDraft): EditableDraft {
  return {
    reference: crypto.randomUUID(),
    draft,
    amountText: draft.amount_paise ? toRupeeInput(draft.amount_paise) : "",
    category: draft.category,
    spentOn: draft.spent_on,
  };
}

interface DraftEditorProps {
  drafts: ExpenseDraft[];
  source: "text" | "voice" | "receipt";
  receiptId?: string;
  onSaved: (count: number) => void;
}

/** Shows what was understood. Nothing is saved until the person agrees. */
export function DraftEditor({ drafts, source, receiptId, onSaved }: DraftEditorProps) {
  const [rows, setRows] = useState(() => drafts.map(toEditable));
  const [mood, setMood] = useState<Mood | null>(null);

  const save = useChange(
    (expenses: ExpenseCreate[]) => api("/expense-batches", { method: "POST", body: { expenses } }),
    () => onSaved(rows.length),
  );

  const hasProblem = rows.some((row) => !parseRupees(row.amountText) || !row.spentOn);

  function changeRow(reference: string, change: Partial<EditableDraft>) {
    setRows((current) =>
      current.map((row) => (row.reference === reference ? { ...row, ...change } : row)),
    );
  }

  function saveAll() {
    save.mutate(
      rows.map((row) => ({
        amount_paise: parseRupees(row.amountText) ?? 0,
        category: row.category,
        suggested_category: row.draft.category,
        spent_on: row.spentOn,
        merchant: row.draft.merchant,
        note: row.draft.note,
        payment_method: row.draft.payment_method,
        mood,
        source,
        receipt_id: receiptId,
        client_reference: row.reference,
      })),
    );
  }

  if (rows.length === 0) return null;

  return (
    <div className="space-y-3">
      <ul className="space-y-3">
        {rows.map((row) => (
          <li key={row.reference} className="rounded-control bg-mint/50 p-3">
            <div className="mb-2 flex items-center justify-between gap-2">
              <p className="font-semibold">{row.draft.note ?? row.draft.merchant ?? "Expense"}</p>
              <button
                type="button"
                aria-label={`Remove ${row.draft.note ?? "expense"}`}
                onClick={() =>
                  setRows((current) => current.filter((item) => item.reference !== row.reference))
                }
                className="grid size-10 place-items-center rounded-full hover:bg-mint"
              >
                <Trash2 size={18} aria-hidden />
              </button>
            </div>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              <MoneyField
                label="Amount"
                value={row.amountText}
                onChange={(event) => changeRow(row.reference, { amountText: event.target.value })}
              />
              <SelectField
                label="Category"
                value={row.category}
                options={CATEGORY_OPTIONS}
                onChange={(category) => changeRow(row.reference, { category })}
              />
              <TextField
                className="col-span-2 sm:col-span-1"
                label="Day"
                type="date"
                max={today()}
                value={row.spentOn}
                onChange={(event) => changeRow(row.reference, { spentOn: event.target.value })}
              />
            </div>
            <DraftNote draft={row.draft} />
          </li>
        ))}
      </ul>

      <MoodPicker value={mood} onChange={setMood} />
      <ErrorNote error={save.error} />
      <Button
        look="action"
        className="w-full"
        onClick={saveAll}
        isBusy={save.isPending}
        disabled={hasProblem}
      >
        {rows.length === 1 ? "Save expense" : `Save ${rows.length} expenses`}
      </Button>
    </div>
  );
}

/** Says when an amount deserves a second look before saving. */
function DraftNote({ draft }: { draft: ExpenseDraft }) {
  const note = draft.is_usual_amount
    ? "You did not say how much, so this is what it usually costs you."
    : draft.amount_paise === null
      ? "How much was this?"
      : draft.confidence < LOW_CONFIDENCE
        ? "Not sure about this one. Please check it."
        : null;
  return note && <p className="mt-2 text-base text-dusk">{note}</p>;
}

interface MoodPickerProps {
  value: Mood | null;
  onChange: (mood: Mood | null) => void;
}

export function MoodPicker({ value, onChange }: MoodPickerProps) {
  return (
    <fieldset>
      <legend className="mb-1 font-medium">How did you feel? (optional)</legend>
      <div className="flex gap-2">
        {MOOD_OPTIONS.map((mood) => (
          <button
            key={mood}
            type="button"
            aria-pressed={value === mood}
            onClick={() => onChange(value === mood ? null : mood)}
            className="min-h-11 flex-1 rounded-control border border-dusk/40 px-1 text-base aria-pressed:border-jamun aria-pressed:bg-mint aria-pressed:font-semibold"
          >
            <span aria-hidden className="block text-xl leading-tight">
              {MOODS[mood].emoji}
            </span>
            {MOODS[mood].label}
          </button>
        ))}
      </div>
    </fieldset>
  );
}
