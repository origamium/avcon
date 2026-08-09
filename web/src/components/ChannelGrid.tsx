const ACTIVE_COLOR = {
  emerald: 'bg-emerald-900/50 text-emerald-300',
  blue: 'bg-blue-900/50 text-blue-300',
} as const

export function ChannelGrid({
  title,
  channels,
  activeColor,
}: {
  title: string
  channels: { name: string; control: number }[]
  activeColor: keyof typeof ACTIVE_COLOR
}) {
  if (channels.length === 0) return null

  return (
    <div className="space-y-2">
      <h3 className="text-sm font-semibold text-zinc-400">{title}</h3>
      <div className="grid grid-cols-4 gap-1 sm:grid-cols-5">
        {channels.map((ch, i) => (
          <div
            key={i}
            className={`rounded px-2 py-2 text-center text-xs ${
              ch.control > 0
                ? ACTIVE_COLOR[activeColor]
                : 'bg-zinc-800/50 text-zinc-600'
            }`}
          >
            {ch.name}
          </div>
        ))}
      </div>
    </div>
  )
}
