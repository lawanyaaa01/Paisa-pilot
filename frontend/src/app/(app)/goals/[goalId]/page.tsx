"use client";

import { ArrowLeft, Heart, Sparkles, Sun, TrendingDown } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";

import { describeHeading, VerdictBadge } from "@/components/GoalCard";
import { GoalGraph } from "@/components/GoalGraph";
import { Gullu } from "@/components/Gullu";
import { Button, ErrorNote, Loading, MoneyField, Sheet, TextField } from "@/components/ui";
import { api } from "@/lib/api";
import { addDays, formatFullDay, today } from "@/lib/dates";
import { CATEGORIES, CATEGORY_OPTIONS } from "@/lib/labels";
import { formatMoney, formatRounded, parseRupees, toRupeeInput } from "@/lib/money";
import { useChange, useGoalPlan, useUser } from "@/lib/queries";
import type { Category, Goal, GoalPlan, PlanChoice } from "@/lib/types";

const CHOICE_NAMES: Record<PlanChoice["choice"], string> = {
  more_time: "Take more time",
  smaller_amount: "Aim smaller",
  change_habits: "Change how I spend",
};
const RETELLING_WAIT_MS = 10 * 60 * 1000;

export default function GoalPlanPage() {
  const { goalId } = useParams<{ goalId: string }>();
  const [isWaiting, setIsWaiting] = useState(false);
  const plan = useGoalPlan(goalId, isWaiting);
  const canRetell = plan.data?.can_be_personalised ?? false;

  // The plain wording is already on screen. Gemini's version replaces it whenever it is ready.
  useEffect(() => {
    if (!canRetell) return;
    api(`/goals/${goalId}/explanations`, { method: "POST" })
      .then(() => setIsWaiting(true))
      .catch(() => undefined);
    const timer = setTimeout(() => setIsWaiting(false), RETELLING_WAIT_MS);
    return () => clearTimeout(timer);
  }, [canRetell, goalId]);

  if (!plan.data) return plan.error ? <ErrorNote error={plan.error} /> : <Loading />;
  const { goal, choices } = plan.data;
  return (
    <div className="space-y-6">
      <BackLink />
      <section className="grid gap-6 rounded-[2rem] bg-paper p-5 sm:p-8 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] lg:items-center">
        <div>
          <VerdictBadge goal={goal} />
          <h1 className="mt-3 text-4xl sm:text-5xl">{goal.name}</h1>
          <p className="mt-2 text-xl">
            {formatMoney(goal.target_paise)} by {formatFullDay(goal.target_date)}
          </p>
          <p className="mt-4 text-lg font-medium">{describeHeading(goal)}</p>
          <GoalActions goal={goal} />
        </div>
        {!goal.is_reached && !goal.is_paused && goal.verdict !== "needs_income" && (
          <GoalGraph goal={goal} today={today()} />
        )}
      </section>

      {choices.length > 0 && <Choices plan={plan.data} isRetelling={isWaiting && canRetell} />}
      {choices.length === 0 && (goal.verdict === "on_track" || goal.verdict === "tight") && (
        <OnTrack goal={goal} />
      )}

      <div className="grid items-start gap-6 lg:grid-cols-2">
        <Basis plan={plan.data} />
        <Protected categories={plan.data.protected_categories} />
      </div>
    </div>
  );
}

function BackLink() {
  return (
    <Link
      href="/home"
      className="inline-flex min-h-11 items-center gap-2 font-semibold underline-offset-4 hover:underline"
    >
      <ArrowLeft size={20} aria-hidden /> Dashboard
    </Link>
  );
}

function OnTrack({ goal }: { goal: Goal }) {
  return (
    <section className="flex items-center gap-5 rounded-sheet bg-leaf p-5 text-paper sm:p-6">
      <Gullu mood="cheering" className="w-24" />
      <p className="text-xl leading-snug font-semibold">
        This works. Put {formatRounded(goal.needed_monthly_paise)} a month aside and {goal.name} is
        yours.{goal.verdict === "tight" && " There is not much room, so keep an eye on it."}
      </p>
    </section>
  );
}

function Choices({ plan, isRetelling }: { plan: GoalPlan; isRetelling: boolean }) {
  const { goal, choices } = plan;
  const choose = useChange((choice: PlanChoice["choice"]) =>
    api(`/goals/${goal.id}/plan-choices`, { method: "POST", body: { choice } }),
  );
  return (
    <section>
      <div className="mb-5 flex items-center gap-4">
        <Gullu mood={isRetelling ? "thinking" : "curious"} className="w-20 sm:w-24" />
        <div>
          <h2 className="text-3xl">Three ways forward</h2>
          <p className="text-lg">
            Read what each one really means for you, then pick. I redo all the sums straight away.
          </p>
          {isRetelling && (
            <p role="status" className="text-dusk">
              I am also rewriting these around your own habits. You do not have to wait for it.
            </p>
          )}
        </div>
      </div>
      <ErrorNote error={choose.error} />
      <ul className="mt-3 grid items-start gap-5 lg:grid-cols-3">
        {choices.map((choice) => (
          <li key={choice.choice}>
            <ChoiceCard
              choice={choice}
              goal={goal}
              isBusy={choose.isPending && choose.variables === choice.choice}
              isDisabled={choose.isPending}
              onChoose={() => choose.mutate(choice.choice)}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}

interface ChoiceCardProps {
  choice: PlanChoice;
  goal: Goal;
  isBusy: boolean;
  isDisabled: boolean;
  onChoose: () => void;
}

function ChoiceCard({ choice, goal, isBusy, isDisabled, onChoose }: ChoiceCardProps) {
  const { story } = choice;
  if (!choice.is_available) {
    return (
      <div className="rounded-sheet border-2 border-dashed border-jamun/30 p-5">
        <h3 className="text-2xl">{CHOICE_NAMES[choice.choice]}</h3>
        <p className="mt-2 text-dusk">{story.headline}</p>
      </div>
    );
  }
  return (
    <article className="rounded-sheet bg-paper p-5 sm:p-6">
      <h3 className="text-2xl">{CHOICE_NAMES[choice.choice]}</h3>
      <p className="mt-1 text-lg font-medium">{story.headline}</p>

      <dl className="mt-4 grid grid-cols-2 gap-3 rounded-control bg-mint p-3">
        <Change
          label="Amount"
          before={formatRounded(goal.target_paise)}
          after={formatRounded(choice.target_paise)}
        />
        <Change
          label="Date"
          before={formatFullDay(goal.target_date)}
          after={formatFullDay(choice.target_date)}
        />
      </dl>

      <Bullets title="What you get" icon={<Heart size={18} aria-hidden />} lines={story.gains} />
      <Bullets
        title="What it costs you"
        icon={<TrendingDown size={18} aria-hidden />}
        lines={story.costs}
      />
      <Bullets
        title="What your days look like"
        icon={<Sun size={18} aria-hidden />}
        lines={story.daily_life}
      />

      <div className="mt-6">
        <Button
          className="w-full"
          aria-label={`Choose this: ${CHOICE_NAMES[choice.choice]}`}
          isBusy={isBusy}
          disabled={isDisabled}
          onClick={onChoose}
        >
          Choose this
        </Button>
      </div>
    </article>
  );
}

function Change({ label, before, after }: { label: string; before: string; after: string }) {
  const isSame = before === after;
  return (
    <div>
      <dt className="text-base text-dusk">{label}</dt>
      <dd className="leading-tight font-bold">
        {!isSame && (
          <s className="block text-base font-normal text-dusk">
            <span className="sr-only">instead of </span>
            {before}
          </s>
        )}
        {after}
        {isSame && <span className="block text-base font-normal text-dusk">stays the same</span>}
      </dd>
    </div>
  );
}

function Bullets({ title, icon, lines }: { title: string; icon: ReactNode; lines: string[] }) {
  if (lines.length === 0) return null;
  return (
    <div className="mt-5">
      <h4 className="flex items-center gap-2 font-bold">
        {icon}
        {title}
      </h4>
      <ul className="mt-1.5 list-disc space-y-1.5 pl-5 marker:text-rani">
        {lines.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </div>
  );
}

/** The whole sum, line by line, so the verdict can be checked. */
function Basis({ plan }: { plan: GoalPlan }) {
  const { basis, goal } = plan;
  if (basis.income_paise === null) return null;
  const rows = basis.is_rough_guess
    ? [
        { label: "Comes in", paise: basis.income_paise },
        { label: `Assumed saving, ${basis.starter_saving_percent}% for now`, paise: basis.saving_monthly_paise, isTotal: true },
      ]
    : [
        { label: "Comes in", paise: basis.income_paise },
        { label: "Autopays", paise: -basis.autopays_paise },
        {
          label: `Everyday spending, ${formatRounded(basis.daily_spend_paise)} a day`,
          paise: -basis.everyday_monthly_paise,
        },
        { label: "Big purchases, spread over the month", paise: -basis.big_purchases_monthly_paise },
        { label: "Habits you promised to trim", paise: basis.promised_trims_paise },
        { label: "Left to save each month", paise: basis.saving_monthly_paise, isTotal: true },
      ].filter((row) => row.paise !== 0 || row.isTotal);

  return (
    <section className="rounded-sheet bg-paper p-5 sm:p-6">
      <h2 className="flex items-center gap-2 text-2xl">
        <Sparkles size={22} aria-hidden className="text-haldi-deep" /> How I worked this out
      </h2>
      <table className="mt-3 w-full">
        <tbody>
          {rows.map((row) => (
            <tr key={row.label} className={row.isTotal ? "border-t-2 border-jamun font-bold" : ""}>
              <th scope="row" className={`py-1.5 pr-4 text-left ${row.isTotal ? "font-bold" : "font-normal"}`}>
                {row.label}
              </th>
              <td className="py-1.5 text-right whitespace-nowrap">{formatRounded(row.paise)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-3 text-dusk">
        {basis.is_rough_guess
          ? "I have too few days of your spending to know better yet. Fill in a few days and this becomes exact."
          : `From ${basis.known_days} filled-in ${basis.known_days === 1 ? "day" : "days"}${basis.estimated_days > 0 ? ` and ${basis.estimated_days} blank ones counted at your average` : ""}.`}
        {basis.due_before_paise > 0 &&
          ` ${formatRounded(basis.due_before_paise)} for other goals and plans is paid for before ${goal.name}.`}
      </p>
    </section>
  );
}

function Protected({ categories }: { categories: Category[] }) {
  const user = useUser();
  const save = useChange((next: Category[]) =>
    api("/users/me", { method: "PATCH", body: { protected_categories: next } }),
  );
  const chosen = save.isPending && save.variables ? save.variables : categories;

  function toggle(category: Category) {
    save.mutate(
      chosen.includes(category)
        ? chosen.filter((item) => item !== category)
        : [...chosen, category],
    );
  }

  return (
    <section className="rounded-sheet bg-paper p-5 sm:p-6">
      <h2 className="text-2xl">Hands off these</h2>
      <p className="mt-1 text-dusk">
        Some things are not up for cutting, {user.data?.display_name.split(" ")[0]}. I never suggest
        trimming what you mark here.
      </p>
      <div className="mt-4 flex flex-wrap gap-2">
        {CATEGORY_OPTIONS.map(({ value, label }) => {
          const Icon = CATEGORIES[value].icon;
          return (
            <button
              key={value}
              type="button"
              aria-pressed={chosen.includes(value)}
              disabled={save.isPending}
              onClick={() => toggle(value)}
              className="inline-flex min-h-10 items-center gap-2 rounded-full bg-mint px-4 font-medium hover:bg-mint-deep aria-pressed:bg-jamun aria-pressed:text-paper"
            >
              <Icon size={18} aria-hidden />
              {label}
            </button>
          );
        })}
      </div>
      <ErrorNote error={save.error} />
    </section>
  );
}

function GoalActions({ goal }: { goal: Goal }) {
  const router = useRouter();
  const [isEditing, setIsEditing] = useState(false);
  const pause = useChange(() =>
    api(`/goals/${goal.id}`, { method: "PATCH", body: { is_paused: !goal.is_paused } }),
  );
  return (
    <div className="mt-5 flex flex-wrap gap-2">
      <Button look="quiet" onClick={() => setIsEditing(true)}>
        Edit
      </Button>
      {!goal.is_reached && (
        <Button look="quiet" isBusy={pause.isPending} onClick={() => pause.mutate(undefined)}>
          {goal.is_paused ? "Start again" : "Pause"}
        </Button>
      )}
      <ErrorNote error={pause.error} />
      <Sheet title={`Edit ${goal.name}`} isOpen={isEditing} onClose={() => setIsEditing(false)}>
        <EditGoal
          goal={goal}
          onSaved={() => setIsEditing(false)}
          onDeleted={() => router.replace("/home")}
        />
      </Sheet>
    </div>
  );
}

interface EditGoalProps {
  goal: Goal;
  onSaved: () => void;
  onDeleted: () => void;
}

function EditGoal({ goal, onSaved, onDeleted }: EditGoalProps) {
  const [name, setName] = useState(goal.name);
  const [amount, setAmount] = useState(toRupeeInput(goal.target_paise));
  const [date, setDate] = useState(goal.target_date);
  const [isConfirming, setIsConfirming] = useState(false);
  const targetPaise = parseRupees(amount);

  const save = useChange(() => {
    const changes = {
      name: name.trim(),
      target_paise: targetPaise,
      // An old date may already have passed, so it is only sent when it was changed.
      ...(date === goal.target_date ? {} : { target_date: date }),
    };
    return api(`/goals/${goal.id}`, { method: "PATCH", body: changes });
  }, onSaved);
  const remove = useChange(() => api(`/goals/${goal.id}`, { method: "DELETE" }), onDeleted);

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate(undefined);
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <TextField
        label="Goal"
        value={name}
        maxLength={80}
        onChange={(event) => setName(event.target.value)}
        required
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <MoneyField
          label="Amount"
          value={amount}
          onChange={(event) => setAmount(event.target.value)}
          required
        />
        <TextField
          label="Date"
          type="date"
          min={addDays(today(), 1)}
          value={date}
          onChange={(event) => setDate(event.target.value)}
          required
        />
      </div>
      <ErrorNote error={save.error ?? remove.error} />
      <div className="flex flex-wrap gap-3">
        <Button
          type="submit"
          className="flex-1"
          isBusy={save.isPending}
          disabled={!targetPaise || !name.trim()}
        >
          Save changes
        </Button>
        <Button
          look="danger"
          isBusy={remove.isPending}
          onClick={() => (isConfirming ? remove.mutate(undefined) : setIsConfirming(true))}
        >
          {isConfirming ? "Yes, delete it" : "Delete goal"}
        </Button>
      </div>
    </form>
  );
}
