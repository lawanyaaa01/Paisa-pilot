/** Money is whole paise everywhere, and becomes rupees only on screen. */

const PAISE_PER_RUPEE = 100;

const wholeRupees = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

const exactRupees = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
});

/** Shows paise only when there are some: ₹1,250 or ₹1,250.50. */
export function formatMoney(paise: number): string {
  const formatter = paise % PAISE_PER_RUPEE === 0 ? wholeRupees : exactRupees;
  return formatter.format(paise / PAISE_PER_RUPEE);
}

/** For limits and estimates. Rounds towards zero, so a limit never looks bigger than it is. */
export function formatRounded(paise: number): string {
  return wholeRupees.format(Math.trunc(paise / PAISE_PER_RUPEE));
}

const shortRupees = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  notation: "compact",
  maximumFractionDigits: 1,
});

/** For chart labels: ₹17L, ₹45.5K. */
export function formatShort(paise: number): string {
  return shortRupees.format(paise / PAISE_PER_RUPEE).replace("T", "K");
}

/** Reads "1,250.50" as 125050. Returns null when it is not an amount. */
export function parseRupees(text: string): number | null {
  const match = /^₹?\s*(\d+)(?:\.(\d{1,2}))?$/.exec(text.replaceAll(",", "").trim());
  if (!match) return null;
  return Number(match[1]) * PAISE_PER_RUPEE + Number((match[2] ?? "").padEnd(2, "0"));
}

export function toRupeeInput(paise: number): string {
  return paise % PAISE_PER_RUPEE === 0
    ? String(paise / PAISE_PER_RUPEE)
    : (paise / PAISE_PER_RUPEE).toFixed(2);
}
