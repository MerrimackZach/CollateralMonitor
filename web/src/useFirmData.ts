import { useEffect, useState } from "react";

type State<T> = { firmId: number; reload: number; data: T | null; error: string | null };

// Loads one kind of data for one firm. Pass a function imported from api.ts
// (not an inline arrow), so it keeps the same identity between renders.
// Bump `reload` to load it again (after an import changes the firm's cases).
export function useFirmData<T>(
  load: (firmId: number) => Promise<T>,
  firmId: number,
  reload = 0,
) {
  const [state, setState] = useState<State<T> | null>(null);

  useEffect(() => {
    let cancelled = false; // ignore a slow reply for a firm we've left
    load(firmId)
      .then((data) => {
        if (!cancelled) setState({ firmId, reload, data, error: null });
      })
      .catch((e: Error) => {
        if (!cancelled) setState({ firmId, reload, data: null, error: e.message });
      });
    return () => {
      cancelled = true;
    };
  }, [load, firmId, reload]);

  // Only trust a result that belongs to the firm currently selected.
  const current = state !== null && state.firmId === firmId && state.reload === reload ? state : null;
  return {
    data: current?.data ?? null,
    error: current?.error ?? null,
    loading: current === null,
  };
}