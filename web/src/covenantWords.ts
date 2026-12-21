import type { Level } from "./types";

// The words and symbols for a covenant level, shared by the firm's header badge and its checks list.
export const SYMBOL: Record<Level, string> = { ok: "✓", watch: "!", breach: "✕" };

export const HEADLINE: Record<Level, string> = {
  ok: "All covenants are met",
  watch: "Covenants are met, with warning signs",
  breach: "Action needed: a lending test is failing",
};
