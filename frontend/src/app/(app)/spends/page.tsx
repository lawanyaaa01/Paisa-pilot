"use client";

import { Camera, Plus } from "lucide-react";
import { useState } from "react";

import { ExpenseSheet } from "@/components/ExpenseSheet";
import { SpendCalendar } from "@/components/SpendCalendar";
import { Button, EmptyState, ErrorNote, Loading, PageTitle, Tabs } from "@/components/ui";
import { groupBy } from "@/lib/collections";
import { formatRelativeDay, startOfMonth, startOfWeek, today } from "@/lib/dates";
import { CATEGORIES, MOODS } from "@/lib/labels";
import { formatMoney } from "@/lib/money";
import { useExpenses, useSummary } from "@/lib/queries";
import { useRobot } from "@/lib/robot";
import type { Category, CategoryStatus, Expense } from "@/lib/types";

const PAGE_SIZE = 15;
const PERIODS = [
  { value: "week", label: "This week" },
  { value: "month", label: "This month" },
  { value: "calendar", label: "Calendar" },
] as const;

type Period = (typeof PERIODS)[number]["value"];

export default function SpendsPage() {
  const robot = useRobot();
  const summary = useSummary();
  const [period, setPeriod] = useState<Period>("week");
  const [category, setCategory] = useState<Category | null>(null);
  const [calendarDay, setCalendarDay] = useState(today);
  const [page, setPage] = useState(0);
  const [editing, setEditing] = useState<Expense | null>(null);
  const [isSheetOpen, setIsSheetOpen] = useState(false);

  const firstDays: Record<Period, string> = {
    week: startOfWeek(today()),
    month: summary.data?.status.cycle.start ?? startOfMonth(today()),
    calendar: calendarDay,
  };
  const expenses = useExpenses({
    category,
    from: firstDays[period],
    to: period === "calendar" ? calendarDay : today(),
    limit: PAGE_SIZE,
    offset: page * PAGE_SIZE,
  });

  function openSheet(expense: Expense | null) {
    setEditing(expense);
    setIsSheetOpen(true);
  }

  return (
    <>
      <PageTitle
        action={
          <div className="flex gap-2">
            <Button look="light" onClick={() => robot.tell("bill")}>
              <Camera size={20} aria-hidden /> Scan
            </Button>
            <Button look="light" onClick={() => openSheet(null)}>
              <Plus size={20} aria-hidden /> Add
            </Button>
          </div>
        }
      >
        Spends
      </PageTitle>

      <div className="grid gap-6 lg:grid-cols-[3fr_2fr]">
        <section className="space-y-4 lg:order-1">
          <Tabs
            label="Period"
            value={period}
            options={PERIODS}
            onChange={(next) => {
              setPeriod(next);
              setPage(0);
            }}
          />
          {period === "calendar" && (
            <SpendCalendar
              selectedDay={calendarDay}
              onSelect={(day) => {
                setCalendarDay(day);
                setPage(0);
              }}
            />
          )}
          <ErrorNote error={expenses.error} />
          {expenses.isPending && <Loading />}
          {expenses.data?.total === 0 && (
            <EmptyState title={period === "calendar" ? "Nothing spent" : "Nothing here yet"}>
              Tell Gullu about your day, scan a bill, or tap Add.
            </EmptyState>
          )}
          <ExpenseDays expenses={expenses.data?.items ?? []} onSelect={openSheet} />
          <Pages page={page} total={expenses.data?.total ?? 0} onChange={setPage} />
        </section>

        <CategoryBars
          categories={summary.data?.status.categories ?? []}
          selected={category}
          onSelect={(next) => {
            setCategory(next);
            setPage(0);
          }}
        />
      </div>

      <ExpenseSheet expense={editing} isOpen={isSheetOpen} onClose={() => setIsSheetOpen(false)} />
    </>
  );
}

interface CategoryBarsProps {
  categories: CategoryStatus[];
  selected: Category | null;
  onSelect: (category: Category | null) => void;
}

/** Ranked bars rather than a donut: with many categories, lengths are easier to compare. */
function CategoryBars({ categories, selected, onSelect }: CategoryBarsProps) {
  const spent = categories
    .filter((item) => item.spent_paise > 0)
    .sort((first, second) => second.spent_paise - first.spent_paise);
  const largest = spent[0]?.spent_paise ?? 0;
  if (largest === 0) return null;

  return (
    <section className="self-start rounded-sheet bg-paper p-5 lg:order-2">
      <h2 className="text-xl">Where it went this month</h2>
      <p className="mb-3 text-dusk">Tap one to filter the list.</p>
      <ul className="space-y-1">
        {spent.map((item) => (
          <li key={item.category}>
            <button
              type="button"
              aria-pressed={selected === item.category}
              onClick={() => onSelect(selected === item.category ? null : item.category)}
              className="w-full rounded-control p-2 text-left hover:bg-mint/40 aria-pressed:bg-mint"
            >
              <span className="flex justify-between gap-3">
                <span>{CATEGORIES[item.category].label}</span>
                <span className="font-semibold">{formatMoney(item.spent_paise)}</span>
              </span>
              <span
                aria-hidden
                className="mt-1 block h-2 rounded-r bg-jamun"
                style={{ width: `${Math.max(1, (item.spent_paise / largest) * 100)}%` }}
              />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

interface ExpenseDaysProps {
  expenses: Expense[];
  onSelect: (expense: Expense) => void;
}

function ExpenseDays({ expenses, onSelect }: ExpenseDaysProps) {
  const days = [...groupBy(expenses, (expense) => expense.spent_on)];
  return days.map(([day, items]) => (
    <section key={day}>
      <h2 className="mb-1.5 text-lg">{formatRelativeDay(day)}</h2>
      <ul className="divide-y divide-mint rounded-sheet bg-paper px-2">
        {items.map((expense) => {
          const { icon: Icon, label } = CATEGORIES[expense.category];
          return (
            <li key={expense.id}>
              <button
                type="button"
                onClick={() => onSelect(expense)}
                className="flex w-full items-center gap-3 px-3 py-3 text-left"
              >
                <Icon size={22} className="shrink-0 text-dusk" aria-hidden />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">
                    {expense.note ?? expense.merchant ?? label}
                  </span>
                  <span className="text-base text-dusk">
                    {label}
                    {expense.mood && `, felt ${MOODS[expense.mood].label.toLowerCase()}`}
                  </span>
                </span>
                <span className="text-lg font-semibold">{formatMoney(expense.amount_paise)}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  ));
}

interface PagesProps {
  page: number;
  total: number;
  onChange: (page: number) => void;
}

function Pages({ page, total, onChange }: PagesProps) {
  const pageCount = Math.ceil(total / PAGE_SIZE);
  if (pageCount < 2) return null;
  return (
    <nav aria-label="Pages" className="flex items-center justify-between">
      <Button look="light" disabled={page === 0} onClick={() => onChange(page - 1)}>
        Newer
      </Button>
      <span>
        Page {page + 1} of {pageCount}
      </span>
      <Button look="light" disabled={page + 1 >= pageCount} onClick={() => onChange(page + 1)}>
        Older
      </Button>
    </nav>
  );
}
