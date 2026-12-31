import { formatRounded } from "@/lib/money";
import type { Dashboard } from "@/lib/types";

interface Part {
  label: string;
  paise: number;
  colour: string;
}

/** A normal month as one bar: what the bills take, what daily life takes, and what is left. */
export function MoneyFlow({ money }: { money: Dashboard["money"] }) {
  const income = money.income_paise ?? 0;
  const saving = Math.max(0, money.saving_monthly_paise);
  const goingOut = money.autopays_monthly_paise + money.spending_monthly_paise;
  // While spending is still unknown, whatever is neither a bill nor the assumed saving is life.
  const spending = money.is_rough_guess
    ? Math.max(0, income - money.autopays_monthly_paise - saving)
    : money.spending_monthly_paise;

  const parts: Part[] = [
    { label: "Autopays", paise: money.autopays_monthly_paise, colour: "bg-neel" },
    { label: "Daily life", paise: spending, colour: "bg-candy" },
    { label: "Can save", paise: saving, colour: "bg-haldi-deep" },
  ].filter((part) => part.paise > 0);
  const total = parts.reduce((sum, part) => sum + part.paise, 0);
  if (total === 0) return null;

  return (
    <figure>
      <div aria-hidden className="flex h-7 gap-[3px] overflow-hidden rounded-full">
        {parts.map((part) => (
          <div
            key={part.label}
            className={part.colour}
            style={{ width: `${(part.paise / total) * 100}%`, minWidth: 6 }}
          />
        ))}
      </div>
      <figcaption>
        <dl className="mt-3 flex flex-wrap gap-x-7 gap-y-2">
          {parts.map((part) => (
            <div key={part.label}>
              <dt className="flex items-center gap-2 text-paper/80">
                <span aria-hidden className={`size-3 rounded-full ${part.colour}`} />
                {part.label}
              </dt>
              <dd className="text-lg font-bold">
                {money.is_rough_guess && "about "}
                {formatRounded(part.paise)}
              </dd>
            </div>
          ))}
        </dl>
        {!money.is_rough_guess && goingOut > income && (
          <p className="mt-3 font-medium text-haldi">
            {formatRounded(goingOut - income)} more goes out than comes in each month.
          </p>
        )}
      </figcaption>
    </figure>
  );
}
