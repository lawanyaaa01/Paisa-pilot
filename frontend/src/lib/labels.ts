import {
  BookOpen,
  Bus,
  CircleEllipsis,
  Clapperboard,
  Gift,
  HeartPulse,
  type LucideIcon,
  Plane,
  Receipt,
  Scissors,
  ShoppingBag,
  ShoppingBasket,
  Utensils,
} from "lucide-react";

import type { Badge, Category, GoalVerdict, Frequency, Language, Mood, RecoveryStrategy } from "./types";

export const CATEGORIES: Record<Category, { label: string; icon: LucideIcon }> = {
  food: { label: "Food", icon: Utensils },
  groceries: { label: "Groceries", icon: ShoppingBasket },
  transport: { label: "Transport", icon: Bus },
  shopping: { label: "Shopping", icon: ShoppingBag },
  entertainment: { label: "Entertainment", icon: Clapperboard },
  bills: { label: "Bills", icon: Receipt },
  health: { label: "Health", icon: HeartPulse },
  education: { label: "Education", icon: BookOpen },
  travel: { label: "Travel", icon: Plane },
  personal_care: { label: "Personal care", icon: Scissors },
  gifts: { label: "Gifts", icon: Gift },
  other: { label: "Other", icon: CircleEllipsis },
};

export const CATEGORY_OPTIONS = (Object.keys(CATEGORIES) as Category[]).map((value) => ({
  value,
  label: CATEGORIES[value].label,
}));

export const MOODS: Record<Mood, { label: string; emoji: string }> = {
  happy: { label: "Happy", emoji: "😊" },
  neutral: { label: "Okay", emoji: "😐" },
  stressed: { label: "Stressed", emoji: "😣" },
  bored: { label: "Bored", emoji: "🥱" },
};

export const LANGUAGES: Record<Language, { label: string; speechCode: string; hint: string }> = {
  en: {
    label: "English",
    speechCode: "en-IN",
    hint: "Took an auto for 120, had my usual chai, then 340 on dinner with Riya",
  },
  hi: {
    label: "हिन्दी",
    speechCode: "hi-IN",
    hint: "ऑटो में 120 गए, रोज़ वाली चाय पी, फिर रिया के साथ खाने पर 340",
  },
  mr: {
    label: "मराठी",
    speechCode: "mr-IN",
    hint: "रिक्षाला 120 गेले, नेहमीचा चहा घेतला, मग रियासोबत जेवणावर 340",
  },
};

export const FREQUENCIES: Record<Frequency, string> = {
  weekly: "Every week",
  monthly: "Every month",
  quarterly: "Every 3 months",
  yearly: "Every year",
};

export const STRATEGIES: Record<RecoveryStrategy, { label: string; summary: string }> = {
  absorb: {
    label: "Absorb it",
    summary: "Move unused room from your other categories. The month stays on track.",
  },
  spread: { label: "Spread it", summary: "Pay it back in equal parts over the next 3 months." },
  borrow: { label: "Borrow it", summary: "Take it from next month's money." },
  delay_goal: { label: "Delay a goal", summary: "Save less towards your goals this month." },
  trim_event: { label: "Trim an event", summary: "Plan to spend less on your next event." },
};

export const BADGES: Record<Badge, { label: string; howTo: string }> = {
  first_goal: { label: "First goal", howTo: "Reach a savings goal" },
  comeback_kid: { label: "Comeback kid", howTo: "Finish a recovery plan" },
  subscription_slayer: { label: "Subscription slayer", howTo: "Cancel an autopay" },
  week_streak: { label: "Week streak", howTo: "Log 7 days in a row" },
};

export const VERDICTS: Record<GoalVerdict, { label: string; tone: "good" | "close" | "bad" | "calm" }> =
  {
    on_track: { label: "Reachable", tone: "good" },
    tight: { label: "Reachable, but tight", tone: "close" },
    short: { label: "Not by this date", tone: "bad" },
    nothing_to_save: { label: "Nothing left to save", tone: "bad" },
    needs_income: { label: "Waiting for your income", tone: "calm" },
    reached: { label: "Done!", tone: "good" },
    paused: { label: "Paused", tone: "calm" },
  };
