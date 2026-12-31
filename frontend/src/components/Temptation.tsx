"use client";

import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";

import { api } from "@/lib/api";
import { countDays, formatFullDay, formatLength } from "@/lib/dates";
import { formatRounded, parseRupees } from "@/lib/money";
import type { Simulation } from "@/lib/types";

import { Button, ErrorNote, MoneyField } from "./ui";

/** Shows the real price of an impulse: not rupees, but days of the goal. */
export function Temptation() {
  const [text, setText] = useState("");
  const paise = parseRupees(text);
  const check = useMutation({
    mutationFn: () =>
      api<Simulation>("/simulations", { method: "POST", body: { amount_paise: paise } }),
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    check.mutate();
  }

  return (
    <section className="rounded-sheet bg-haldi p-5 sm:p-6">
      <h2 className="text-2xl">Tempted by something?</h2>
      <form onSubmit={submit} className="mt-3 flex items-end gap-2">
        <MoneyField
          className="flex-1"
          label="What does it cost?"
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            check.reset();
          }}
        />
        <Button type="submit" isBusy={check.isPending} disabled={!paise}>
          Real price
        </Button>
      </form>
      <ErrorNote error={check.error} />
      {check.data && <RealPrice result={check.data} />}
    </section>
  );
}

function RealPrice({ result }: { result: Simulation }) {
  return (
    <div role="status" className="mt-4 space-y-1.5 text-lg leading-snug">
      {result.goal_delays.map((delay) => (
        <p key={delay.name} className="font-semibold">
          {delay.before && delay.after
            ? `${delay.name} moves back ${formatLength(countDays(delay.before, delay.after))}, to ${formatFullDay(delay.after)}.`
            : `${delay.name} could no longer be reached.`}
        </p>
      ))}
      <p>
        {result.verdict === "comfortable" && "It fits inside what is safe to spend today."}
        {result.verdict === "tight" &&
          `This month still works, with ${formatRounded(result.daily_allowance_after_paise)} a day after it.`}
        {result.verdict === "not_affordable" &&
          `This month would end ${formatRounded(result.shortfall_paise)} short.`}
      </p>
    </div>
  );
}
