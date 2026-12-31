"use client";

import { type FormEvent, useState } from "react";

import { api } from "@/lib/api";
import { parseRupees, toRupeeInput } from "@/lib/money";
import { useChange } from "@/lib/queries";

import { Button, ErrorNote, MoneyField } from "./ui";

interface IncomeFormProps {
  income?: number | null;
  onSaved?: () => void;
}

export function IncomeForm({ income, onSaved }: IncomeFormProps) {
  const [text, setText] = useState(income ? toRupeeInput(income) : "");
  const paise = parseRupees(text);
  const save = useChange(
    () => api("/users/me", { method: "PATCH", body: { monthly_income_paise: paise } }),
    onSaved,
  );

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate(undefined);
  }

  return (
    <form onSubmit={submit} className="space-y-3">
      <div className="flex items-end gap-2">
        <MoneyField
          className="flex-1"
          label="What comes in each month"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <Button type="submit" look="action" isBusy={save.isPending} disabled={!paise}>
          Save
        </Button>
      </div>
      <ErrorNote error={save.error} />
    </form>
  );
}
