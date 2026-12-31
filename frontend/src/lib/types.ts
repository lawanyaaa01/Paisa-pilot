/** Names for the generated API types. Run `npm run generate:types` after changing the API. */

import type { components } from "./api-schema";

type Schemas = components["schemas"];

export type AiTask = Schemas["AiTaskResponse"];
export type Autopay = Schemas["AutopayResponse"];
export type Badge = Schemas["Badge"];
export type Category = Schemas["Category"];
export type CategoryStatus = Schemas["CategoryStatusResponse"];
export type Dashboard = Schemas["DashboardResponse"];
export type DailyTotal = Schemas["DailyTotalResponse"];
export type DayRow = Schemas["DayRow"];
export type Expense = Schemas["ExpenseResponse"];
export type ExpenseCreate = Schemas["ExpenseCreate"];
export type ExpenseDraft = Schemas["ExpenseDraft"];
export type ExpensePage = Schemas["Page_ExpenseResponse_"];
export type Features = Schemas["FeaturesResponse"];
export type Frequency = Schemas["Frequency"];
export type Goal = Schemas["GoalResponse"];
export type GoalDraft = Schemas["GoalDraft"];
export type GoalPlan = Schemas["GoalPlanResponse"];
export type GoalPreview = Schemas["GoalPreviewResponse"];
export type GoalVerdict = Schemas["GoalResponse"]["verdict"];
export type Habit = Schemas["HabitResponse"];
export type Language = Schemas["Language"];
export type MessageReply = Schemas["MessageReply"];
export type Mood = Schemas["Mood"];
export type PlannedEvent = Schemas["EventStatusResponse"];
export type PlanChoice = Schemas["PlanChoiceResponse"];
export type RecoveryOption = Schemas["RecoveryOptionResponse"];
export type RecoveryOptions = Schemas["RecoveryOptionsResponse"];
export type RecoveryPlan = Schemas["RecoveryPlanResponse"];
export type RecoveryStrategy = Schemas["RecoveryStrategy"];
export type Simulation = Schemas["SimulationResponse"];
export type Suggestion = Schemas["SuggestionResponse"];
export type Summary = Schemas["SummaryResponse"];
export type User = Schemas["UserResponse"];
export type UserUpdate = Schemas["UserUpdate"];
