"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import { formatTableDay } from "@/lib/dates";
import { CATEGORIES } from "@/lib/labels";
import { formatMoney, formatRounded } from "@/lib/money";
import { useChange } from "@/lib/queries";
import { useRobot } from "@/lib/robot";
import type { DayRow } from "@/lib/types";

import { Button, ErrorNote } from "./ui";

const ITEMS_SHOWN = 3;
const DAYS_ON_PHONES = 7;

/** The last two weeks, like the red account book in every kirana shop. */
export function DayLedger({ days, goalName }: { days: DayRow[]; goalName: string | null }) {
  const [isShowingAll, setIsShowingAll] = useState(false);
  const markEmpty = useChange((day: string) => api(`/no-spend-days/${day}`, { method: "PUT" }));

  return (
    <section className="overflow-hidden rounded-sheet bg-paper">
      <div className="px-5 pt-5 sm:px-6">
        <h2 className="text-2xl">Your days</h2>
        <p className="text-dusk">Blank days use your recent average until you fill them in.</p>
        <ErrorNote error={markEmpty.error} />
      </div>
      <table className="mt-3 w-full border-collapse text-left">
        <thead>
          <tr className="border-y-2 border-chilli/70 text-base text-dusk">
            <th scope="col" className="py-2 pl-5 font-medium sm:pl-6">
              Day
            </th>
            <th scope="col" className="hidden px-3 py-2 font-medium sm:table-cell">
              Where it went
            </th>
            <th
              scope="col"
              className="border-l-2 border-chilli/70 px-3 py-2 text-right font-medium sm:px-4"
            >
              Spent
            </th>
            {goalName && (
              <th scope="col" className="hidden py-2 pr-6 pl-3 text-right font-medium md:table-cell">
                {goalName}
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {days.map((day, index) => (
            <LedgerRow
              key={day.day}
              row={day}
              hasGoal={goalName !== null}
              isHiddenOnPhones={index >= DAYS_ON_PHONES && !isShowingAll}
              isBusy={markEmpty.isPending && markEmpty.variables === day.day}
              onNothingSpent={() => markEmpty.mutate(day.day)}
            />
          ))}
        </tbody>
      </table>
      {days.length > DAYS_ON_PHONES && !isShowingAll && (
        <div className="p-3 sm:hidden">
          <Button look="quiet" className="w-full" onClick={() => setIsShowingAll(true)}>
            Show the week before
          </Button>
        </div>
      )}
    </section>
  );
}

interface LedgerRowProps {
  row: DayRow;
  hasGoal: boolean;
  isHiddenOnPhones: boolean;
  isBusy: boolean;
  onNothingSpent: () => void;
}

function LedgerRow({ row, hasGoal, isHiddenOnPhones, isBusy, onNothingSpent }: LedgerRowProps) {
  const robot = useRobot();
  const isBlank = row.kind === "open" || row.kind === "estimated" || row.kind === "unknown";
  const details = isBlank ? (
    <div className="flex flex-wrap items-center gap-2">
      <Button look="quiet" className="min-h-9 px-3" onClick={() => robot.tell("story", row.day)}>
        Tell me
        <span className="sr-only"> about {formatTableDay(row.day)}</span>
      </Button>
      <Button look="quiet" className="min-h-9 px-3" isBusy={isBusy} onClick={onNothingSpent}>
        Spent nothing
        <span className="sr-only"> on {formatTableDay(row.day)}</span>
      </Button>
    </div>
  ) : (
    <DayDetails row={row} />
  );

  return (
    <tr
      className={`border-b border-mint-deep/70 align-top ${isHiddenOnPhones ? "max-sm:hidden" : ""} ${row.kind === "estimated" ? "estimated" : ""} ${row.kind === "open" ? "bg-haldi/20" : ""}`}
    >
      <th scope="row" className="py-3 pl-5 font-semibold sm:w-32 sm:pl-6">
        {formatTableDay(row.day)}
        <div className="mt-1 font-normal sm:hidden">{details}</div>
      </th>
      <td className="hidden px-3 py-3 sm:table-cell">{details}</td>
      <td className="border-l-2 border-chilli/70 px-3 py-3 text-right whitespace-nowrap sm:px-4">
        <DayTotal row={row} />
        {hasGoal && row.goal_days !== null && (
          <span className="block text-base md:hidden">
            <GoalEffect days={row.goal_days} />
          </span>
        )}
      </td>
      {hasGoal && (
        <td className="hidden py-3 pr-6 pl-3 text-right whitespace-nowrap md:table-cell">
          {row.goal_days !== null && <GoalEffect days={row.goal_days} />}
        </td>
      )}
    </tr>
  );
}

function DayDetails({ row }: { row: DayRow }) {
  if (row.kind === "no_spend") return <span className="text-leaf">Nothing spent</span>;
  const biggestFirst = [...row.items].sort(
    (first, second) => second.amount_paise - first.amount_paise,
  );
  const hiddenCount = biggestFirst.length - ITEMS_SHOWN;
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-base sm:text-[1.0625rem]">
      {biggestFirst.slice(0, ITEMS_SHOWN).map((item, index) => {
        const { icon: Icon, label } = CATEGORIES[item.category];
        return (
          <li key={index} className="inline-flex items-center gap-1.5">
            <Icon size={16} aria-label={label} className="shrink-0 text-dusk" />
            <span className="max-w-40 truncate">{item.label}</span>
            <span className="text-dusk">{formatMoney(item.amount_paise)}</span>
          </li>
        );
      })}
      {hiddenCount > 0 && <li className="text-dusk">and {hiddenCount} more</li>}
    </ul>
  );
}

function DayTotal({ row }: { row: DayRow }) {
  if (row.kind === "open" || row.kind === "unknown") {
    return <span className="text-dusk">{row.kind === "open" ? "Not yet" : "Unknown"}</span>;
  }
  if (row.kind === "estimated") {
    return (
      <>
        <span className="font-medium italic">about {formatRounded(row.total_paise)}</span>
        <span className="block text-base text-dusk">average</span>
      </>
    );
  }
  return <span className="text-lg font-bold">{formatMoney(row.total_paise)}</span>;
}

/** Whether the day brought the goal closer or pushed it away, compared with a usual day. */
function GoalEffect({ days }: { days: number }) {
  if (days === 0) return <span className="text-dusk">As usual</span>;
  const amount = `${Math.abs(days)} ${Math.abs(days) === 1 ? "day" : "days"}`;
  return days > 0 ? (
    <span className="font-medium text-leaf">{amount} closer</span>
  ) : (
    <span className="font-medium text-rani">{amount} further</span>
  );
}
