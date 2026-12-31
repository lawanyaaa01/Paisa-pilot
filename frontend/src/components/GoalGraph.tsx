"use client";

import { type PointerEvent, useId, useLayoutEffect, useRef, useState } from "react";

import { addDays, countDays, formatFullDay, formatMonth } from "@/lib/dates";
import { formatRounded, formatShort } from "@/lib/money";
import type { Goal } from "@/lib/types";

const HEIGHT = 230;
const MARGIN = { top: 30, right: 16, bottom: 28, left: 8 };
const EMPTY_SPACE_AFTER = 0.06;

/** Money saved on a day if it grows evenly between two points. */
function between(day: number, from: Point, to: Point): number {
  if (day <= from.day) return from.saved;
  if (day >= to.day) return to.saved;
  return from.saved + ((to.saved - from.saved) * (day - from.day)) / (to.day - from.day);
}

interface Point {
  day: number;
  saved: number;
}

/**
 * One goal as two paths to the same amount: where the person is heading if nothing changes, and
 * where they would have to be to arrive on their date.
 */
export function GoalGraph({ goal, today }: { goal: Goal; today: string }) {
  const container = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(480);
  const [hoveredDay, setHoveredDay] = useState<number | null>(null);
  const fillId = useId();

  useLayoutEffect(() => {
    if (!container.current) return;
    const observer = new ResizeObserver(([entry]) => entry && setWidth(entry.contentRect.width));
    observer.observe(container.current);
    return () => observer.disconnect();
  }, []);

  const dayOf = (day: string) => countDays(goal.started_on, day);
  const now: Point = { day: dayOf(today), saved: goal.saved_paise };
  const wanted: Point = { day: dayOf(goal.target_date), saved: goal.target_paise };
  const expected: Point = goal.expected_on
    ? { day: dayOf(goal.expected_on), saved: goal.target_paise }
    : { day: wanted.day, saved: goal.saved_paise };
  const isLate = goal.expected_on === null || expected.day > wanted.day;
  const lastDay = Math.max(1, wanted.day, expected.day) * (1 + EMPTY_SPACE_AFTER);

  const plotRight = width - MARGIN.right;
  const toX = (day: number) => MARGIN.left + (day / lastDay) * (plotRight - MARGIN.left);
  const toY = (saved: number) =>
    HEIGHT -
    MARGIN.bottom -
    (saved / goal.target_paise) * (HEIGHT - MARGIN.top - MARGIN.bottom);

  const history = goal.saved_history.map((point) => ({
    day: dayOf(point.day),
    saved: point.saved_paise,
  }));
  const pastLine = [...history, now].map(({ day, saved }) => `${toX(day)},${toY(saved)}`);
  const pastArea = [`${toX(0)},${toY(0)}`, ...pastLine, `${toX(now.day)},${toY(0)}`].join(" ");
  const paceColour = isLate ? "stroke-rani" : "stroke-leaf";
  const paceFill = isLate ? "fill-rani" : "fill-leaf";

  function trackPointer(event: PointerEvent<SVGSVGElement>) {
    const x = event.clientX - event.currentTarget.getBoundingClientRect().left;
    const day = ((x - MARGIN.left) / (plotRight - MARGIN.left)) * lastDay;
    setHoveredDay(Math.round(Math.min(lastDay, Math.max(now.day, day))));
  }

  const summary = goal.expected_on
    ? `${goal.name}: at this pace ${formatRounded(goal.target_paise)} is reached on ${formatFullDay(goal.expected_on)}. The date you want is ${formatFullDay(goal.target_date)}.`
    : `${goal.name}: nothing is being saved right now, so the line stays flat at ${formatRounded(goal.saved_paise)}. The date you want is ${formatFullDay(goal.target_date)}.`;
  const isWantedLabelOnLeft = toX(wanted.day) > width * 0.6;

  const dateLabelY = HEIGHT - 8;

  return (
    <figure>
      <div ref={container} className="relative" style={{ height: HEIGHT }}>
        <svg
          width={width}
          height={HEIGHT}
          role="img"
          aria-label={summary}
          onPointerMove={trackPointer}
          onPointerDown={trackPointer}
          onPointerLeave={() => setHoveredDay(null)}
          className="absolute inset-0 touch-pan-y"
        >
          <defs>
            <linearGradient id={fillId} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" stopColor="var(--color-haldi)" stopOpacity="0.9" />
              <stop offset="1" stopColor="var(--color-haldi)" stopOpacity="0.35" />
            </linearGradient>
          </defs>

          <line x1={MARGIN.left} x2={plotRight} y1={toY(0)} y2={toY(0)} className="stroke-dusk/30" />
          <line
            x1={MARGIN.left}
            x2={plotRight}
            y1={toY(goal.target_paise)}
            y2={toY(goal.target_paise)}
            className="stroke-dusk/30"
          />
          <text x={MARGIN.left} y={toY(goal.target_paise) - 9} className="fill-dusk text-[15px]">
            {formatShort(goal.target_paise)}
          </text>

          <polygon points={pastArea} fill={`url(#${fillId})`} />
          <line
            x1={toX(wanted.day)}
            x2={toX(wanted.day)}
            y1={MARGIN.top - 6}
            y2={toY(0)}
            className="stroke-jamun/50"
            strokeDasharray="2 4"
          />
          <text
            x={toX(wanted.day) + (isWantedLabelOnLeft ? -6 : 6)}
            y={toY(goal.target_paise) - 9}
            textAnchor={isWantedLabelOnLeft ? "end" : "start"}
            className="fill-jamun text-[15px] font-semibold"
          >
            Your date
          </text>

          <line
            x1={toX(now.day)}
            y1={toY(now.saved)}
            x2={toX(wanted.day)}
            y2={toY(wanted.saved)}
            strokeWidth={2}
            strokeDasharray="6 6"
            className="stroke-dusk"
          />
          <line
            x1={toX(now.day)}
            y1={toY(now.saved)}
            x2={toX(expected.day)}
            y2={toY(expected.saved)}
            strokeWidth={4}
            strokeLinecap="round"
            className={paceColour}
          />
          {goal.expected_on && (
            <circle
              cx={toX(expected.day)}
              cy={toY(expected.saved)}
              r={7}
              strokeWidth={2}
              className={`stroke-paper ${paceFill}`}
            />
          )}
          <circle
            cx={toX(now.day)}
            cy={toY(now.saved)}
            r={6}
            strokeWidth={2}
            className="fill-jamun stroke-paper"
          />

          <text x={MARGIN.left} y={dateLabelY} className="fill-dusk text-[15px]">
            {now.day < lastDay * 0.2 ? "Today" : formatMonth(goal.started_on)}
          </text>
          <text
            x={plotRight}
            y={dateLabelY}
            textAnchor="end"
            className="fill-dusk text-[15px]"
          >
            {formatMonth(addDays(goal.started_on, Math.max(wanted.day, expected.day)))}
          </text>

          {hoveredDay !== null && (
            <line
              x1={toX(hoveredDay)}
              x2={toX(hoveredDay)}
              y1={MARGIN.top}
              y2={toY(0)}
              className="stroke-jamun/60"
            />
          )}
        </svg>

        {hoveredDay !== null && (
          <div
            aria-hidden
            style={{ left: Math.min(Math.max(toX(hoveredDay) - 95, 0), Math.max(0, width - 190)) }}
            className="pointer-events-none absolute top-0 w-[190px] rounded-control bg-jamun px-3 py-2 text-[15px] leading-snug text-paper"
          >
            <p className="font-semibold">{formatFullDay(addDays(goal.started_on, hoveredDay))}</p>
            <p>At your pace {formatRounded(between(hoveredDay, now, expected))}</p>
            <p>Needed {formatRounded(between(hoveredDay, now, wanted))}</p>
          </div>
        )}
      </div>

      <figcaption className="mt-1 flex flex-wrap gap-x-5 gap-y-1 text-base text-dusk">
        <Key className={isLate ? "bg-rani" : "bg-leaf"}>If you go on like this</Key>
        <Key className="bg-[repeating-linear-gradient(90deg,var(--color-dusk)_0_5px,transparent_5px_9px)]">
          What your date needs
        </Key>
        {goal.saved_paise > 0 && now.day > 0 && <Key className="bg-haldi">Saved so far</Key>}
      </figcaption>
    </figure>
  );
}

function Key({ className, children }: { className: string; children: string }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span aria-hidden className={`h-1 w-6 rounded-full ${className}`} />
      {children}
    </span>
  );
}
