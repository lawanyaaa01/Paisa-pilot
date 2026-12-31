/** Dates travel as YYYY-MM-DD and mean a calendar day in India, whatever the device says. */

const TIMEZONE = "Asia/Kolkata";
const MS_PER_DAY = 24 * 60 * 60 * 1000;

const shortDay = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
const monthAndYear = new Intl.DateTimeFormat("en-IN", {
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
const fullDay = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});
const weekdayAndDay = new Intl.DateTimeFormat("en-IN", {
  weekday: "short",
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
const weekday = new Intl.DateTimeFormat("en-IN", { weekday: "long", timeZone: "UTC" });
// The Canadian format happens to be YYYY-MM-DD.
const isoDay = new Intl.DateTimeFormat("en-CA", { timeZone: TIMEZONE });
const hourOfDay = new Intl.DateTimeFormat("en-GB", { hour: "numeric", timeZone: TIMEZONE });

function toDate(day: string): Date {
  return new Date(`${day}T00:00:00Z`);
}

export function today(): string {
  return isoDay.format(new Date());
}

export function addDays(day: string, days: number): string {
  return new Date(toDate(day).getTime() + days * MS_PER_DAY).toISOString().slice(0, 10);
}

export function startOfWeek(day: string): string {
  return addDays(day, -((toDate(day).getUTCDay() + 6) % 7));
}

export function startOfMonth(day: string): string {
  return `${day.slice(0, 7)}-01`;
}

export function addMonths(day: string, months: number): string {
  const date = toDate(startOfMonth(day));
  date.setUTCMonth(date.getUTCMonth() + months);
  return date.toISOString().slice(0, 10);
}

export function endOfMonth(day: string): string {
  return addDays(addMonths(day, 1), -1);
}

/** Every day from the first to the last, both included. */
export function daysBetween(first: string, last: string): string[] {
  const count = (toDate(last).getTime() - toDate(first).getTime()) / MS_PER_DAY + 1;
  return Array.from({ length: count }, (_, offset) => addDays(first, offset));
}

export function formatDay(day: string): string {
  return shortDay.format(toDate(day));
}

export function formatMonth(day: string): string {
  return monthAndYear.format(toDate(day));
}

export function formatRelativeDay(day: string): string {
  const difference = Math.round((toDate(day).getTime() - toDate(today()).getTime()) / MS_PER_DAY);
  if (difference === 0) return "Today";
  if (difference === -1) return "Yesterday";
  if (difference === 1) return "Tomorrow";
  if (difference < 0 && difference > -7) return weekday.format(toDate(day));
  return formatDay(day);
}

export function formatFullDay(day: string): string {
  return fullDay.format(toDate(day));
}

/** "Today", "Yesterday", or "Tue, 15 Dec" for older days. */
export function formatTableDay(day: string): string {
  const difference = countDays(today(), day);
  if (difference === 0) return "Today";
  return difference === -1 ? "Yesterday" : weekdayAndDay.format(toDate(day));
}

export function countDays(from: string, to: string): number {
  return Math.round((toDate(to).getTime() - toDate(from).getTime()) / MS_PER_DAY);
}

/** "12 days", or "about 5 months" once days stop meaning much. */
export function formatLength(days: number): string {
  if (days < 60) return days === 1 ? "1 day" : `${days} days`;
  const months = Math.round(days / 30.44);
  return months < 24 ? `${months} months` : `${Math.round(months / 12)} years`;
}

export function hourNow(): number {
  return Number(hourOfDay.format(new Date()));
}
