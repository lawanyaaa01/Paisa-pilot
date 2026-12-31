import Link from "next/link";

import { Gullu, SpeechBubble } from "@/components/Gullu";

const WAYS_TO_TELL = [
  { language: "en", said: "Auto 120, usual chai, dinner with Riya 340" },
  { language: "hi", said: "ऑटो में 120 गए, फिर रोज़ वाली चाय" },
  { language: "mr", said: "रिक्षाला 120 आणि नेहमीचा चहा" },
] as const;

export default function LandingPage() {
  return (
    <main className="min-h-dvh bg-jamun text-paper">
      <div className="mx-auto grid min-h-dvh max-w-6xl content-center gap-12 px-5 py-12 lg:grid-cols-[3fr_2fr] lg:items-center">
        <div>
          <p className="mb-6 text-2xl font-extrabold text-haldi">GoalGullak</p>
          <h1 className="figure text-5xl leading-[1.02] sm:text-6xl lg:text-7xl">
            Will your money get you there in time?
          </h1>
          <p className="mt-6 max-w-lg text-xl text-paper/90">
            Name a goal, an amount and a date. Gullu looks at how you really spend, tells you the
            truth, and finds a way when it does not fit.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link
              href="/signup"
              className="inline-flex min-h-13 items-center rounded-control bg-haldi px-7 text-lg font-bold text-jamun hover:bg-haldi/90"
            >
              Create account
            </Link>
            <Link
              href="/login"
              className="inline-flex min-h-13 items-center rounded-control px-6 text-lg font-semibold underline underline-offset-4 hover:bg-jamun-light"
            >
              Log in
            </Link>
          </div>
        </div>

        <div className="flex flex-col items-center gap-6">
          <SpeechBubble tail="bottom" className="max-w-sm text-lg font-semibold">
            “Car by June? At your pace it is October. Skip a few Swiggy nights and June is back on.”
          </SpeechBubble>
          <Gullu mood="cheering" className="w-56" isDecorative={false} />
          <ul className="space-y-2 text-center text-lg">
            {WAYS_TO_TELL.map(({ language, said }) => (
              <li key={language} lang={language} className="rounded-full bg-jamun-light px-5 py-2">
                {said}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </main>
  );
}
