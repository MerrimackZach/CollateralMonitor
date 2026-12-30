import { useState } from "react";
import { importCases, importTemplatePath } from "../api";
import { formatMoney, label } from "../format";
import type { ImportIssue, ImportResult } from "../types";
import { DownloadButton } from "./DownloadButton";

// The Import sub-tab (docs/case_import.md): pick a CSV, check it, fix what it reports, then import it. The API does
// every check; nothing is saved until "Import" is pressed, and then every row or none.

const STAGES = ["filed", "discovery", "settlement_talks"] as const;
const UNKNOWN_STAGE = /^Unknown stage '(.+)'\./;

// The firm's own stage words the check didn't recognize, from its messages, each once.
function unknownStages(errors: ImportIssue[]): string[] {
  const found = errors.map((e) => UNKNOWN_STAGE.exec(e.message)?.[1]).filter((s): s is string => Boolean(s));
  return [...new Set(found)];
}

function where(i: ImportIssue): string {
  if (i.line === 0) return "File";
  if (i.line === 1) return `Header${i.column ? `: ${i.column}` : ""}`;
  return `Line ${i.line}${i.column ? `, ${i.column}` : ""}`;
}

function Issues({ title, items, tone }: { title: string; items: ImportIssue[]; tone: "error" | "warn" }) {
  if (items.length === 0) return null;
  const shown = items.slice(0, 100);
  return (
    <div className={`import-issues ${tone}`}>
      <h4>
        {title} ({items.length})
      </h4>
      <table className="table">
        <tbody>
          {shown.map((i, n) => (
            <tr key={n}>
              <td className="import-where">{where(i)}</td>
              <td>{i.message}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {items.length > shown.length && <p className="muted">…and {items.length - shown.length} more.</p>}
    </div>
  );
}

function Preview({ result }: { result: ImportResult }) {
  if (result.preview.length === 0) return null;
  return (
    <>
      <h4>
        Preview: the first {result.preview.length} of {result.cases} cases, as they would be saved
      </h4>
      <div className="table-scroll">
        <table className="table">
          <thead>
            <tr>
              <th>Line</th>
              <th>Reference</th>
              <th>Type</th>
              <th>Stage</th>
              <th>Filed</th>
              <th className="num">Projected fee</th>
              <th>State</th>
              <th>MDL</th>
              <th className="num">Share</th>
              <th>In stage since</th>
            </tr>
          </thead>
          <tbody>
            {result.preview.map((r) => (
              <tr key={r.line}>
                <td>{r.line}</td>
                <td>{r.reference ?? "–"}</td>
                <td>{label(r.case_type)}</td>
                <td>{label(r.stage)}</td>
                <td>{r.filed_date}</td>
                <td className="num">{formatMoney(r.projected_fee)}</td>
                <td>{r.jurisdiction}</td>
                <td>{r.mdl_docket ?? "–"}</td>
                <td className="num">{(Number(r.fee_share) * 100).toFixed(2).replace(/\.00$/, "")}%</td>
                <td>{r.stage_date ?? "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export function ImportTab({ firmId, onImported }: { firmId: number; onImported: () => void }) {
  const [file, setFile] = useState<{ name: string; text: string } | null>(null);
  const [stageNames, setStageNames] = useState<Record<string, string>>({});
  const [result, setResult] = useState<ImportResult | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const run = (save: boolean, text = file?.text, names = stageNames) => {
    if (!text) return;
    setBusy(true);
    setError(null);
    importCases(firmId, text, names, save)
      .then((r) => {
        setResult(r);
        if (r.saved) {
          setDone(`Imported ${r.imported} cases from ${file?.name ?? "the file"}.`);
          setFile(null);
          setResult(null);
          onImported(); // reload the firm's figures
        }
      })
      .catch((e: Error) => setError(e.message))
      .finally(() => setBusy(false));
  };

  const unknown = result ? unknownStages(result.errors) : [];

  return (
    <section>
      <h3>Import cases from a spreadsheet</h3>
      <p className="muted">
        Save the spreadsheet as CSV (in Excel: Save As, CSV UTF-8) with the template's columns. Names, docket numbers
        and other identifying details are refused: the app needs none of them. Nothing is saved until you press Import,
        and then every row or none.{" "}
        <DownloadButton path={importTemplatePath} filename="case-import-template.csv" label="Download the template" />
      </p>
      {done && (
        <p className="import-done" role="status">
          {done}
        </p>
      )}
      <label className="import-file">
        <span>CSV file</span>
        <input
          type="file"
          accept=".csv,text/csv"
          onChange={(e) => {
            const picked = e.target.files?.[0];
            setResult(null);
            setDone(null);
            setError(null);
            setStageNames({});
            if (!picked) return setFile(null);
            picked
              .text()
              .then((text) => {
                setFile({ name: picked.name, text });
                run(false, text, {}); // check it straight away
              })
              .catch(() => setError("Could not read that file."));
          }}
        />
      </label>
      {busy && <p>Checking…</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {result && (
        <>
          <p className={result.ok ? "import-verdict ok" : "import-verdict bad"} role="status">
            {result.ok
              ? `${result.cases} cases passed every check${result.warnings.length ? `, with ${result.warnings.length} warning(s) to look at` : ""}.`
              : `${result.errors.length} problem(s) to fix before anything can be imported.`}
          </p>
          {unknown.length > 0 && (
            <div className="import-stages">
              <h4>Your stage names</h4>
              <p className="muted">Tell the app which of its stages each of yours means, then check again.</p>
              {unknown.map((name) => (
                <label key={name} className="decision-field">
                  <span>{name}</span>
                  <select
                    value={stageNames[name] ?? ""}
                    onChange={(e) => setStageNames((m) => ({ ...m, [name]: e.target.value }))}
                  >
                    <option value="">choose…</option>
                    {STAGES.map((s) => (
                      <option key={s} value={s}>
                        {label(s)}
                      </option>
                    ))}
                  </select>
                </label>
              ))}
              <button
                type="button"
                className="cmp-row-btn"
                disabled={busy || unknown.some((n) => !stageNames[n])}
                onClick={() => run(false)}
              >
                Check again
              </button>
            </div>
          )}
          <Issues title="Errors" items={result.errors} tone="error" />
          <Issues title="Warnings" items={result.warnings} tone="warn" />
          <Preview result={result} />
          {result.ok && (
            <button type="button" className="cmp-submit" disabled={busy} onClick={() => run(true)}>
              Import {result.cases} cases
            </button>
          )}
        </>
      )}
    </section>
  );
}
