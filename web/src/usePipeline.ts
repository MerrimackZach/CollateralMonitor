import { useCallback, useEffect, useRef, useState } from "react";
import { getPipeline, startRefresh } from "./api";
import { AUTO_CHECK_HOURS } from "./pipelineText";
import type { LastRun, Pipeline } from "./types";

// Where the data comes from, how fresh it is, and the real Refresh, shared by every tab.
// GET /public/pipeline gives the sources and refresh state; POST .../refresh starts one.
// While it runs, this asks GET for the API's real progress.

const POLL_MS = 700;
const DISMISSED_KEY = "pl-dismissed-run"; // the finished_at of the last notification you dismissed

// Browser storage can be missing or blocked; the notification then just reappears on reload.
function readDismissed(): string | null {
  try {
    return window.localStorage.getItem(DISMISSED_KEY);
  } catch {
    return null;
  }
}

function saveDismissed(value: string): void {
  try {
    window.localStorage.setItem(DISMISSED_KEY, value);
  } catch {
    // ignore: nothing to keep it in
  }
}

export interface PipelineView {
  info: Pipeline | null;
  error: string | null; // the API could not be reached
  running: boolean;
  refresh: () => void;
  notice: LastRun | null; // the last run added reports, and you haven't dismissed it yet
  dismiss: () => void;
  version: number; // goes up when new reports arrive, so pages know to reload
}

export function usePipeline(): PipelineView {
  const [info, setInfo] = useState<Pipeline | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [dismissed, setDismissed] = useState<string | null>(readDismissed);
  const [version, setVersion] = useState(0);
  const autoChecked = useRef(false);

  const refresh = useCallback(() => {
    startRefresh()
      .then(() => {
        setError(null);
        setRunning(true);
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  // First load; refresh by itself if the last check is over a day old.
  useEffect(() => {
    let cancelled = false;
    getPipeline()
      .then((p) => {
        if (cancelled) return;
        setInfo(p);
        if (p.refresh.status === "running") setRunning(true);
        const last = p.refresh.checked_at ? new Date(p.refresh.checked_at).getTime() : 0;
        if (!autoChecked.current && Date.now() - last > AUTO_CHECK_HOURS * 3600_000 && p.refresh.status !== "running") {
          autoChecked.current = true;
          refresh();
        }
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [refresh]);

  // While a refresh runs, ask for progress every POLL_MS.
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => {
      getPipeline()
        .then((p) => {
          setInfo(p);
          setError(null);
          if (p.refresh.status !== "running") {
            setRunning(false);
            if (p.refresh.status === "done" && p.refresh.new_reports.length > 0) setVersion((v) => v + 1);
          }
        })
        .catch((e: Error) => setError(e.message));
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [running]);

  const last = info?.refresh.last_run ?? null;
  const notice =
    last && last.status === "done" && last.new_reports.length > 0 && last.finished_at !== dismissed ? last : null;
  const dismiss = () => {
    if (!notice) return;
    saveDismissed(notice.finished_at);
    setDismissed(notice.finished_at);
  };

  return { info, error, running, refresh, notice, dismiss, version };
}
