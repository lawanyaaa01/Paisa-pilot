"use client";

import { type ReactNode, useMemo, useState } from "react";

import { today } from "@/lib/dates";
import { useUser } from "@/lib/queries";
import { type RobotActions, RobotContext, type TellMode } from "@/lib/robot";
import type { AiTask, GoalDraft } from "@/lib/types";

import { ExpenseSheet } from "./ExpenseSheet";
import { GoalSheet } from "./GoalSheet";
import { Navigation } from "./Navigation";
import { ReadyNotice } from "./ReadyNotice";
import { TellGullu } from "./TellGullu";
import { ErrorNote, Loading } from "./ui";

type OpenSheet =
  | { name: "tell"; mode: TellMode; day: string; taskId: string | null }
  | { name: "expense"; day: string }
  | { name: "goal"; draft: GoalDraft | null }
  | null;

/** The navigation and the sheets that can be opened from any page. */
export function AppShell({ children }: { children: ReactNode }) {
  const user = useUser();
  const [sheet, setSheet] = useState<OpenSheet>(null);
  const close = () => setSheet(null);

  const actions = useMemo<RobotActions>(
    () => ({
      tell: (mode = "story", day = today()) =>
        setSheet({ name: "tell", mode, day, taskId: null }),
      typeExpense: (day = today()) => setSheet({ name: "expense", day }),
      planGoal: (draft) => setSheet({ name: "goal", draft: draft ?? null }),
    }),
    [],
  );

  function openAnswer(task: AiTask) {
    setSheet({ name: "tell", mode: "story", day: today(), taskId: task.id });
  }

  const tell = sheet?.name === "tell" ? sheet : null;
  return (
    <RobotContext value={actions}>
      <Navigation />
      <main className="mx-auto max-w-7xl px-4 pt-5 pb-32 md:px-8 md:pt-2 md:pb-16">
        {user.isPending ? <Loading /> : children}
        <ErrorNote error={user.error} />
      </main>
      {sheet === null && <ReadyNotice onOpen={openAnswer} />}
      <TellGullu
        mode={tell?.mode ?? "story"}
        day={tell?.day ?? today()}
        taskId={tell?.taskId ?? null}
        isOpen={tell !== null}
        onClose={close}
      />
      <ExpenseSheet
        expense={null}
        day={sheet?.name === "expense" ? sheet.day : undefined}
        isOpen={sheet?.name === "expense"}
        onClose={close}
      />
      <GoalSheet
        draft={sheet?.name === "goal" ? sheet.draft : null}
        isOpen={sheet?.name === "goal"}
        onClose={close}
      />
    </RobotContext>
  );
}
