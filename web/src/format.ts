const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});

// Display only: the exact decimal string becomes a rounded number here.
export function formatMoney(value: string): string {
  return dollars.format(Number(value));
}

export function formatRatio(value: string | null): string {
  return value === null ? "n/a" : `${Number(value).toFixed(2)}x`;
}

// A fraction (0 to 1) shown as a percentage.
export function formatPercent(fraction: number): string {
  return `${(fraction * 100).toFixed(1)}%`;
}

// "class_action" becomes "Class action"; "pi" becomes "PI".
export function label(name: string): string {
  if (name === "pi") return "PI";
  const text = name.replace(/_/g, " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}