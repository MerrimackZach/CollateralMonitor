// Dates and wording shared by the refresh ring and the update notification.

export const AUTO_CHECK_HOURS = 24;

export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

export const fmtDate = (iso: string | null | undefined) =>
  iso ? new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) : "unknown";

// "today, 2:11 PM", "yesterday, 9:05 AM" or "Dec 14, 2:11 PM", in the viewer's time zone.
export function checkedAt(iso: string | null | undefined): string {
  if (!iso) return "never";
  const when = new Date(iso);
  const time = when.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  const day = (d: Date) => d.toDateString();
  const today = new Date();
  const yesterday = new Date(today.getTime() - 86_400_000);
  if (day(when) === day(today)) return `today, ${time}`;
  if (day(when) === day(yesterday)) return `yesterday, ${time}`;
  return `${when.toLocaleDateString("en-US", { month: "short", day: "numeric" })}, ${time}`;
}

// The JPML posts reports on the first business day of each month: the first weekday of
// the month after the newest report, skipping New Year's Day. An estimate, so "expected".
export function nextReport(iso: string | null | undefined): string {
  if (!iso) return "unknown";
  const newest = new Date(`${iso.slice(0, 10)}T12:00:00`);
  const d = new Date(newest.getFullYear(), newest.getMonth() + 1, 1, 12);
  while (d.getDay() === 0 || d.getDay() === 6 || (d.getMonth() === 0 && d.getDate() === 1)) {
    d.setDate(d.getDate() + 1);
  }
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}
