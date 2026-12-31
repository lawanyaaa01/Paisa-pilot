"use client";

import { Camera, Mic, Pencil, PencilLine, Plus } from "lucide-react";
import Link from "next/link";
import { type ReactNode, useState } from "react";

import { Autopilot } from "@/components/Autopilot";
import { DayLedger } from "@/components/DayLedger";
import { GoalCard } from "@/components/GoalCard";
import { Gullu, type GulluMood, SpeechBubble } from "@/components/Gullu";
import { GulluBoard } from "@/components/GulluBoard";
import { GulluPopup } from "@/components/GulluPopup";
import { HabitChips } from "@/components/HabitChips";
import { IncomeForm } from "@/components/IncomeForm";
import { MoneyFlow } from "@/components/MoneyFlow";
import { Temptation } from "@/components/Temptation";
import { Button, ErrorNote, Loading, Sheet } from "@/components/ui";
import { api } from "@/lib/api";
import { hourNow } from "@/lib/dates";
import { formatRounded } from "@/lib/money";
import { useChange, useDashboard, useUser } from "@/lib/queries";
import { useRobot } from "@/lib/robot";
import type { Dashboard, Goal } from "@/lib/types";

export default function DashboardPage() {
  const dashboard = useDashboard();
  if (!dashboard.data) {
    return dashboard.error ? <ErrorNote error={dashboard.error} /> : <Loading />;
  }
  const { goals, days, suggestions, autopilot, money, today } = dashboard.data;
  const newIdeas = suggestions.filter((item) => item.is_new && item.status === "idea");
  const mainGoal = goals.find((goal) => !goal.is_reached && !goal.is_paused);

  return (
    <div className="space-y-6">
      <Hero dashboard={dashboard.data} mainGoal={mainGoal} />
      <QuickAdd />
      <HabitChips habits={autopilot.habits} />
      <Goals goals={goals} today={today} />

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
        <div id="days" className="scroll-mt-4">
          <DayLedger days={days} goalName={mainGoal?.name ?? null} />
        </div>
        <div className="space-y-6">
          <GulluBoard
            suggestions={suggestions}
            wins={dashboard.data.recent_wins}
            goals={goals}
          />
          {money.income_paise !== null && <Temptation />}
          <Autopilot autopilot={autopilot} />
        </div>
      </div>

      {/* One question at a time: ideas can wait until the income is known. */}
      {money.income_paise !== null && newIdeas.length > 0 && (
        <GulluPopup ideas={newIdeas} goals={goals} />
      )}
    </div>
  );
}

interface HeroProps {
  dashboard: Dashboard;
  mainGoal: Goal | undefined;
}

function Hero({ dashboard, mainGoal }: HeroProps) {
  const { money } = dashboard;
  const [isEditingIncome, setIsEditingIncome] = useState(false);

  return (
    <section className="rounded-[2rem] bg-jamun text-paper">
      <div className="grid gap-8 p-5 pb-7 sm:p-8 lg:grid-cols-2 lg:items-center lg:gap-12">
        <RobotGreeting dashboard={dashboard} mainGoal={mainGoal} />
        {money.income_paise !== null && (
          <div>
            <p className="text-paper/80">Comes in each month</p>
            <p className="mt-1 mb-5 flex flex-wrap items-center gap-3">
              <span className="figure text-5xl sm:text-6xl">{formatRounded(money.income_paise)}</span>
              <button
                type="button"
                aria-label="Change monthly income"
                onClick={() => setIsEditingIncome(true)}
                className="grid size-11 place-items-center rounded-full hover:bg-jamun-light"
              >
                <Pencil size={20} aria-hidden />
              </button>
            </p>
            <MoneyFlow money={money} />
            <p className="mt-4 text-paper/80">
              {money.is_rough_guess ? (
                `This is a first guess. ${money.days_to_learn} more ${money.days_to_learn === 1 ? "day" : "days"} of spends and it becomes yours.`
              ) : (
                <>
                  You spend about{" "}
                  <strong className="text-paper">{formatRounded(money.daily_spend_paise)}</strong> on
                  a normal day.
                  {money.safe_today_paise !== null && (
                    <>
                      {" "}
                      Today <strong className="text-paper">{formatRounded(money.safe_today_paise)}</strong>{" "}
                      is safe to spend.
                    </>
                  )}
                </>
              )}
            </p>
          </div>
        )}
      </div>
      <div className="painted-edge mx-8" aria-hidden />
      <Sheet
        title="Monthly income"
        isOpen={isEditingIncome}
        onClose={() => setIsEditingIncome(false)}
      >
        <IncomeForm income={money.income_paise} onSaved={() => setIsEditingIncome(false)} />
      </Sheet>
    </section>
  );
}

/** The robot says the one thing that matters most now, with the button that goes with it. */
function RobotGreeting({ dashboard, mainGoal }: HeroProps) {
  const user = useUser();
  const actions = useRobot();
  const { robot, today, is_today_filled: isTodayFilled } = dashboard;
  const markEmpty = useChange(() => api(`/no-spend-days/${today}`, { method: "PUT" }));
  const reminderHour = user.data?.reminder_hour;
  const isReminding =
    !isTodayFilled &&
    robot.need !== "income" &&
    typeof reminderHour === "number" &&
    hourNow() >= reminderHour;

  let mood: GulluMood = robot.mood;
  let line = robot.line;
  let action: ReactNode = null;

  if (isReminding) {
    mood = "curious";
    line = "The day is almost over and its page is blank. Tell me what you spent? If you forget, I will use your recent average.";
    action = (
      <div className="flex flex-wrap gap-2">
        <Button look="action" onClick={() => actions.tell()}>
          Tell my day
        </Button>
        <Button
          look="quiet"
          isBusy={markEmpty.isPending}
          onClick={() => markEmpty.mutate(undefined)}
        >
          Spent nothing
        </Button>
      </div>
    );
  } else if (robot.need === "income") {
    action = <IncomeForm />;
  } else if (robot.need === "goal") {
    action = (
      <Button look="action" onClick={() => actions.planGoal()}>
        Set a goal
      </Button>
    );
  } else if (robot.need === "plan" && robot.goal_id) {
    action = (
      <Link
        href={`/goals/${robot.goal_id}`}
        className="inline-flex min-h-11 items-center rounded-control bg-rani px-4 font-semibold text-paper hover:bg-rani/90"
      >
        Show me the ways
      </Link>
    );
  } else if (robot.need === "today") {
    action = (
      <Button look="action" onClick={() => actions.tell()}>
        Tell my day
      </Button>
    );
  }

  return (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:gap-6">
      <Gullu mood={mood} className="w-28 sm:w-40" isDecorative={false} />
      <SpeechBubble className="flex-1">
        <h1 className="sr-only">
          {mainGoal ? `Your dashboard. Saving for ${mainGoal.name}` : "Your dashboard"}
        </h1>
        <p className="text-xl leading-snug font-semibold">{line}</p>
        {action && <div className="mt-4">{action}</div>}
        <ErrorNote error={markEmpty.error} />
      </SpeechBubble>
    </div>
  );
}

function QuickAdd() {
  const robot = useRobot();
  const ways = [
    {
      label: "Tell your day",
      detail: "Talk or write, like a story",
      icon: Mic,
      onClick: () => robot.tell("story"),
    },
    {
      label: "Scan a bill",
      detail: "Bills, tickets, receipts",
      icon: Camera,
      onClick: () => robot.tell("bill"),
    },
    {
      label: "Type it in",
      detail: "One spend at a time",
      icon: PencilLine,
      onClick: () => robot.typeExpense(),
    },
  ];
  return (
    <ul className="grid grid-cols-3 gap-2 sm:gap-4">
      {ways.map(({ label, detail, icon: Icon, onClick }) => (
        <li key={label}>
          <button
            type="button"
            onClick={onClick}
            className="flex h-full w-full flex-col items-center gap-2 rounded-sheet bg-mint-deep p-3 text-center font-bold hover:bg-haldi sm:flex-row sm:gap-4 sm:p-4 sm:text-left"
          >
            <span className="grid size-12 shrink-0 place-items-center rounded-full bg-jamun text-haldi">
              <Icon size={24} aria-hidden />
            </span>
            <span className="leading-tight sm:text-lg">
              {label}
              <span className="hidden text-base font-normal sm:block">{detail}</span>
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function Goals({ goals, today }: { goals: Goal[]; today: string }) {
  const robot = useRobot();
  return (
    <section>
      <header className="mb-3 flex items-center justify-between gap-3">
        <h2 className="text-3xl">Your goals</h2>
        {goals.length > 0 && (
          <Button look="light" onClick={() => robot.planGoal()}>
            <Plus size={20} aria-hidden /> New goal
          </Button>
        )}
      </header>
      {goals.length === 0 ? (
        <button
          type="button"
          onClick={() => robot.planGoal()}
          className="flex w-full flex-col items-center gap-2 rounded-sheet border-3 border-dashed border-jamun/40 p-8 text-center hover:bg-mint-deep/60"
        >
          <span className="text-2xl font-extrabold">What are you dreaming of?</span>
          <span className="max-w-md">
            A name, an amount and a date. Gullu checks it against your real life and draws the road
            to it here.
          </span>
        </button>
      ) : (
        <ul className={`grid gap-6 ${goals.length > 1 ? "lg:grid-cols-2" : ""}`}>
          {goals.map((goal) => (
            <li key={goal.id}>
              <GoalCard goal={goal} today={today} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
