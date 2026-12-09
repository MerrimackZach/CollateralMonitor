import type { ProbabilityInterval } from "./types";

const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

const compact = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  maximumFractionDigits: 1,
});

export function formatDollars(value: number): string {
  return dollars.format(value);
}

// Display only: the exact decimal string becomes a rounded number here.
export function formatMoney(value: string): string {
  return dollars.format(Number(value));
}

// Short form for chart axes, like $4.5M.
export function formatCompact(value: number): string {
  return compact.format(value);
}

export function formatRatio(value: string | null): string {
  return value === null ? "n/a" : `${Number(value).toFixed(2)}x`;
}

// A fraction (0 to 1) shown as a percentage.
export function formatPercent(fraction: number): string {
  return `${(fraction * 100).toFixed(1)}%`;
}

// A 95% range from the API, like "6.0% to 7.0%". The API sends both ends, so
// nothing is calculated here. When no simulated future hit the event, the range
// starts at zero and reads "under 0.4%" (or "under 0.1%" for tiny upper ends).
// Rounding can leave that zero as a speck like 1e-17, hence the tolerance; a
// single hit in 200,000 futures still gives a lower end near 1e-6.
const ZERO = 1e-9;

export function formatRange(interval: ProbabilityInterval): string {
  if (interval.low < ZERO) {
    return interval.high < 0.001
      ? "under 0.1%"
      : `under ${formatPercent(interval.high)}`;
  }
  return `${formatPercent(interval.low)} to ${formatPercent(interval.high)}`;
}

// "class_action" becomes "Class action"; "pi" becomes "PI".
export function label(name: string): string {
  if (name === "pi") return "PI";
  const text = name.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}