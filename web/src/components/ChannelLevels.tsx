import { useCallback, useEffect, useRef, useState } from 'react'
import type { ChannelLevel } from '../types/avr'
import { getChannelLevels, resetChannelLevels, setChannelLevels } from '../api/client'
import type { SendFn } from '../hooks/useControl'

// 機器の反映ラグ後に実値を取り直すまでの待ち時間
const VERIFY_DELAY = 1500

const GROUPS: { label: string; members: string[] }[] = [
  { label: 'Front', members: ['FL', 'FR'] },
  { label: 'Center', members: ['C'] },
  { label: 'Surround', members: ['SL', 'SR', 'SBL', 'SBR'] },
  { label: 'Height', members: ['FHL', 'FHR', 'TML', 'TMR', 'RHL', 'RHR'] },
  { label: 'SW', members: ['SW', 'SW2'] },
]

// value(0-48) -> dB表示。24 = 0.0dB、1刻み = 0.5dB
function dbLabel(value: number): string {
  const db = (value - 24) / 2
  return `${db > 0 ? '+' : ''}${db.toFixed(1)} dB`
}

function clamp(value: number): number {
  return Math.min(48, Math.max(0, value))
}

export function ChannelLevels({ send }: { send: SendFn }) {
  const [channels, setChannels] = useState<ChannelLevel[]>([])
  const [values, setValues] = useState<Record<string, number>>({})
  // ローカル操作の世代。取得開始時より進んでいたら古い応答として破棄する
  const epochRef = useRef(0)
  const verifyTimer = useRef<ReturnType<typeof setTimeout>>(undefined)

  const fetchLevels = useCallback(async () => {
    const epoch = epochRef.current
    try {
      const { channels: fetched } = await getChannelLevels()
      if (epoch !== epochRef.current) return
      setChannels(fetched)
      setValues(
        Object.fromEntries(fetched.filter((c) => c.active).map((c) => [c.name, c.value])),
      )
    } catch {
      // ステータスポーリングに影響させない
    }
  }, [])

  useEffect(() => {
    fetchLevels()
  }, [fetchLevels])

  useEffect(() => () => clearTimeout(verifyTimer.current), [])

  // 楽観的更新: ローカル値を即時反映し、反映ラグ後に1回だけ実値と照合する
  const scheduleVerify = useCallback(() => {
    clearTimeout(verifyTimer.current)
    verifyTimer.current = setTimeout(fetchLevels, VERIFY_DELAY)
  }, [fetchLevels])

  const active = channels.filter((c) => c.active)
  if (active.length === 0) return null

  const grouped = GROUPS.map((g) => ({
    ...g,
    members: g.members.filter((name) => values[name] !== undefined),
  })).filter((g) => g.members.length > 0)
  const groupedNames = new Set(grouped.flatMap((g) => g.members))
  const other = active.map((c) => c.name).filter((name) => !groupedNames.has(name))
  if (other.length > 0) {
    grouped.push({ label: 'Other', members: other })
  }

  // スライダー確定 (onPointerUp のみ、onChange 毎の送信は telnet スパムになるため不採用)
  const commitOne = (name: string, value: number) => {
    epochRef.current += 1
    setValues((v) => ({ ...v, [name]: value }))
    send(() => setChannelLevels({ [name]: value })).then(scheduleVerify)
  }

  // グループヘッダのdeltaボタン: メンバー全員に一括適用し1回のバッチPOST
  const applyGroupDelta = (members: string[], deltaDb: number) => {
    const delta = Math.round(deltaDb * 2)
    const next: Record<string, number> = {}
    for (const name of members) {
      next[name] = clamp((values[name] ?? 24) + delta)
    }
    epochRef.current += 1
    setValues((v) => ({ ...v, ...next }))
    send(() => setChannelLevels(next)).then(scheduleVerify)
  }

  const handleReset = () => {
    if (!confirm('全チャンネルレベルを 0.0dB にリセットしますか？')) return
    epochRef.current += 1
    setValues((v) => Object.fromEntries(Object.keys(v).map((k) => [k, 24])))
    send(() => resetChannelLevels()).then(scheduleVerify)
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-zinc-400">チャンネルレベル</h3>
        <button
          onClick={handleReset}
          className="rounded bg-zinc-800 px-2 py-1 text-xs text-zinc-400 hover:bg-red-900 hover:text-red-200"
        >
          全リセット
        </button>
      </div>
      {grouped.map((g) => (
        <div key={g.label} className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-zinc-500">{g.label}</span>
            <div className="flex gap-1">
              {[-1, -0.5, 0.5, 1].map((d) => (
                <button
                  key={d}
                  onClick={() => applyGroupDelta(g.members, d)}
                  className="rounded bg-zinc-800 px-2 py-0.5 text-xs text-zinc-300 hover:bg-zinc-700"
                >
                  {d > 0 ? '+' : ''}
                  {d}
                </button>
              ))}
            </div>
          </div>
          {g.members.map((name) => (
            <div key={name} className="flex items-center gap-3">
              <span className="w-10 font-mono text-xs text-zinc-400">{name}</span>
              <input
                type="range"
                min={0}
                max={48}
                step={1}
                value={values[name] ?? 24}
                onChange={(e) => {
                  epochRef.current += 1
                  setValues((v) => ({ ...v, [name]: Number(e.target.value) }))
                }}
                onPointerUp={(e) => commitOne(name, Number(e.currentTarget.value))}
                className="h-2 flex-1 cursor-pointer accent-blue-500"
              />
              <span className="w-20 text-right font-mono text-xs text-zinc-300">
                {dbLabel(values[name] ?? 24)}
              </span>
            </div>
          ))}
        </div>
      ))}
    </div>
  )
}
