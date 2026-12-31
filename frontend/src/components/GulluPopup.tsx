"use client";

import { X } from "lucide-react";
import { useState } from "react";

import { api } from "@/lib/api";
import { useChange } from "@/lib/queries";
import type { Goal, Suggestion } from "@/lib/types";

import { AcceptIdea, SoonerBadge, Steps, useAnswerSuggestion } from "./GulluBoard";
import { Gullu } from "./Gullu";
import { Button } from "./ui";

interface GulluPopupProps {
  ideas: Suggestion[];
  goals: Goal[];
}

/**
 * The robot hops in with each new idea once. Whatever the person does here, an idea that is not
 * answered stays on the board.
 */
export function GulluPopup({ ideas, goals }: GulluPopupProps) {
  // Kept as they were when the robot arrived, so an answer does not shuffle the others.
  const [shown] = useState(ideas);
  const [index, setIndex] = useState(0);
  const markSeen = useChange(() => api("/suggestion-views", { method: "POST" }));
  const next = () => setIndex((current) => current + 1);
  const answer = useAnswerSuggestion(next);

  const idea = shown[index];
  const isClosed = index >= shown.length;

  function close() {
    setIndex(shown.length);
    markSeen.mutate(undefined);
  }
  function showNext() {
    if (index + 1 >= shown.length) close();
    else next();
  }
  if (isClosed || !idea) return null;

  return (
    <aside
      aria-label="New idea from Gullu"
      className="fixed inset-x-3 bottom-[calc(5.5rem+env(safe-area-inset-bottom))] z-20 mx-auto max-w-lg animate-hop-in md:right-8 md:bottom-8 md:left-auto md:mx-0 md:w-[30rem]"
    >
      <Gullu mood="cheering" className="relative z-10 -mb-5 ml-4 w-24" />
      <div className="max-h-[60dvh] overflow-y-auto rounded-sheet border-3 border-haldi bg-jamun p-5 text-paper shadow-[0_18px_50px_rgb(53_22_63/0.45)]">
        <div className="flex items-start justify-between gap-3">
          <p className="text-haldi">
            {shown.length === 1 ? "I found something" : `Idea ${index + 1} of ${shown.length}`}
          </p>
          <button
            type="button"
            aria-label="Close. The ideas stay on the board"
            onClick={close}
            className="-mt-2 -mr-2 grid size-11 shrink-0 place-items-center rounded-full hover:bg-jamun-light"
          >
            <X aria-hidden />
          </button>
        </div>
        <h2 className="text-2xl">{idea.title}</h2>
        <p className="mt-2">{idea.reason}</p>
        <div className="text-paper [&_span[aria-hidden]]:text-jamun">
          <Steps steps={idea.steps} />
        </div>
        {idea.days_sooner > 0 && (
          <p className="mt-4">
            <SoonerBadge days={idea.days_sooner} />
          </p>
        )}
        <div className="mt-5 flex flex-wrap gap-2">
          <AcceptIdea
            idea={idea}
            goal={goals.find((goal) => goal.id === idea.goal_id)}
            onAnswered={showNext}
          />
          <Button look="light" onClick={showNext}>
            Keep it on the board
          </Button>
          <Button
            look="onDark"
            isBusy={answer.isPending}
            onClick={() => {
              answer.mutate({ id: idea.id, status: "dismissed" });
              if (index + 1 >= shown.length) markSeen.mutate(undefined);
            }}
          >
            Not for me
          </Button>
        </div>
      </div>
    </aside>
  );
}
