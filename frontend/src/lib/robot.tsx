"use client";

import { createContext, useContext } from "react";

import type { GoalDraft } from "./types";

export type TellMode = "story" | "bill";

/** Opens the robot's sheets from anywhere in the app. */
export interface RobotActions {
  /** Tell the robot about a day. Without a day, it is about today. */
  tell: (mode?: TellMode, day?: string) => void;
  typeExpense: (day?: string) => void;
  planGoal: (draft?: GoalDraft) => void;
}

export const RobotContext = createContext<RobotActions | null>(null);

export function useRobot(): RobotActions {
  const actions = useContext(RobotContext);
  if (!actions) throw new Error("useRobot needs the app shell around it");
  return actions;
}
