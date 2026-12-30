import { useState } from "react";
import { downloadFile } from "../api";

// A PDF export. A plain link can't send the sign-in token, so this fetches the file with it and then hands the
// browser a download (api.ts, downloadFile).
export function DownloadButton({ path, filename, label }: { path: string; filename: string; label: string }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <>
      <button
        type="button"
        className="export-btn"
        disabled={busy}
        onClick={() => {
          setBusy(true);
          setError(null);
          downloadFile(path, filename)
            .catch((e: Error) => setError(e.message))
            .finally(() => setBusy(false));
        }}
      >
        {busy ? "Preparing…" : label}
      </button>
      {error && <span className="error"> {error}</span>}
    </>
  );
}
