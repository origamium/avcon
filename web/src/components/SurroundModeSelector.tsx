import { useCallback, useEffect, useRef, useState } from 'react'
import type { SoundModeEntry } from '../types/avr'
import { getSoundModes, setSurround } from '../api/client'
import type { SendFn } from '../hooks/useControl'

// 機器の反映ラグ後に selected フラグを取り直すまでの待ち時間
const VERIFY_DELAY = 1500

export function SurroundModeSelector({
  currentMode,
  send,
}: {
  currentMode: string
  send: SendFn
}) {
  const [modes, setModes] = useState<SoundModeEntry[]>([])
  // 楽観的更新: クリック直後からハイライトする選択中モード名
  const [pending, setPending] = useState<string | null>(null)
  const verifyTimer = useRef<ReturnType<typeof setTimeout>>(undefined)

  const fetchModes = useCallback(async () => {
    try {
      const { modes } = await getSoundModes()
      setModes(modes)
    } catch {
      // ステータスポーリングに影響させない
    }
  }, [])

  useEffect(() => {
    fetchModes()
  }, [fetchModes])

  useEffect(() => () => clearTimeout(verifyTimer.current), [])

  if (modes.length === 0) return null

  const choose = (m: SoundModeEntry) => {
    setPending(m.name)
    send(() => setSurround(m.name))
    // 反映後に selected フラグを取り直して楽観表示を解除
    clearTimeout(verifyTimer.current)
    verifyTimer.current = setTimeout(async () => {
      await fetchModes()
      setPending(null)
    }, VERIFY_DELAY)
  }

  const isSelected = (m: SoundModeEntry) =>
    pending !== null ? m.name === pending : m.selected

  return (
    <div className="space-y-2">
      <h3 className="text-sm font-semibold text-zinc-400">サラウンドモード</h3>
      <div className="flex flex-wrap gap-2">
        {modes.map((m) => (
          <button
            key={m.number}
            onClick={() => choose(m)}
            className={`touch-manipulation select-none rounded-md px-4 py-3 text-sm font-medium transition ${
              isSelected(m)
                ? 'bg-purple-600 text-white'
                : 'bg-zinc-800 text-zinc-300 hover:bg-zinc-700 active:bg-zinc-700'
            }`}
          >
            {m.name}
          </button>
        ))}
      </div>
      <p className="text-xs text-zinc-500">現在: {currentMode}</p>
    </div>
  )
}
