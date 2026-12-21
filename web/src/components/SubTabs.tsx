// A row of sub-tabs inside a page (Summary, Risk, ...). Smaller than the top tabs, underlined when active.
// Only the chosen view is drawn, so a tab's data loads the first time it is opened.
interface Props<T extends string> {
  label: string; // what the row chooses between, for screen readers
  tabs: { id: T; label: string }[];
  value: T;
  onChange: (id: T) => void;
}

export function SubTabs<T extends string>({ label, tabs, value, onChange }: Props<T>) {
  return (
    <div className="subtabs" role="tablist" aria-label={label}>
      {tabs.map((t) => (
        <button
          key={t.id}
          type="button"
          role="tab"
          aria-selected={value === t.id}
          className={`subtab${value === t.id ? " active" : ""}`}
          onClick={() => onChange(t.id)}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}
