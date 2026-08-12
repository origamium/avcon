import { setPower } from '../api/client'
import { zoneKey } from '../hooks/useControl'
import type { SendFn } from '../hooks/useControl'

export function PowerControl({
  zone,
  power,
  send,
}: {
  zone: number
  power: string
  send: SendFn
}) {
  const isOn = power === 'ON'

  return (
    <button
      onClick={() =>
        send(
          () => setPower(zone, isOn ? 'standby' : 'on'),
          (s) => ({
            ...s,
            power: { ...s.power, [zoneKey(zone)]: isOn ? 'STANDBY' : 'ON' },
          }),
        )
      }
      className={`touch-manipulation select-none rounded-lg px-5 py-3 text-sm font-medium transition ${
        isOn
          ? 'bg-emerald-600 text-white hover:bg-emerald-700 active:bg-emerald-700'
          : 'bg-zinc-800 text-zinc-400 hover:bg-zinc-700 active:bg-zinc-700'
      }`}
    >
      {isOn ? 'ON' : 'STANDBY'}
    </button>
  )
}
