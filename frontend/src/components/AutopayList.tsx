"use client";

import { type FormEvent, useState } from "react";

import { api } from "@/lib/api";
import { formatRelativeDay, today } from "@/lib/dates";
import { CATEGORY_OPTIONS, FREQUENCIES } from "@/lib/labels";
import { formatMoney, formatRounded, parseRupees, toRupeeInput } from "@/lib/money";
import { useAutopays, useChange } from "@/lib/queries";
import type { Autopay, Category, Frequency } from "@/lib/types";

import {
  Button,
  EmptyState,
  ErrorNote,
  Loading,
  MoneyField,
  SelectField,
  Sheet,
  TextField,
} from "./ui";

const FREQUENCY_OPTIONS = (Object.keys(FREQUENCIES) as Frequency[]).map((value) => ({
  value,
  label: FREQUENCIES[value],
}));

export function AutopayList() {
  const autopays = useAutopays();
  const [editing, setEditing] = useState<Autopay | "new" | null>(null);

  if (!autopays.data) {
    return autopays.error ? <ErrorNote error={autopays.error} /> : <Loading />;
  }

  const active = autopays.data
    .filter((autopay) => autopay.next_due_on !== null)
    .sort((first, second) => (first.next_due_on ?? "").localeCompare(second.next_due_on ?? ""));
  const monthlyTotal = active.reduce((sum, autopay) => sum + autopay.monthly_cost_paise, 0);

  return (
    <div className="space-y-4">
      {active.length === 0 ? (
        <EmptyState title="No autopays yet">
          Add rent, EMIs, SIPs and subscriptions. They are set aside before you spend.
        </EmptyState>
      ) : (
        <>
          <p className="text-lg">
            <strong>{formatRounded(monthlyTotal)}</strong> is locked in every month.
          </p>
          <ul className="divide-y divide-mint rounded-sheet bg-paper px-5">
            {active.map((autopay) => (
              <li key={autopay.id}>
                <AutopayRow autopay={autopay} onEdit={() => setEditing(autopay)} />
              </li>
            ))}
          </ul>
        </>
      )}
      <Button look="light" onClick={() => setEditing("new")}>
        Add autopay
      </Button>

      <Sheet
        title={editing === "new" ? "Add autopay" : "Edit autopay"}
        isOpen={editing !== null}
        onClose={() => setEditing(null)}
      >
        <AutopayForm autopay={editing === "new" ? null : editing} onDone={() => setEditing(null)} />
      </Sheet>
    </div>
  );
}

function AutopayRow({ autopay, onEdit }: { autopay: Autopay; onEdit: () => void }) {
  return (
    <button type="button" onClick={onEdit} className="block w-full py-4 text-left">
      <span className="flex justify-between gap-3">
        <span className="font-medium">{autopay.name}</span>
        <span className="text-lg font-semibold">{formatMoney(autopay.amount_paise)}</span>
      </span>
      <span className="block text-dusk">
        {autopay.next_due_on && formatRelativeDay(autopay.next_due_on)},{" "}
        {FREQUENCIES[autopay.frequency].toLowerCase()}
      </span>
      {autopay.flags.includes("price_increased") && (
        <span className="mt-1 block font-medium text-chilli">
          Went up from {formatMoney(autopay.previous_amount_paise ?? 0)}
        </span>
      )}
      {autopay.flags.includes("possibly_unused") && (
        <span className="mt-1 block font-medium text-chilli">Not used for over 45 days</span>
      )}
    </button>
  );
}

function AutopayForm({ autopay, onDone }: { autopay: Autopay | null; onDone: () => void }) {
  const [name, setName] = useState(autopay?.name ?? "");
  const [amount, setAmount] = useState(autopay ? toRupeeInput(autopay.amount_paise) : "");
  const [category, setCategory] = useState<Category>(autopay?.category ?? "bills");
  const [frequency, setFrequency] = useState<Frequency>(autopay?.frequency ?? "monthly");
  const [dueOn, setDueOn] = useState(autopay?.first_due_on ?? today());

  const save = useChange(() => {
    const body = {
      name,
      amount_paise: parseRupees(amount),
      category,
      frequency,
      first_due_on: dueOn,
    };
    return autopay
      ? api(`/autopays/${autopay.id}`, { method: "PATCH", body })
      : api("/autopays", { method: "POST", body: { ...body, last_used_on: today() } });
  }, onDone);
  const update = useChange(
    (body: { is_cancelled: true } | { last_used_on: string }) =>
      api(`/autopays/${autopay?.id}`, { method: "PATCH", body }),
    onDone,
  );

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate(undefined);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <TextField
        label="Name"
        value={name}
        maxLength={80}
        onChange={(event) => setName(event.target.value)}
        required
      />
      <div className="grid grid-cols-2 gap-3">
        <MoneyField
          label="Amount"
          value={amount}
          onChange={(event) => setAmount(event.target.value)}
          required
        />
        <SelectField
          label="How often"
          value={frequency}
          options={FREQUENCY_OPTIONS}
          onChange={setFrequency}
        />
        <TextField
          label={autopay ? "First due date" : "Next due date"}
          type="date"
          value={dueOn}
          onChange={(event) => setDueOn(event.target.value)}
          required
        />
        <SelectField
          label="Category"
          value={category}
          options={CATEGORY_OPTIONS}
          onChange={setCategory}
        />
      </div>
      <ErrorNote error={save.error ?? update.error} />
      <Button
        type="submit"
        className="w-full"
        isBusy={save.isPending}
        disabled={!parseRupees(amount)}
      >
        {autopay ? "Save changes" : "Add autopay"}
      </Button>
      {autopay && (
        <div className="flex gap-3">
          <Button
            look="quiet"
            className="flex-1"
            disabled={update.isPending}
            onClick={() => update.mutate({ last_used_on: today() })}
          >
            I used it today
          </Button>
          <Button
            look="danger"
            className="flex-1"
            disabled={update.isPending}
            onClick={() => update.mutate({ is_cancelled: true })}
          >
            I cancelled it
          </Button>
        </div>
      )}
    </form>
  );
}
