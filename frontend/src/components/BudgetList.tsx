"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";

import { api } from "@/lib/api";
import { CATEGORIES, CATEGORY_OPTIONS, STRATEGIES } from "@/lib/labels";
import { formatMoney, formatRounded, parseRupees, toRupeeInput } from "@/lib/money";
import { useChange, useRecoveryPlans, useSummary } from "@/lib/queries";
import type { Category, CategoryStatus, RecoveryPlan } from "@/lib/types";

import {
  Button,
  EmptyState,
  ErrorNote,
  Loading,
  Meter,
  MoneyField,
  SelectField,
  Sheet,
} from "./ui";

export function BudgetList() {
  const summary = useSummary();
  const [editing, setEditing] = useState<Category | null>(null);

  if (!summary.data) {
    return summary.error ? <ErrorNote error={summary.error} /> : <Loading />;
  }

  const { categories, cycle, forecast } = summary.data.status;
  const limited = categories.filter((item) => item.limit_paise !== null);
  return (
    <div className="space-y-4">
      {limited.length === 0 && (
        <EmptyState title="No limits yet">
          Set a monthly limit for a category. If you go over, you get ways to recover.
        </EmptyState>
      )}
      {limited.length > 0 && (
        <ul className="divide-y divide-mint rounded-sheet bg-paper px-5">
          {limited.map((item) => (
            <li key={item.category} className="py-4">
              <BudgetRow
                item={item}
                canForecast={!forecast.is_low_confidence}
                onEdit={() => setEditing(item.category)}
              />
            </li>
          ))}
        </ul>
      )}
      <Button look="light" onClick={() => setEditing("food")}>
        Set a limit
      </Button>
      <PlanHistory cycleStart={cycle.start} />

      <Sheet title="Monthly limit" isOpen={editing !== null} onClose={() => setEditing(null)}>
        {editing && (
          <LimitForm
            initialCategory={editing}
            categories={categories}
            onDone={() => setEditing(null)}
          />
        )}
      </Sheet>
    </div>
  );
}

interface BudgetRowProps {
  item: CategoryStatus;
  canForecast: boolean;
  onEdit: () => void;
}

function BudgetRow({ item, canForecast, onEdit }: BudgetRowProps) {
  const limit = item.limit_paise ?? 0;
  const left = item.left_paise ?? 0;
  const isOver = left < 0;
  const label = CATEGORIES[item.category].label;
  const willExceed = canForecast && !isOver && item.projected_paise > limit;
  return (
    <>
      <div className="mb-1.5 flex items-baseline justify-between gap-3">
        <h2 className="text-lg">{label}</h2>
        <button type="button" onClick={onEdit} className="underline underline-offset-4">
          {formatRounded(item.spent_paise)} of {formatRounded(limit)}
          <span className="sr-only">, change the {label} limit</span>
        </button>
      </div>
      <Meter
        label={`${label} used`}
        value={item.spent_paise}
        max={limit}
        tone={isOver ? "chilli" : "jamun"}
      />
      <p className={`mt-1.5 ${isOver ? "font-medium text-chilli" : "text-dusk"}`}>
        {isOver ? `${formatMoney(-left)} over. ` : `${formatMoney(left)} left. `}
        {willExceed && `Heading for ${formatRounded(item.projected_paise)} at this pace. `}
        {item.limit_paise !== item.base_limit_paise &&
          `Usually ${formatRounded(item.base_limit_paise ?? 0)}. `}
        {isOver && (
          <Link
            href={`/plan/recovery?category=${item.category}`}
            className="font-semibold underline underline-offset-4"
          >
            See recovery options
          </Link>
        )}
      </p>
    </>
  );
}

interface LimitFormProps {
  initialCategory: Category;
  categories: CategoryStatus[];
  onDone: () => void;
}

function LimitForm({ initialCategory, categories, onDone }: LimitFormProps) {
  const currentLimit = (category: Category) => {
    const limit = categories.find((item) => item.category === category)?.base_limit_paise;
    return limit ? toRupeeInput(limit) : "";
  };
  const [category, setCategory] = useState(initialCategory);
  const [limitText, setLimitText] = useState(() => currentLimit(initialCategory));

  const save = useChange(
    () =>
      api(`/budgets/${category}`, {
        method: "PUT",
        body: { limit_paise: parseRupees(limitText) },
      }),
    onDone,
  );
  const remove = useChange(() => api(`/budgets/${category}`, { method: "DELETE" }), onDone);

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate(undefined);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <SelectField
        label="Category"
        value={category}
        options={CATEGORY_OPTIONS}
        onChange={(next) => {
          setCategory(next);
          setLimitText(currentLimit(next));
        }}
      />
      <MoneyField
        label="Limit each month"
        value={limitText}
        onChange={(event) => setLimitText(event.target.value)}
        required
      />
      <ErrorNote error={save.error ?? remove.error} />
      <div className="flex gap-3">
        <Button
          type="submit"
          className="flex-1"
          isBusy={save.isPending}
          disabled={parseRupees(limitText) === null}
        >
          Save limit
        </Button>
        {currentLimit(category) && (
          <Button look="danger" isBusy={remove.isPending} onClick={() => remove.mutate(undefined)}>
            Remove
          </Button>
        )}
      </div>
    </form>
  );
}

function describeChange(plan: RecoveryPlan): string[] {
  return plan.adjustments
    .filter((item) => item.amount_paise < 0)
    .map((item) => {
      const target =
        item.target === "category"
          ? CATEGORIES[item.target_key as Category].label
          : { pool: "A later month", goal: "Goal savings", event: "Event budget" }[item.target];
      return `${target} ${formatMoney(item.amount_paise)} ${item.reason}`;
    });
}

/** Every change to a limit says why it happened, and can be undone. */
function PlanHistory({ cycleStart }: { cycleStart: string }) {
  const plans = useRecoveryPlans();
  const undo = useChange((id: string) => api(`/recovery-plans/${id}`, { method: "DELETE" }));
  const current = (plans.data ?? []).filter((plan) => plan.cycle_start === cycleStart);
  if (current.length === 0) return null;

  return (
    <section>
      <h2 className="mb-2 text-xl">Changes this month</h2>
      <ErrorNote error={undo.error} />
      <ul className="space-y-3">
        {current.map((plan) => (
          <li key={plan.id} className="flex items-start gap-3 rounded-sheet bg-paper p-5">
            <div className="flex-1">
              <h3>{STRATEGIES[plan.strategy].label}</h3>
              {describeChange(plan).map((line) => (
                <p key={line} className="text-dusk">
                  {line}
                </p>
              ))}
            </div>
            <Button
              look="quiet"
              isBusy={undo.isPending && undo.variables === plan.id}
              onClick={() => undo.mutate(plan.id)}
            >
              Undo
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
