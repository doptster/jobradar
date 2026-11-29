// A checkbox styled as a toggle chip — works in a plain GET form, no client JS.
export function Chip({ name, value, label, checked }: { name: string; value: string; label?: string; checked: boolean }) {
  return (
    <label className="cursor-pointer select-none">
      <input type="checkbox" name={name} value={value} defaultChecked={checked} className="peer sr-only" />
      <span className="inline-block rounded-full border border-border px-3 py-1 text-sm text-fg-muted transition peer-checked:border-accent peer-checked:bg-accent peer-checked:text-white peer-focus-visible:ring-2 peer-focus-visible:ring-accent">
        {label ?? value}
      </span>
    </label>
  );
}
