interface Props {
  ok: boolean;
  label: string;
}

export function StatusBadge({ ok, label }: Props) {
  return (
    <span className={ok ? "badge ok" : "badge breach"}>
      {ok ? "✓" : "✕"} {label}
    </span>
  );
}