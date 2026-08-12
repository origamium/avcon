import { useCallback, useEffect, useRef, useState } from 'react'
import type { ChannelLevel } from '../types/avr'
import { getChannelLevels, resetChannelLevels, setChannelLevels } from '../api/client'
import type { SendFn } from '../hooks/useControl'

// 機器の反映ラグ後に実値を取り直すまでの待ち時間
const VERIFY_DELAY = 1500

// スピーカーゾーン (実機のアクティブchのみ表示される。未定義chは Other へ)
const ZONES: { label: string; members: string[] }[] = [
  { label: 'フロント', members: ['FL', 'FR'] },
  { label: 'センター', members: ['C'] },
  { label: 'フロアサラウンド', members: ['SL', 'SR', 'SBL', 'SBR'] },
  { label: 'ハイト', members: ['FHL', 'FHR', 'TML', 'TMR', 'RHL', 'RHR'] },
  { label: 'サブウーファー', members: ['SW', 'SW2'] },
]

const NOLAN_KEY = 'avcon.nolan'
// ponytail: 相対ブースト定数1個。将来の監督/作品別プリセット配信は同形式 {ch名: 内部値delta} の集合に一般化する
const NOLAN_BOOST: Record<string, number> = { C: 6 } // 内部値+6 = +3.0dB

function loadNolanSaved(): Record<string, number> | null {
  try {
    const saved = JSON.parse(localStorage.getItem(NOLAN_KEY) ?? 'null')?.saved
    return saved && typeof saved === 'object' ? saved : null
  } catch {
    return null
  }
}

// value(0-48) -> dB数値文字列。24 = 0.0dB、1刻み = 0.5dB
function dbNum(value: number): string {
  const db = (value - 24) / 2
  return `${db > 0 ? '+' : ''}${db.toFixed(1)}`
}

function dbLabel(value: number): string {
  return `${dbNum(value)} dB`
}

function clamp(value: number): number {
  return Math.min(48, Math.max(0, value))
}

export function ChannelLevels({ send }: { send: SendFn }) {
  const [channels, setChannels] = useState<ChannelLevel[]>([])
  const [values, setValues] = useState<Record<string, number>>({})
  const [nolanOn, setNolanOn] = useState(() => loadNolanSaved() !== null)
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

  const clearNolan = () => {
    localStorage.removeItem(NOLAN_KEY)
    setNolanOn(false)
  }

  const active = channels.filter((c) => c.active)
  if (active.length === 0) return null

  const grouped = ZONES.map((g) => ({
    ...g,
    members: g.members.filter((name) => values[name] !== undefined),
  })).filter((g) => g.members.length > 0)
  const groupedNames = new Set(grouped.flatMap((g) => g.members))
  const other = active.map((c) => c.name).filter((name) => !groupedNames.has(name))
  if (other.length > 0) {
    grouped.push({ label: 'Other', members: other })
  }

  const commitValues = (next: Record<string, number>) => {
    epochRef.current += 1
    setValues((v) => ({ ...v, ...next }))
    send(() => setChannelLevels(next)).then(scheduleVerify)
  }

  // スライダー確定 (onPointerUp/onKeyUp のみ、onChange 毎の送信は telnet スパムになるため不採用)
  const commitOne = (name: string, value: number) => {
    // 対象chの手動操作はノーランモード解除とみなす (現在値がそのまま生きる)
    if (nolanOn && name in NOLAN_BOOST) clearNolan()
    commitValues({ [name]: value })
  }

  // ゾーンステッパー: メンバー全員に一括適用し1回のバッチPOST
  const applyGroupDelta = (members: string[], deltaDb: number) => {
    if (nolanOn && members.some((m) => m in NOLAN_BOOST)) clearNolan()
    const delta = Math.round(deltaDb * 2)
    const next: Record<string, number> = {}
    for (const name of members) {
      next[name] = clamp((values[name] ?? 24) + delta)
    }
    commitValues(next)
  }

  const toggleNolan = () => {
    if (!nolanOn) {
      const saved: Record<string, number> = {}
      const next: Record<string, number> = {}
      for (const [name, boost] of Object.entries(NOLAN_BOOST)) {
        if (values[name] === undefined) continue // 非アクティブchは送らない
        // 退避は絶対値: clamp で飽和しても OFF で正確に元へ戻せる
        saved[name] = values[name]
        next[name] = clamp(values[name] + boost)
      }
      if (Object.keys(next).length === 0) return
      localStorage.setItem(NOLAN_KEY, JSON.stringify({ v: 1, saved }))
      setNolanOn(true)
      commitValues(next)
    } else {
      const saved = loadNolanSaved() ?? {}
      const next = Object.fromEntries(
        Object.entries(saved).filter(([name]) => values[name] !== undefined),
      )
      clearNolan()
      if (Object.keys(next).length === 0) return
      commitValues(next)
    }
  }

  const handleReset = () => {
    if (!confirm('全チャンネルレベルを 0.0dB にリセットしますか？')) return
    clearNolan()
    epochRef.current += 1
    setValues((v) => Object.fromEntries(Object.keys(v).map((k) => [k, 24])))
    send(() => resetChannelLevels()).then(scheduleVerify)
  }

  // ゾーン現在値: メンバー値が揃っていれば単値、不揃いなら範囲表示
  const zoneValue = (members: string[]) => {
    const vs = members.map((m) => values[m] ?? 24)
    const min = Math.min(...vs)
    const max = Math.max(...vs)
    return min === max ? dbLabel(min) : `${dbNum(min)}〜${dbNum(max)} dB`
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-zinc-400">チャンネルレベル</h3>
        <button
          onClick={handleReset}
          className="touch-manipulation select-none rounded-md bg-zinc-800 px-4 py-3 text-xs text-zinc-400 hover:bg-red-900 hover:text-red-200 active:bg-red-900"
        >
          全リセット
        </button>
      </div>

      {/* 監督/作品別プリセットの前段階: 固定プリセット1個のトグル */}
      <button
        onClick={toggleNolan}
        aria-pressed={nolanOn}
        className={`w-full touch-manipulation rounded-lg px-4 py-3 text-sm font-semibold transition ${
          nolanOn
            ? 'bg-amber-500 text-zinc-950'
            : 'bg-zinc-800 text-zinc-300 hover:bg-zinc-700'
        }`}
      >
        ノーランモード — センター強調 +3.0 dB {nolanOn ? 'ON' : 'OFF'}
      </button>

      {grouped.map((g) => (
        <div key={g.label} className="rounded-lg bg-zinc-800/40">
          <div className="flex items-center gap-2 p-2">
            <button
              onClick={() => applyGroupDelta(g.members, -0.5)}
              aria-label={`${g.label} を 0.5dB 下げる`}
              className="h-11 w-11 shrink-0 touch-manipulation select-none rounded-lg bg-zinc-800 text-lg text-zinc-200 hover:bg-zinc-700 active:bg-zinc-700"
            >
              −
            </button>
            <div className="min-w-0 flex-1 text-center">
              <div className="truncate text-sm font-medium text-zinc-300">{g.label}</div>
              <div className="font-mono text-sm text-zinc-100">{zoneValue(g.members)}</div>
            </div>
            <button
              onClick={() => applyGroupDelta(g.members, 0.5)}
              aria-label={`${g.label} を 0.5dB 上げる`}
              className="h-11 w-11 shrink-0 touch-manipulation select-none rounded-lg bg-zinc-800 text-lg text-zinc-200 hover:bg-zinc-700 active:bg-zinc-700"
            >
              ＋
            </button>
          </div>
          <details>
            <summary className="cursor-pointer touch-manipulation select-none px-3 py-3 text-sm text-zinc-500">
              個別調整
            </summary>
            <div className="space-y-2 px-3 pb-3">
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
                    // ジェスチャを奪われたら送信せず実値を取り直す (ローカル値のズレを残さない)
                    onPointerCancel={() => fetchLevels()}
                    onKeyUp={(e) => commitOne(name, Number(e.currentTarget.value))}
                    // touch-pan-y: 横ドラッグは掴みつつ縦スクロールはページに渡す (縦積みリストのため)
                    className="h-8 min-w-0 flex-1 touch-pan-y cursor-pointer accent-blue-500"
                  />
                  <span className="w-16 text-right font-mono text-sm text-zinc-300">
                    {dbLabel(values[name] ?? 24)}
                  </span>
                </div>
              ))}
            </div>
          </details>
        </div>
      ))}
    </div>
  )
}
