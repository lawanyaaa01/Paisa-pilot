"use client";

import { useEffect, useRef } from "react";

import { isWorking, useAiTasks } from "@/lib/queries";
import type { AiTask } from "@/lib/types";

import { Gullu } from "./Gullu";

function describe(task: AiTask): string {
  if (task.status === "failed") return "I got stuck on one. Tap to try again.";
  const count = task.bill?.expense_drafts.length ?? task.message?.expense_drafts.length ?? 0;
  if (task.kind === "bill") return `I read your bill. Tap to check ${count === 1 ? "it" : "them"}.`;
  return count > 0 ? "I wrote your day down. Tap to check it." : "I have an answer for you.";
}

/** The robot calls the person back when a slow answer is ready, wherever they are in the app. */
export function ReadyNotice({ onOpen }: { onOpen: (task: AiTask) => void }) {
  const tasks = useAiTasks();
  const ready = tasks.data?.find((task) => !isWorking(task));
  const waitingCount = tasks.data?.filter(isWorking).length ?? 0;
  const pageTitle = useRef<string | null>(null);

  useEffect(() => {
    // Also seen from another browser tab.
    if (ready) {
      pageTitle.current ??= document.title;
      document.title = "Gullu is ready!";
    } else if (pageTitle.current) {
      document.title = pageTitle.current;
      pageTitle.current = null;
    }
  }, [ready]);

  if (!ready && waitingCount === 0) return null;
  return (
    <div
      aria-live="polite"
      className="fixed inset-x-3 top-3 z-30 mx-auto w-fit max-w-md md:top-auto md:right-auto md:bottom-8 md:left-8 md:mx-0"
    >
      {ready ? (
        <button
          type="button"
          onClick={() => onOpen(ready)}
          className="flex animate-hop-in items-center gap-3 rounded-full bg-haldi py-2 pr-6 pl-3 text-left text-lg font-semibold text-jamun shadow-[0_10px_30px_rgb(53_22_63/0.4)]"
        >
          <Gullu mood={ready.status === "failed" ? "worried" : "cheering"} className="w-12" />
          {describe(ready)}
        </button>
      ) : (
        <p className="flex items-center gap-2 rounded-full bg-paper py-1 pr-5 pl-2 shadow-[0_6px_20px_rgb(53_22_63/0.25)]">
          <Gullu mood="thinking" className="w-9" />
          Still working on it
        </p>
      )}
    </div>
  );
}
