"use client";

import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";

import {
  Button,
  ErrorNote,
  Loading,
  Meter,
  MoneyField,
  PageTitle,
  SelectField,
  TextField,
} from "@/components/ui";
import { api } from "@/lib/api";
import { formatDay } from "@/lib/dates";
import { BADGES, LANGUAGES } from "@/lib/labels";
import { parseRupees, toRupeeInput } from "@/lib/money";
import { hasPushSubscription, subscribeToPush, unsubscribeFromPush } from "@/lib/push";
import { useChange, useFeatures, useSummary, useUser } from "@/lib/queries";
import { useSession } from "@/lib/session";
import type { Badge, Language, Summary, User, UserUpdate } from "@/lib/types";

const NO_REMINDER = "off";
const REMINDER_OPTIONS = [
  ...[18, 19, 20, 21, 22, 23].map((hour) => ({ value: String(hour), label: `${hour - 12} pm` })),
  { value: NO_REMINDER, label: "Do not remind me" },
];
const ALL_BADGES = Object.keys(BADGES) as Badge[];
const LANGUAGE_OPTIONS = (Object.keys(LANGUAGES) as Language[]).map((value) => ({
  value,
  label: LANGUAGES[value].label,
}));

export default function MePage() {
  const user = useUser();
  const summary = useSummary();
  const { signOut } = useSession();

  if (!user.data) return user.error ? <ErrorNote error={user.error} /> : <Loading />;
  return (
    <>
      <PageTitle
        action={
          <Button look="light" onClick={() => void signOut()}>
            Log out
          </Button>
        }
      >
        {user.data.display_name}
      </PageTitle>
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <div className="space-y-5">
          <Settings key={user.data.id} user={user.data} />
          <Reminder user={user.data} />
        </div>
        <div className="space-y-5">
          {summary.data && (
            <>
              <HealthPanel summary={summary.data} />
              <BadgePanel earned={summary.data.badges} />
              <SurvivalMode isOn={summary.data.is_survival_mode} user={user.data} />
            </>
          )}
          <DeleteAccount />
        </div>
      </div>
    </>
  );
}

function Reminder({ user }: { user: User }) {
  const features = useFeatures();
  const saveHour = useChange((hour: number | null) =>
    api("/users/me", { method: "PATCH", body: { reminder_hour: hour } }),
  );
  const publicKey = features.data?.push_public_key ?? null;
  const [isSubscribed, setIsSubscribed] = useState(false);
  const push = useMutation({
    mutationFn: async (isOn: boolean) => {
      if (isOn && publicKey) await subscribeToPush(publicKey);
      if (!isOn) await unsubscribeFromPush();
      return isOn;
    },
    onSuccess: setIsSubscribed,
  });

  useEffect(() => {
    void hasPushSubscription().then(setIsSubscribed);
  }, []);

  return (
    <section className="space-y-4 rounded-sheet bg-paper p-5">
      <div>
        <h2 className="text-xl">End-of-day reminder</h2>
        <p className="mt-1 text-dusk">
          If a day is still blank at this hour, Gullu asks about it. If it stays blank, your recent
          average is used.
        </p>
      </div>
      <SelectField
        label="Remind me at"
        value={user.reminder_hour === null ? NO_REMINDER : String(user.reminder_hour)}
        options={REMINDER_OPTIONS}
        onChange={(hour) => saveHour.mutate(hour === NO_REMINDER ? null : Number(hour))}
      />
      {publicKey && user.reminder_hour !== null && (
        <Button
          look={isSubscribed ? "quiet" : "primary"}
          isBusy={push.isPending}
          onClick={() => push.mutate(!isSubscribed)}
        >
          {isSubscribed ? "Stop notifications on this device" : "Also notify this device"}
        </Button>
      )}
      <ErrorNote error={saveHour.error ?? push.error} />
    </section>
  );
}

function HealthPanel({ summary }: { summary: Summary }) {
  const { health, streak_days: streakDays } = summary;
  const parts = [
    { label: "Staying within limits", points: health.budget_points, max: 40 },
    { label: "Keeping pace to payday", points: health.pace_points, max: 25 },
    { label: `Logging every day (${streakDays}-day streak)`, points: health.habit_points, max: 20 },
    { label: "Saving for goals", points: health.goal_points, max: 15 },
  ];
  return (
    <section className="rounded-sheet bg-paper p-5">
      <h2 className="text-xl">Money health: {health.total} of 100</h2>
      <ul className="mt-3 space-y-3">
        {parts.map((part) => (
          <li key={part.label}>
            <p className="mb-1 flex justify-between gap-3">
              <span>{part.label}</span>
              <span>
                {part.points} of {part.max}
              </span>
            </p>
            <Meter label={part.label} value={part.points} max={part.max} tone="leaf" />
          </li>
        ))}
      </ul>
    </section>
  );
}

function BadgePanel({ earned }: { earned: Badge[] }) {
  return (
    <section className="rounded-sheet bg-paper p-5">
      <h2 className="text-xl">Badges</h2>
      <ul className="mt-3 grid grid-cols-2 gap-3">
        {ALL_BADGES.map((badge) => {
          const isEarned = earned.includes(badge);
          return (
            <li
              key={badge}
              className={`rounded-control p-3 ${isEarned ? "bg-haldi" : "border border-dashed border-dusk/60"}`}
            >
              <p className="font-semibold">{BADGES[badge].label}</p>
              <p className={isEarned ? "" : "text-dusk"}>
                {isEarned ? "Earned" : BADGES[badge].howTo}
              </p>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function SurvivalMode({ isOn, user }: { isOn: boolean; user: User }) {
  const toggle = useChange((isSurvivalMode: boolean) =>
    api("/users/me", { method: "PATCH", body: { is_survival_mode: isSurvivalMode } }),
  );
  return (
    <section className="rounded-sheet bg-paper p-5">
      <h2 className="text-xl">{isOn ? "Survival mode is on" : "Broke till payday?"}</h2>
      <p className="mt-1 mb-4 text-dusk">
        {isOn && user.survival_mode_until
          ? `Goals are paused until ${formatDay(user.survival_mode_until)}. Stick to food, travel to work or college, and bills.`
          : "Survival mode pauses your goals until payday, so all that money goes to essentials."}
      </p>
      <ErrorNote error={toggle.error} />
      <Button
        look={isOn ? "quiet" : "primary"}
        isBusy={toggle.isPending}
        onClick={() => toggle.mutate(!isOn)}
      >
        {isOn ? "Turn off" : "Turn on survival mode"}
      </Button>
    </section>
  );
}

function Settings({ user }: { user: User }) {
  const [name, setName] = useState(user.display_name);
  const [language, setLanguage] = useState<Language>(user.language);
  const [income, setIncome] = useState(
    user.monthly_income_paise === null ? "" : toRupeeInput(user.monthly_income_paise),
  );
  const [payday, setPayday] = useState(String(user.payday));
  const incomePaise = parseRupees(income);
  const save = useChange((changes: UserUpdate) =>
    api("/users/me", { method: "PATCH", body: changes }),
  );

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate({
      display_name: name,
      language,
      ...(incomePaise === null ? {} : { monthly_income_paise: incomePaise }),
      payday: Number(payday),
    });
  }

  return (
    <form onSubmit={submit} className="space-y-4 rounded-sheet bg-paper p-5">
      <h2 className="text-xl">Settings</h2>
      <TextField
        label="Name"
        value={name}
        maxLength={60}
        onChange={(event) => setName(event.target.value)}
        required
      />
      <SelectField
        label="Language Gullu speaks"
        value={language}
        options={LANGUAGE_OPTIONS}
        onChange={setLanguage}
      />
      <div className="grid grid-cols-2 gap-3">
        <MoneyField
          label="Monthly income"
          value={income}
          onChange={(event) => setIncome(event.target.value)}
        />
        <TextField
          label="Payday"
          type="number"
          min={1}
          max={31}
          value={payday}
          onChange={(event) => setPayday(event.target.value)}
          required
        />
      </div>
      <ErrorNote error={save.error} />
      <Button type="submit" isBusy={save.isPending} disabled={income !== "" && incomePaise === null}>
        Save changes
      </Button>
      {save.isSuccess && (
        <p role="status" className="text-leaf">
          Changes saved.
        </p>
      )}
    </form>
  );
}

function DeleteAccount() {
  const { signOut } = useSession();
  const [isConfirming, setIsConfirming] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function deleteAccount() {
    try {
      await api("/users/me", { method: "DELETE" });
      await signOut();
    } catch (failure) {
      setError(failure);
    }
  }

  return (
    <section className="px-1">
      <p className="mb-2 text-dusk">
        Recordings and bills are deleted as soon as they have been read. Google Gemini reads them, and also words Gullu’s ideas from your totals and the things you buy often.
      </p>
      <ErrorNote error={error} />
      <Button
        look="danger"
        onClick={() => (isConfirming ? void deleteAccount() : setIsConfirming(true))}
      >
        {isConfirming ? "Yes, delete everything I have saved" : "Delete account"}
      </Button>
    </section>
  );
}
