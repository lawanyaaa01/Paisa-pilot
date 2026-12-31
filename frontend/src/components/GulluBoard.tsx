"use client";

import { Check, Trophy } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { api } from "@/lib/api";
import { formatDay } from "@/lib/dates";
import { formatRounded } from "@/lib/money";
import { useChange } from "@/lib/queries";
import { useRobot } from "@/lib/robot";
import type { Dashboard, Goal, Suggestion } from "@/lib/types";

import { ContributionForm } from "./GoalCard";
import { Button, ErrorNote, Meter, Sheet } from "./ui";

type Answer = "accepted" | "dismissed" | "done";

export function useAnswerSuggestion(onAnswered?: () => void) {
  return useChange(
    ({ id, status }: { id: string; status: Answer }) =>
      api(`/suggestions/${id}`, { method: "PATCH", body: { status } }),
    onAnswered,
  );
}

interface GulluBoardProps {
  suggestions: Suggestion[];
  wins: Dashboard["recent_wins"];
  goals: Goal[];
}

/** Every idea stays here until it is settled, one way or the other. */
export function GulluBoard({ suggestions, wins, goals }: GulluBoardProps) {
  const promises = suggestions.filter((item) => item.status === "accepted");
  const ideas = suggestions.filter((item) => item.status === "idea");

  return (
    <section className="rounded-sheet bg-paper">
      <div className="painted-edge mx-6 rotate-180" aria-hidden />
      <div className="p-5 pt-3 sm:p-6 sm:pt-4">
        <h2 className="text-2xl">Gullu’s board</h2>
        {suggestions.length === 0 && (
          <p className="mt-1 text-dusk">
            Nothing pinned right now. Once I know a week or so of your days, I will find what eats
            your money quietly and pin it here.
          </p>
        )}

        {promises.length > 0 && (
          <ul className="mt-4 space-y-5">
            {promises.map((promise) => (
              <PromiseRow key={promise.id} promise={promise} />
            ))}
          </ul>
        )}
        {ideas.length > 0 && (
          <ul className={`divide-y divide-mint-deep ${promises.length ? "mt-5 border-t border-mint-deep" : "mt-1"}`}>
            {ideas.map((idea) => (
              <Idea
                key={idea.id}
                idea={idea}
                goal={goals.find((goal) => goal.id === idea.goal_id)}
              />
            ))}
          </ul>
        )}
        {wins.length > 0 && (
          <ul className="mt-5 space-y-1.5 border-t border-mint-deep pt-4 text-base">
            {wins.map((win) => (
              <li key={`${win.title}${win.settled_on}`} className="flex items-start gap-2">
                {win.status === "done" ? (
                  <Trophy size={18} aria-hidden className="mt-0.5 shrink-0 text-haldi-deep" />
                ) : (
                  <span aria-hidden className="mt-2.5 h-0.5 w-4 shrink-0 bg-dusk" />
                )}
                <span>
                  {win.title}
                  <span className="text-dusk">
                    {win.status === "done" ? ", done " : ", did not work out "}
                    {formatDay(win.settled_on)}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

/** An accepted trim: how much of its allowance is used so far. */
function PromiseRow({ promise }: { promise: Suggestion }) {
  const answer = useAnswerSuggestion();
  const { trial } = promise;
  const isOver = trial !== null && trial.spent_paise > trial.allowed_paise;
  const countOfDays = trial?.known_days === 1 ? "the first day" : `${trial?.known_days} days`;
  return (
    <li>
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="text-lg">{promise.title}</h3>
        {trial && (
          <span className="shrink-0 text-base text-dusk">
            Day {Math.min(trial.day, trial.total_days)} of {trial.total_days}
          </span>
        )}
      </div>
      {trial && (
        <div className="mt-2">
          <Meter
            label={`Used of the allowance for ${promise.title}`}
            value={trial.spent_paise}
            max={trial.allowed_paise}
            tone={isOver ? "chilli" : "leaf"}
          />
          <p className={`mt-1.5 text-base ${isOver ? "text-chilli" : "text-dusk"}`}>
            {trial.known_days === 0
              ? "The score starts with your first filled-in day."
              : isOver
                ? `${formatRounded(trial.spent_paise - trial.allowed_paise)} over for ${countOfDays}. A quiet day or two brings it back.`
                : `${formatRounded(trial.allowed_paise - trial.spent_paise)} under for ${countOfDays}. Keep going!`}
          </p>
        </div>
      )}
      {!trial && (
        <div className="mt-2 flex gap-2">
          <Button
            look="quiet"
            isBusy={answer.isPending}
            onClick={() => answer.mutate({ id: promise.id, status: "done" })}
          >
            <Check size={18} aria-hidden /> Done
          </Button>
        </div>
      )}
      <ErrorNote error={answer.error} />
    </li>
  );
}

function Idea({ idea, goal }: { idea: Suggestion; goal: Goal | undefined }) {
  const answer = useAnswerSuggestion();
  return (
    <li className="py-4 last:pb-0">
      <details name="ideas">
        <summary className="list-none [&::-webkit-details-marker]:hidden">
          <span className="flex items-start justify-between gap-3">
            <span className="text-lg leading-snug font-bold">{idea.title}</span>
            {idea.days_sooner > 0 && <SoonerBadge days={idea.days_sooner} />}
          </span>
          <span className="mt-0.5 block text-dusk">{idea.reason}</span>
          <span className="mt-1 inline-block font-medium underline underline-offset-4">
            Show me how
          </span>
        </summary>
        <Steps steps={idea.steps} />
      </details>
      <div className="mt-3 flex flex-wrap gap-2">
        <AcceptIdea idea={idea} goal={goal} />
        <Button
          look="quiet"
          isBusy={answer.isPending}
          onClick={() => answer.mutate({ id: idea.id, status: "dismissed" })}
        >
          Not for me
        </Button>
      </div>
      <ErrorNote error={answer.error} />
    </li>
  );
}

export function SoonerBadge({ days }: { days: number }) {
  return (
    <span className="shrink-0 rounded-full bg-leaf px-2.5 py-0.5 text-base font-semibold text-paper">
      {days} {days === 1 ? "day" : "days"} sooner
    </span>
  );
}

export function Steps({ steps }: { steps: string[] }) {
  return (
    <ol className="mt-3 space-y-2">
      {steps.map((step, index) => (
        <li key={step} className="flex gap-3">
          <span
            aria-hidden
            className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-haldi text-base font-bold"
          >
            {index + 1}
          </span>
          {step}
        </li>
      ))}
    </ol>
  );
}

/** Each kind of idea has its own way of saying yes. */
export function AcceptIdea({
  idea,
  goal,
  onAnswered,
}: {
  idea: Suggestion;
  goal: Goal | undefined;
  onAnswered?: () => void;
}) {
  const robot = useRobot();
  const answer = useAnswerSuggestion(onAnswered);
  const [isAdding, setIsAdding] = useState(false);

  if (idea.kind === "feed_gullak" && goal) {
    return (
      <>
        <Button look="action" onClick={() => setIsAdding(true)}>
          I moved it
        </Button>
        <Sheet title={`Add to ${goal.name}`} isOpen={isAdding} onClose={() => setIsAdding(false)}>
          <ContributionForm
            goal={goal}
            onDone={() => {
              setIsAdding(false);
              onAnswered?.();
            }}
          />
        </Sheet>
      </>
    );
  }
  if (idea.kind === "review_autopay") {
    return (
      <Link
        href="/plan?section=autopays"
        onClick={onAnswered}
        className="inline-flex min-h-11 items-center rounded-control bg-haldi px-4 font-semibold hover:bg-haldi/90"
      >
        Look at it
      </Link>
    );
  }
  if (idea.subject === "first_days") {
    return (
      <Button
        look="action"
        onClick={() => {
          onAnswered?.();
          robot.tell();
        }}
      >
        Tell my day
      </Button>
    );
  }
  if (idea.kind === "fill_days") {
    return (
      <Link
        href="/home#days"
        onClick={onAnswered}
        className="inline-flex min-h-11 items-center rounded-control bg-haldi px-4 font-semibold hover:bg-haldi/90"
      >
        Go to those days
      </Link>
    );
  }
  return (
    <Button
      look="action"
      isBusy={answer.isPending}
      onClick={() => answer.mutate({ id: idea.id, status: "accepted" })}
    >
      I’ll try it
    </Button>
  );
}
