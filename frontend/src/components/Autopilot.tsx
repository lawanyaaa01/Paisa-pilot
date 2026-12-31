import Link from "next/link";

import { CATEGORIES } from "@/lib/labels";
import { formatRounded } from "@/lib/money";
import type { Dashboard } from "@/lib/types";

/** Money that leaves by itself: habits nobody decides on, and autopays. */
export function Autopilot({ autopilot }: { autopilot: Dashboard["autopilot"] }) {
  const { habits, autopays_monthly_paise: autopays, autopay_count: autopayCount } = autopilot;
  if (habits.length === 0 && autopayCount === 0) return null;
  const largest = Math.max(autopays, ...habits.map((habit) => habit.monthly_paise));

  return (
    <section className="rounded-sheet bg-jamun p-5 text-paper sm:p-6">
      <h2 className="text-2xl">On autopilot</h2>
      <p className="mt-1 text-paper/80">
        <strong className="text-haldi">{formatRounded(autopilot.total_monthly_paise)}</strong> a
        month leaves without you really deciding.
      </p>
      <ul className="mt-4 space-y-3">
        {habits.map((habit) => {
          const { icon: Icon, label } = CATEGORIES[habit.category];
          return (
            <Row
              key={`${habit.label}${habit.category}`}
              icon={<Icon size={18} aria-label={label} />}
              name={habit.label}
              detail={`${Math.round(habit.times_per_month)} times, ${formatRounded(habit.average_paise)} each`}
              paise={habit.monthly_paise}
              share={habit.monthly_paise / largest}
            />
          );
        })}
        {autopayCount > 0 && (
          <Row
            name={autopayCount === 1 ? "1 autopay" : `${autopayCount} autopays`}
            detail={
              <Link href="/plan?section=autopays" className="underline underline-offset-4">
                Check them
              </Link>
            }
            paise={autopays}
            share={autopays / largest}
          />
        )}
      </ul>
    </section>
  );
}

interface RowProps {
  icon?: React.ReactNode;
  name: string;
  detail: React.ReactNode;
  paise: number;
  share: number;
}

function Row({ icon, name, detail, paise, share }: RowProps) {
  return (
    <li>
      <div className="flex items-baseline justify-between gap-3">
        <span className="flex min-w-0 items-center gap-2">
          {icon}
          <span className="truncate font-semibold">{name}</span>
          <span className="shrink-0 text-base text-paper/80">{detail}</span>
        </span>
        <span className="font-bold">{formatRounded(paise)}</span>
      </div>
      <div
        aria-hidden
        className="mt-1.5 h-1.5 rounded-full bg-candy"
        style={{ width: `${Math.max(2, share * 100)}%` }}
      />
    </li>
  );
}
