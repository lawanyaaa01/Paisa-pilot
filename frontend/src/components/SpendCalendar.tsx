"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";

import {
  addMonths,
  daysBetween,
  endOfMonth,
  formatDay,
  formatMonth,
  startOfMonth,
  startOfWeek,
  today,
} from "@/lib/dates";
import { formatMoney } from "@/lib/money";
import { useDailyTotals } from "@/lib/queries";

import { ErrorNote } from "./ui";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

const compactAmount = new Intl.NumberFormat("en-IN", {
  notation: "compact",
  maximumFractionDigits: 1,
});

interface SpendCalendarProps {
  selectedDay: string;
  onSelect: (day: string) => void;
}

export function SpendCalendar({ selectedDay, onSelect }: SpendCalendarProps) {
  const [month, setMonth] = useState(() => startOfMonth(selectedDay));
  const lastDay = endOfMonth(month);
  const totals = useDailyTotals(month, lastDay);
  const amounts = new Map(totals.data?.map((total) => [total.day, total.amount_paise]));

  // Blank cells push the 1st under the right weekday.
  const blankCount = daysBetween(startOfWeek(month), month).length - 1;
  const isCurrentMonth = month === startOfMonth(today());

  return (
    <section className="rounded-sheet bg-paper p-4">
      <header className="mb-3 flex items-center justify-between">
        <button
          type="button"
          aria-label="Previous month"
          onClick={() => setMonth(addMonths(month, -1))}
          className="grid size-11 place-items-center rounded-full hover:bg-mint/60"
        >
          <ChevronLeft aria-hidden />
        </button>
        <h2 className="text-xl">{formatMonth(month)}</h2>
        <button
          type="button"
          aria-label="Next month"
          disabled={isCurrentMonth}
          onClick={() => setMonth(addMonths(month, 1))}
          className="grid size-11 place-items-center rounded-full hover:bg-mint/60 disabled:opacity-30"
        >
          <ChevronRight aria-hidden />
        </button>
      </header>
      <ErrorNote error={totals.error} />
      <div className="grid grid-cols-7 gap-1 text-center">
        {WEEKDAYS.map((weekday) => (
          <span key={weekday} className="text-base text-dusk">
            {weekday}
          </span>
        ))}
        {Array.from({ length: blankCount }, (_, index) => (
          <span key={index} />
        ))}
        {daysBetween(month, lastDay).map((day) => {
          const amount = amounts.get(day) ?? 0;
          return (
            <button
              key={day}
              type="button"
              aria-pressed={day === selectedDay}
              aria-label={`${formatDay(day)}, ${amount ? `${formatMoney(amount)} spent` : "nothing spent"}`}
              disabled={day > today()}
              onClick={() => onSelect(day)}
              className="flex min-h-13 flex-col items-center justify-center rounded-control leading-tight hover:bg-mint/60 disabled:text-dusk/60 aria-pressed:bg-jamun aria-pressed:text-paper"
            >
              <span>{Number(day.slice(8))}</span>
              <span className="min-h-4 text-[13px] font-semibold">
                {amount > 0 && compactAmount.format(amount / 100)}
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
