export function InfoPanel({
  title,
  rows,
}: {
  title: string
  rows: [string, string | undefined][]
}) {
  return (
    <div className="space-y-2">
      <h3 className="text-sm font-semibold text-zinc-400">{title}</h3>
      <div className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <span className="text-zinc-500">{label}</span>
            <span className="font-mono text-zinc-200">{value || '---'}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
