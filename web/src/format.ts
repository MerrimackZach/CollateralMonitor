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