/** React Query hooks. Any change refetches everything on screen, because all numbers connect. */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./api";
import type {
  AiTask,
  Autopay,
  Category,
  Dashboard,
  DailyTotal,
  ExpensePage,
  Features,
  GoalPlan,
  RecoveryOptions,
  RecoveryPlan,
  Summary,
  User,
} from "./types";

const FASTEST_POLL_MS = 1_000;
const SLOWEST_POLL_MS = 10_000;
const RETELLING_POLL_MS = 5_000;

export const useUser = () =>
  useQuery({ queryKey: ["user"], queryFn: () => api<User>("/users/me") });

export const useDashboard = () =>
  useQuery({ queryKey: ["dashboard"], queryFn: () => api<Dashboard>("/dashboard") });

export const useGoalPlan = (goalId: string, isWaitingForGemini: boolean) =>
  useQuery({
    queryKey: ["goal-plan", goalId],
    queryFn: () => api<GoalPlan>(`/goals/${goalId}/plan`),
    refetchInterval: ({ state }) =>
      isWaitingForGemini && state.data?.can_be_personalised ? RETELLING_POLL_MS : false,
  });

/** Answers from Gemini can take minutes, so it is asked about less often as time goes on. */
export const useAiTasks = () =>
  useQuery({
    queryKey: ["ai-tasks"],
    queryFn: () => api<AiTask[]>("/ai-tasks"),
    refetchInterval: ({ state }) => pollDelay(state.data ?? []),
  });

function pollDelay(tasks: AiTask[]): number | false {
  const waiting = tasks.filter(isWorking);
  if (waiting.length === 0) return false;
  const youngest = Math.min(...waiting.map((task) => Date.now() - Date.parse(task.created_at)));
  return Math.min(SLOWEST_POLL_MS, Math.max(FASTEST_POLL_MS, youngest / 6));
}

export function isWorking(task: AiTask): boolean {
  return task.status === "queued" || task.status === "running";
}

export const useSummary = () =>
  useQuery({ queryKey: ["summary"], queryFn: () => api<Summary>("/summary") });

export const useFeatures = () =>
  useQuery({
    queryKey: ["features"],
    queryFn: () => api<Features>("/features"),
    staleTime: Infinity,
  });

export const useAutopays = () =>
  useQuery({ queryKey: ["autopays"], queryFn: () => api<Autopay[]>("/autopays") });

export const useRecoveryPlans = () =>
  useQuery({ queryKey: ["recovery-plans"], queryFn: () => api<RecoveryPlan[]>("/recovery-plans") });

export const useRecoveryOptions = (category: Category | null) =>
  useQuery({
    queryKey: ["recovery-options", category],
    queryFn: () =>
      api<RecoveryOptions>(`/recovery-options${category ? `?category=${category}` : ""}`),
  });

export const useDailyTotals = (from: string, to: string) =>
  useQuery({
    queryKey: ["daily-totals", from, to],
    queryFn: () => api<DailyTotal[]>(`/daily-totals?from=${from}&to=${to}`),
    placeholderData: (previous) => previous,
  });

export interface ExpenseFilters {
  category: Category | null;
  from: string;
  to: string;
  limit: number;
  offset: number;
}

export const useExpenses = (filters: ExpenseFilters) =>
  useQuery({
    queryKey: ["expenses", filters],
    queryFn: () => {
      const params = new URLSearchParams({
        from: filters.from,
        to: filters.to,
        limit: String(filters.limit),
        offset: String(filters.offset),
      });
      if (filters.category) params.set("category", filters.category);
      return api<ExpensePage>(`/expenses?${params}`);
    },
    placeholderData: (previous) => previous,
  });

/** For anything that changes data. `onSuccess` runs once the change is saved. */
export function useChange<Input, Result = unknown>(
  change: (input: Input) => Promise<Result>,
  onSuccess?: (result: Result) => void,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: change,
    onSuccess: async (result) => {
      onSuccess?.(result);
      await queryClient.invalidateQueries();
    },
  });
}
